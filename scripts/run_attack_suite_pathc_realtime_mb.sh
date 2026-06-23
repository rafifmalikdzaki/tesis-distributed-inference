#!/usr/bin/env bash
# Path C REAL-TIME via micro-batched NSQ inference.
#
# Pipeline per attack pcap:
#   sec_attacker:eth0 → OVS(sec-br) → sec_victim:eth0   [traffic]
#   HOST rustiflow realtime on sec-br        → live CIC CSV
#   csv_nsq_bridge.py (HOST)                 → dual-trigger bucket → NSQ /pub topic=network_data
#   NSQ worker pool (HOST or container)      → pickle.loads → DataFrame → model.predict(batch)
#   InferenceLogger                          → JSONL + results.db (modular_inference schema)
#
# Non-root: rustiflow needs eBPF caps (bash scripts/setcap_rustiflow.sh) + docker-group
# membership for tcpreplay. Root also works.
#
# Usage:
#   bash scripts/run_attack_suite_pathc_realtime_mb.sh datasets/MQTT-IoT/dataset.yaml
#   make attack-suite-pathc-realtime-mb DATASET=mqtt-iot
#
# Env knobs:
#   MODE=host|container       Worker placement (default host)
#   WORKERS=2                 Worker process count
#   BATCH_SIZE=128            Bridge bucket-size trigger
#   FLUSH_INTERVAL_MS=100     Bridge bucket-time trigger
#   MB_SCHEMA=cic             Worker preprocessor schema (legacy CBR_SCHEMA accepted)
#   MBPS=10                   tcpreplay rate; 0 = topspeed
#   ATTACKER_IFACE=eth0       Attacker tcpreplay iface
#   BRIDGE_IFACE=veth-attacker       Host-visible OVS bridge mirror port
#   STARTUP_GRACE=4           Seconds to wait for processes to attach
#   SETTLE_SECS=15            Quiet window after tcpreplay
#   INFER_DURATION=3600       Per-attack upper time bound

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUSTIFLOW_BIN="${RUSTIFLOW_BIN:-$REPO_ROOT/RustiFlow/target/release/rustiflow}"
MODEL_PATH="${MODEL_PATH:-$REPO_ROOT/modular_inference/models/xgboost_cic.joblib}"
THESIS_DEPLOY_DIR="$REPO_ROOT/CBR_Research/thesis_deployment"

MODE="${MODE:-host}"
WORKERS="${WORKERS:-2}"
BATCH_SIZE="${BATCH_SIZE:-128}"
FLUSH_INTERVAL_MS="${FLUSH_INTERVAL_MS:-100}"
MB_SCHEMA="${MB_SCHEMA:-${CBR_SCHEMA:-cic}}"

# Load external config if it exists
if [ -f "$REPO_ROOT/attack_suite.env" ]; then
    source "$REPO_ROOT/attack_suite.env"
    echo "📄 Loaded configuration from attack_suite.env"
fi

BRIDGE_IFACE="${BRIDGE_IFACE:-veth-attacker}"
ATTACKER_IFACE="${ATTACKER_IFACE:-eth0}"
MBPS="${MBPS:-10}"
STARTUP_GRACE="${STARTUP_GRACE:-4}"
SETTLE_SECS="${SETTLE_SECS:-15}"
INFER_DURATION="${INFER_DURATION:-3600}"

# Resource tuning knobs
WORKERS="${WORKERS:-2}"
RUSTIFLOW_THREADS="${RUSTIFLOW_THREADS:-2}"
export MB_XGB_THREADS="${MB_XGB_THREADS:-${CBR_XGB_THREADS:-2}}"

NSQD_HTTP_HOST="${NSQD_HTTP_HOST:-127.0.0.1:4151}"
NSQ_LOOKUPD_HTTP="${NSQ_LOOKUPD_HTTP:-http://127.0.0.1:4161}"
NSQD_TCP_HOST="${NSQD_TCP_HOST:-127.0.0.1:4150}"
NSQ_TOPIC="${NSQ_TOPIC:-network_data}"

# load-balance variant guard: the shared NSQ channel (MB_NSQ_CHANNEL) is only honored on the
# HOST launch path (it is inlined into the direct `env ... python3 main.py` block). The container
# path (ensure_workers_up_container) does NOT forward MB_NSQ_CHANNEL, so MODE=container would
# silently fall back to per-worker channels = fan-out, producing data mislabeled as load-balance.
# Abort instead of generating wrong results. (Host path is the ablation default, MODE=host.)
if [ "$MODE" = "container" ]; then
    echo "❌ Branch load-balance supports MODE=host only."
    echo "   The container (cbr-workers) path cannot share one NSQ channel without a sec-testbed"
    echo "   compose change, so MODE=container would silently revert to fan-out. Re-run MODE=host."
    exit 1
fi

# Privilege check. Non-root is supported: rustiflow loads TC eBPF unprivileged if its binary
# carries cap_bpf,cap_perfmon,cap_net_admin (see scripts/setcap_rustiflow.sh), and tcpreplay
# runs via `docker exec` using docker-group membership. Root still works as before.
if [ "$(id -u)" -ne 0 ]; then
    if ! getcap "$RUSTIFLOW_BIN" 2>/dev/null | grep -qiE 'cap_bpf|cap_net_admin'; then
        echo "❌ Not root and rustiflow has no eBPF capabilities."
        echo "   Grant once (re-run after each cargo rebuild — caps are per-inode):"
        echo "     bash scripts/setcap_rustiflow.sh"
        echo "   or: sudo setcap cap_bpf,cap_perfmon,cap_net_admin+ep $RUSTIFLOW_BIN"
        exit 1
    fi
    if ! id -nG | tr ' ' '\n' | grep -qx docker; then
        echo "❌ Not in the 'docker' group (tcpreplay runs via docker exec)."
        echo "   sudo usermod -aG docker $USER   # then re-login / newgrp docker"
        exit 1
    fi
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <dataset.yaml> [--only attack1,attack2] [--skip a,b]"
    exit 1
fi

DATASET_YAML="$1"; shift
[ -f "$DATASET_YAML" ] || { echo "❌ dataset.yaml not found: $DATASET_YAML"; exit 1; }
DATASET_YAML="$(cd "$(dirname "$DATASET_YAML")" && pwd)/$(basename "$DATASET_YAML")"

ONLY=""; SKIP=""
while [ $# -gt 0 ]; do
    case "$1" in
        --only) ONLY="$2"; shift 2 ;;
        --skip) SKIP="$2"; shift 2 ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

# Pre-flight containers.
for ctr in sec_attacker sec_switch sec_victim sec_monitor; do
    docker ps --format "{{.Names}}" | grep -q "^${ctr}$" || {
        echo "❌ Container $ctr not running. Bring up: cd sec-testbed && docker compose up -d switch victim monitor attacker"
        exit 1
    }
done

ip link show "$BRIDGE_IFACE" >/dev/null 2>&1 || {
    echo "❌ Bridge $BRIDGE_IFACE not visible on host."
    exit 1
}

[ -x "$RUSTIFLOW_BIN" ] || { echo "❌ rustiflow binary not found at $RUSTIFLOW_BIN"; exit 1; }
[ -f "$MODEL_PATH"   ] || { echo "❌ model not found at $MODEL_PATH"; exit 1; }
[ -f "$THESIS_DEPLOY_DIR/main.py" ] || { echo "❌ thesis_deployment not present at $THESIS_DEPLOY_DIR"; exit 1; }

read_yaml() {
    python3 - "$DATASET_YAML" "$@" <<'PYEOF'
import sys, yaml, json
data = yaml.safe_load(open(sys.argv[1]))
op = sys.argv[2]
if op == "meta":
    print(data["name"])
    print(data.get("pcap_dir", "pcap_files"))
    print(data.get("biflow_dir", "biflow_features"))
    print(data.get("feature_set", "cic"))
elif op == "pairs":
    for p in data["pairs"]:
        print(json.dumps(p))
PYEOF
}

mapfile -t META < <(read_yaml meta)
DATASET_NAME="${META[0]}"
PCAP_DIR="${META[1]}"
BIFLOW_DIR="${META[2]}"
FEATURE_SET="${META[3]}"

DATASET_BASE="$(cd "$(dirname "$DATASET_YAML")" && pwd)"
PCAP_BASE="$DATASET_BASE/$PCAP_DIR"
BIFLOW_BASE="$DATASET_BASE/$BIFLOW_DIR"
RESULTS_BASE="$REPO_ROOT/output/results/$DATASET_NAME"
mkdir -p "$RESULTS_BASE"

host_to_container_pcap() {
    local host="$1"
    echo "/datasets/$(echo "$host" | sed "s|^${REPO_ROOT}/datasets/||")"
}

ensure_nsq_up() {
    if docker ps --format "{{.Names}}" | grep -q "^sec_nsqd$" && \
       docker ps --format "{{.Names}}" | grep -q "^sec_nsqlookupd$"; then
        return
    fi
    echo "   🟢 starting nsqd + nsqlookupd via docker compose..."
    (cd "$REPO_ROOT/sec-testbed" && \
        docker compose --profile cbr up -d nsqlookupd nsqd >/dev/null) || {
        echo "❌ failed to bring up nsq stack"
        exit 1
    }
    # Wait until /topics endpoint answers.
    for _ in $(seq 1 30); do
        curl -fs http://127.0.0.1:4161/topics >/dev/null 2>&1 && return
        sleep 0.5
    done
    echo "❌ nsqlookupd never answered /topics"
    exit 1
}

ensure_workers_up_container() {
    local results_dir_host="$1"
    local sqlite_path_host="$2"
    local run_id="$3"
    local results_dir_in="/output_results/${results_dir_host#${REPO_ROOT}/output/results/}"
    local sqlite_in="/output_results/${sqlite_path_host#${REPO_ROOT}/output/results/}"
    (cd "$REPO_ROOT/sec-testbed" && \
        CBR_RESULTS_DIR="$results_dir_in" \
        CBR_SQLITE_PATH="$sqlite_in" \
        CBR_RUN_ID="$run_id" \
        CBR_WORKERS="$WORKERS" \
        docker compose --profile cbr up -d --force-recreate cbr-workers >/dev/null) || {
        echo "❌ failed to bring up cbr-workers container"
        exit 1
    }
}

cleanup_workers_container() {
    (cd "$REPO_ROOT/sec-testbed" && \
        docker compose --profile cbr stop cbr-workers >/dev/null 2>&1) || true
}

CLEANUP_GRACEFUL=0
cleanup_procs() {
    if [ "$CLEANUP_GRACEFUL" = "1" ]; then
        echo "   🛑 stopping ingestion (rustiflow)..."
        if [ -n "$RUSTIFLOW_PID" ]; then
            kill -INT "$RUSTIFLOW_PID" 2>/dev/null
            wait "$RUSTIFLOW_PID" 2>/dev/null || true
        fi
        
        echo "   ⏳ allowing bridge to catch up..."
        sleep 2
        
        echo "   🛑 stopping bridge..."
        if [ -n "$BRIDGE_PID" ]; then
            kill -TERM "$BRIDGE_PID" 2>/dev/null
            wait "$BRIDGE_PID" 2>/dev/null || true
        fi
        
        echo "   ⏳ draining NSQ queue..."
        # Drain budget: hard cap + adaptive early-exit if depth stops decreasing.
        # MB_DRAIN_MAX_SECS overall ceiling; MB_DRAIN_STALL_SECS bails when no
        # progress for that long (workers fell behind — extra wait won't help).
        MB_DRAIN_MAX_SECS="${MB_DRAIN_MAX_SECS:-${CBR_DRAIN_MAX_SECS:-90}}" \
        MB_DRAIN_STALL_SECS="${MB_DRAIN_STALL_SECS:-${CBR_DRAIN_STALL_SECS:-20}}" \
        python3 - "$NSQD_HTTP_HOST" <<'PYEOF'
import sys, urllib.request, json, time, os
nsqd_http = sys.argv[1]
url = f"http://{nsqd_http}/stats?format=json"
hard_cap = int(os.environ.get("MB_DRAIN_MAX_SECS", 90))
stall_cap = int(os.environ.get("MB_DRAIN_STALL_SECS", 20))
start = time.time()
last_depth = None
last_change = start
while time.time() - start < hard_cap:
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode())
            total_depth = 0
            for topic in data.get('topics', []):
                for channel in topic.get('channels', []):
                    total_depth += channel.get('depth', 0) + channel.get('backend_depth', 0) + channel.get('in_flight_count', 0)
            if total_depth == 0:
                break
            if last_depth is None or total_depth < last_depth:
                last_depth = total_depth
                last_change = time.time()
            elif time.time() - last_change > stall_cap:
                print(f"      Drain stalled at depth={total_depth} for {stall_cap}s — bailing.")
                break
            print(f"      Queue depth: {total_depth} messages remaining...")
    except Exception:
        pass
    time.sleep(1)
PYEOF

        echo "   🛑 stopping workers..."
        if [ -n "$WORKER_PID" ]; then
            # Negative PID → signal the whole process group (main.py + N workers).
            kill -TERM -"$WORKER_PID" 2>/dev/null || kill -TERM "$WORKER_PID" 2>/dev/null
            wait "$WORKER_PID" 2>/dev/null || true
        fi
    else
        [ -n "$BRIDGE_PID"    ] && kill -KILL "$BRIDGE_PID"    2>/dev/null
        [ -n "$WORKER_PID"    ] && { kill -KILL -"$WORKER_PID" 2>/dev/null || kill -KILL "$WORKER_PID" 2>/dev/null; }
        [ -n "$RUSTIFLOW_PID" ] && kill -KILL "$RUSTIFLOW_PID" 2>/dev/null
    fi
    # Belt-and-suspenders: reap any worker straggler (crash before PID captured,
    # group-kill race, prior aborted run) by its unique command line.
    # Bracket-regex on first char so the pattern never matches this pkill's own
    # command line (prevents self-match / noisy "Killed" reports).
    pkill -TERM -f "[m]ain.py --engine nsq" 2>/dev/null || true
    sleep 1
    pkill -KILL -f "[m]ain.py --engine nsq" 2>/dev/null || true
    wait 2>/dev/null || true
    if [ "$MODE" = "container" ]; then cleanup_workers_container; fi
    BRIDGE_PID=""; WORKER_PID=""; RUSTIFLOW_PID=""
    CLEANUP_GRACEFUL=0
}
trap cleanup_procs EXIT INT TERM

run_one() {
    local pair_json="$1"
    local pcap biflow attack_type description
    pcap=$(echo "$pair_json"        | python3 -c "import sys,json; print(json.load(sys.stdin)['pcap'])")
    biflow=$(echo "$pair_json"      | python3 -c "import sys,json; v=json.load(sys.stdin).get('biflow'); print(v or '')")
    attack_type=$(echo "$pair_json" | python3 -c "import sys,json; print(json.load(sys.stdin)['attack_type'])")
    description=$(echo "$pair_json" | python3 -c "import sys,json; print(json.load(sys.stdin).get('description',''))")

    local pcap_host="$PCAP_BASE/$pcap"
    [ -f "$pcap_host" ] || { echo "  ⚠️  pcap missing: $pcap_host — skip"; return 0; }

    if [ -n "$ONLY" ] && ! [[ ",$ONLY," == *",$attack_type,"* ]]; then return 0; fi
    if [ -n "$SKIP" ] &&   [[ ",$SKIP," == *",$attack_type,"* ]]; then echo "  ⏭️   $attack_type (skip)"; return 0; fi

    local out_dir="$RESULTS_BASE/$attack_type"
    mkdir -p "$out_dir"
    local pcap_container
    pcap_container=$(host_to_container_pcap "$pcap_host")
    local live_csv="/tmp/sec_mb_rt_${attack_type}.csv"
    : > "$live_csv"
    chmod 666 "$live_csv"

    local run_id="${attack_type}_$(date +%s)"
    local sqlite_path="$out_dir/results.db"
    # Per-cell isolation: also clear manifest.json + the copied live_flows.csv. Otherwise a
    # cell that fails to launch (resource exhaustion) leaves the PREVIOUS cell's manifest in
    # place, and the ablation harness re-reads it and records stale/frozen rows as if fresh.
    # With these gone, a failed cell produces no manifest -> harness records an honest ERROR.
    rm -f "$sqlite_path" "$out_dir/predictions.jsonl" "$out_dir/inference_metrics.jsonl" \
          "$out_dir/agg_inference_performance.jsonl" "$out_dir/manifest.json" \
          "$out_dir/live_flows.csv" 2>/dev/null

    echo ""
    echo "════════════════════════════════════════════════════════════════"
    echo "▶  $attack_type   ($description)   [Path C — REAL-TIME MB/NSQ]"
    echo "   pcap (host):   $pcap_host  ($(du -h "$pcap_host" | cut -f1))"
    echo "   pcap (cont):   $pcap_container"
    echo "   bridge:        $BRIDGE_IFACE (host-visible OVS)"
    echo "   replay rate:   ${MBPS}Mbps from sec_attacker"
    echo "   live csv:      $live_csv"
    echo "   results dir:   $out_dir"
    echo "   batch_size:    $BATCH_SIZE   flush_ms:$FLUSH_INTERVAL_MS"
    echo "   workers:       $WORKERS ($MODE)"
    echo "════════════════════════════════════════════════════════════════"

    # Stage 1: rustiflow realtime on bridge.
    echo "   🐍 rustiflow realtime → $BRIDGE_IFACE..."
    RUST_LOG="${RUST_LOG:-info}" "$RUSTIFLOW_BIN" \
        --features "$FEATURE_SET" \
        --output csv --export-path "$live_csv" \
        --header --early-export 5 --active-timeout 60 --idle-timeout 10 \
        --threads "$RUSTIFLOW_THREADS" \
        realtime "$BRIDGE_IFACE" >"$out_dir/rustiflow.log" 2>&1 &
    RUSTIFLOW_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$RUSTIFLOW_PID" 2>/dev/null; then
        echo "   ❌ rustiflow exited early — log:"; tail -10 "$out_dir/rustiflow.log"
        RUSTIFLOW_PID=""; return 1
    fi
    echo "   ✅ rustiflow PID=$RUSTIFLOW_PID"

    # Stage 2: NSQ infra.
    ensure_nsq_up

    # Stage 3: workers.
    if [ "$MODE" = "container" ]; then
        echo "   🐋 launching container worker pool..."
        ensure_workers_up_container "$out_dir" "$sqlite_path" "$run_id"
        echo "   ✅ cbr-workers container up"
        sleep "$STARTUP_GRACE"
    else
        echo "   🧠 launching host worker pool (n=$WORKERS)..."
        # setsid → worker pool is its own process-group leader (PID == PGID), so
        # cleanup can group-kill main.py + all N multiprocessing children together.
        # A plain `( … ) &` subshell leaves WORKER_PID pointing at the subshell, not
        # python3, leaking orphaned workers across ablation cells.
        # Cap native thread pools per worker. Without this, XGBoost's C++ predict and the
        # numpy/BLAS preprocessing each spawn ALL cores per worker (ignoring n_jobs), so
        # W workers oversubscribe the taskset cap -> observed cpu_worker_peak 2804-7715%
        # on a 16-core budget -> thrash/freeze. Pinning every native pool to MB_XGB_THREADS
        # makes real usage = W*xt, matching the w*xt+rt core budget.
        setsid bash -c "cd '$THESIS_DEPLOY_DIR' && exec env \
            MODEL_PATH='$MODEL_PATH' \
            XGB_MODEL_PATH='$MODEL_PATH' \
            MB_SCHEMA='$MB_SCHEMA' \
            IDS_RESULTS_DIR='$out_dir' \
            MB_SQLITE_PATH='$sqlite_path' \
            MB_RUN_ID='$run_id' \
            MB_NSQD_TCP='$NSQD_TCP_HOST' \
            MB_LOOKUPD_HTTP='$NSQ_LOOKUPD_HTTP' \
            MB_NSQ_TOPIC='$NSQ_TOPIC' \
            MB_NSQ_CHANNEL='${MB_NSQ_CHANNEL:-workers}' \
            OMP_NUM_THREADS='$MB_XGB_THREADS' \
            OPENBLAS_NUM_THREADS='$MB_XGB_THREADS' \
            MKL_NUM_THREADS='$MB_XGB_THREADS' \
            NUMEXPR_NUM_THREADS='$MB_XGB_THREADS' \
            VECLIB_MAXIMUM_THREADS='$MB_XGB_THREADS' \
            python3 main.py --engine nsq --workers '$WORKERS'" \
            >"$out_dir/worker.log" 2>&1 &
        WORKER_PID=$!
        sleep "$STARTUP_GRACE"
        if ! kill -0 "$WORKER_PID" 2>/dev/null; then
            echo "   ❌ workers exited early — log:"; tail -10 "$out_dir/worker.log"
            cleanup_procs; return 1
        fi
        echo "   ✅ workers PID=$WORKER_PID"
    fi

    # Stage 4: CSV → NSQ bridge.
    echo "   🔁 csv_nsq_bridge.py launching..."
    python3 "$THESIS_DEPLOY_DIR/csv_nsq_bridge.py" \
        --csv "$live_csv" \
        --batch-size "$BATCH_SIZE" \
        --flush-interval-ms "$FLUSH_INTERVAL_MS" \
        --nsqd-http "$NSQD_HTTP_HOST" \
        --topic "$NSQ_TOPIC" \
        >"$out_dir/bridge.log" 2>&1 &
    BRIDGE_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$BRIDGE_PID" 2>/dev/null; then
        echo "   ❌ bridge exited early — log:"; tail -10 "$out_dir/bridge.log"
        cleanup_procs; return 1
    fi
    echo "   ✅ bridge PID=$BRIDGE_PID"

    # Stage 5: tcpreplay inside attacker.
    echo "   ▶  docker exec sec_attacker tcpreplay (live traffic now flowing)..."
    local rate_arg
    if [ "$MBPS" = "0" ]; then rate_arg="--topspeed"; else rate_arg="--mbps=$MBPS"; fi
    docker exec sec_attacker tcpreplay --intf1="$ATTACKER_IFACE" $rate_arg "$pcap_container" 2>&1 \
        | tee "$out_dir/tcpreplay.log" | tail -8

    # Stage 6: settle so late buckets drain through NSQ + workers.
    local hard_wait="$SETTLE_SECS"
    echo "   ⏳ settling ${hard_wait}s for flow timeouts + queue drain..."
    sleep "$hard_wait"

    # Stage 7: stop pipeline (bridge → workers → rustiflow).
    echo "   🛑 stopping pipeline..."
    CLEANUP_GRACEFUL=1
    cleanup_procs

    # Stage 8: copy live_csv for forensics.
    if [ -f "$live_csv" ]; then
        cp -f "$live_csv" "$out_dir/live_flows.csv" 2>/dev/null || true
        rm -f "$live_csv" 2>/dev/null || true
    fi

    # Stage 9: metrics.
    local biflow_arg=""
    if [ -n "$biflow" ] && [ -f "$BIFLOW_BASE/$biflow" ]; then
        biflow_arg="BIFLOW=$BIFLOW_BASE/$biflow"
    fi
    echo "   📊 computing metrics..."
    ( cd "$REPO_ROOT" && make metrics DB="$sqlite_path" $biflow_arg TCPREPLAY_LOG="$out_dir/tcpreplay.log" 2>&1 | tee "$out_dir/metrics.txt" | tail -15 ) || true

    # Stage 10: manifest.
    local n_csv
    n_csv=$(( $(wc -l < "$out_dir/live_flows.csv" 2>/dev/null || echo 1) - 1 ))
    python3 - "$out_dir" "$attack_type" "$pcap" "$biflow" "$description" "$n_csv" "$BRIDGE_IFACE" "$MBPS" \
              "$BATCH_SIZE" "$FLUSH_INTERVAL_MS" "$WORKERS" "$MODE" <<'PYEOF'
import json, sys, sqlite3, os, time
(out_dir, attack_type, pcap, biflow, description, n_csv,
 iface, mbps, batch_size, flush_ms, workers, mode) = sys.argv[1:13]
db = os.path.join(out_dir, "results.db")
n = n_attack = 0
avg_lat = avg_inf = 0.0
if os.path.exists(db):
    c = sqlite3.connect(db); cur = c.cursor()
    try:
        n = cur.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
        n_attack = cur.execute("SELECT COUNT(*) FROM predictions WHERE predicted_label='1'").fetchone()[0]
        row = cur.execute("SELECT ROUND(AVG(total_latency_ms),3), ROUND(AVG(inference_ms),3) FROM predictions").fetchone()
        avg_lat = row[0] or 0.0
        avg_inf = row[1] or 0.0
    except Exception as e:
        print(f"   ⚠️  sqlite read failed: {e}")
    c.close()

tx_packets = 0
tx_duration = 0.0
tx_mbps = 0.0
try:
    for line in open(os.path.join(out_dir, "tcpreplay.log")):
        if "Actual:" in line and "packets" in line:
            parts = line.split()
            tx_packets = int(parts[1])
            if "in" in parts:
                idx = parts.index("in")
                tx_duration = float(parts[idx+1])
        if "Rated:" in line and "Mbps" in line:
            parts = line.split()
            for p in parts:
                if "Mbps" in p:
                    idx = parts.index(p)
                    tx_mbps = float(parts[idx-1])
                    break
except Exception as e:
    print(f"   ⚠️  tcpreplay log read failed: {e}")

flow_thru = round(int(n_csv) / tx_duration, 2) if tx_duration > 0 else 0.0
pred_thru = round(n / tx_duration, 2) if tx_duration > 0 else 0.0

# Granular 5-stage TTD aggregation (mean/P50/P95/P99/Max per stage) from results.db.
def _pct(vals, q):
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * q
    f = int(k)
    cidx = min(f + 1, len(s) - 1)
    return round(s[f] + (s[cidx] - s[f]) * (k - f), 4)

ttd = {}
if os.path.exists(db):
    cc = sqlite3.connect(db); cur = cc.cursor()
    for stage, col in (("ingest_feat", "t_ingest_feat_ms"), ("queue", "t_queue_ms"),
                       ("proc", "t_proc_ms"), ("infer", "t_infer_ms")):
        try:
            vals = [r[0] for r in cur.execute(
                f"SELECT {col} FROM predictions WHERE {col} IS NOT NULL")]
        except Exception:
            vals = []
        if vals:
            ttd[f"ttd_{stage}_mean"] = round(sum(vals) / len(vals), 4)
            ttd[f"ttd_{stage}_p50"] = _pct(vals, 0.50)
            ttd[f"ttd_{stage}_p95"] = _pct(vals, 0.95)
            ttd[f"ttd_{stage}_p99"] = _pct(vals, 0.99)
            ttd[f"ttd_{stage}_max"] = round(max(vals), 4)
    cc.close()

m = {
    "attack_type": attack_type, "pcap": pcap, "biflow": biflow or None,
    "description": description,
    "mode": f"path_c_realtime_mb_nsq_{mode}",
    "iface_attacker": "eth0", "iface_host_capture": iface, "rate_mbps": mbps,
    "batch_size": int(batch_size), "flush_interval_ms": int(flush_ms),
    "worker_count": int(workers),
    "tcpreplay_tx_packets": tx_packets,
    "tcpreplay_duration_sec": tx_duration,
    "tcpreplay_rate_mbps_actual": tx_mbps,
    "rustiflow_flows_extracted": int(n_csv),
    "throughput_flows_sec": flow_thru,
    "predictions_total": n,
    "throughput_preds_sec": pred_thru,
    "predictions_attack": n_attack,
    "predictions_benign": n - n_attack,
    "attack_ratio": round(n_attack / n, 4) if n else 0.0,
    "avg_total_latency_ms": avg_lat,
    "avg_inference_ms_per_row": avg_inf,
    "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
m.update(ttd)
open(os.path.join(out_dir, "manifest.json"), "w").write(json.dumps(m, indent=2))
print(f"   ✅ tx={tx_packets} ({tx_mbps} Mbps) | csv={n_csv} ({flow_thru} F/s) | preds={n} ({pred_thru} P/s) | "
      f"lat={avg_lat}ms inf={avg_inf}ms/row | bs={batch_size} flush={flush_ms}ms workers={workers}({mode})")
PYEOF
}

echo ""
echo "🚀 Path C REAL-TIME MB/NSQ suite: $DATASET_NAME"
echo "   topology:  attacker(eth0) → OVS(sec-br) → victim    |  host rustiflow on $BRIDGE_IFACE"
echo "   pipeline:  CSV-tail → bridge (bucket=${BATCH_SIZE}/${FLUSH_INTERVAL_MS}ms) → NSQ → workers (${WORKERS},${MODE})"
echo "   rate=${MBPS}Mbps  settle=${SETTLE_SECS}s"
echo "   model:     $MODEL_PATH (schema=$MB_SCHEMA)"
echo "   results →  $RESULTS_BASE"
[ -n "$ONLY" ] && echo "   --only:   $ONLY"
[ -n "$SKIP" ] && echo "   --skip:   $SKIP"

while IFS= read -r pair; do
    run_one "$pair" || echo "   ⚠️  pair failed, continuing..."
done < <(read_yaml pairs)

python3 - "$RESULTS_BASE" <<'PYEOF'
import json, os, sys, glob
base = sys.argv[1]
summary = []
for mf in sorted(glob.glob(os.path.join(base, "*", "manifest.json"))):
    try: summary.append(json.load(open(mf)))
    except Exception: pass
out = os.path.join(base, "suite_summary.json")
open(out, "w").write(json.dumps({"runs": summary, "total_attacks": len(summary)}, indent=2))
print(f"\n📋 Suite summary: {out}")
print(f"{'attack_type':<18} {'tx_mbps':>8} {'csv_flows':>10} {'flow_thru':>10} {'preds':>8} {'pred_thru':>10} {'atk_ratio':>9} {'lat_ms':>8} {'inf_ms':>7}")
print("─" * 105)
for r in summary:
    print(f"{r['attack_type']:<18} "
          f"{r.get('tcpreplay_rate_mbps_actual',0):>8.1f} "
          f"{r.get('rustiflow_flows_extracted',0):>10} "
          f"{r.get('throughput_flows_sec',0):>10.1f} "
          f"{r['predictions_total']:>8} "
          f"{r.get('throughput_preds_sec',0):>10.1f} "
          f"{r['attack_ratio']*100:>8.1f}% "
          f"{r['avg_total_latency_ms']:>8.3f} "
          f"{r.get('avg_inference_ms_per_row',0):>7.3f}")
PYEOF

echo ""
echo "✅ Path C real-time MB/NSQ suite complete: $RESULTS_BASE"
