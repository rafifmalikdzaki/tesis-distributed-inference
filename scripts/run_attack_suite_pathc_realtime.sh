#!/usr/bin/env bash
# Per-attack Path C REAL-TIME harness.
#
# Live inference while traffic flows through the Docker testbed:
#   - sec_attacker  → OVS bridge (sec-br) → sec_victim   [traffic plane]
#   - HOST sees sec-br as a netdev; rustiflow realtime attaches eBPF there
#   - HOST python3 -m modular_inference tails the live CSV
#   - tcpreplay runs INSIDE sec_attacker (docker exec)
#
# Why host-side capture instead of sec_inference container?
# Kernel 7.0.8-zen breaks docker network recreate on OVS-as-bridge networks
# ("operation not supported" adding veth). sec_inference can't restart.
# The OVS bridge sec-br is visible from the host, so rustiflow on the host
# captures the same mirrored traffic the inference container would see —
# no recreate needed, fully live, full Path C topology preserved.
#
# REQUIRES sudo (rustiflow realtime + eBPF). Run as:
#   sudo -E bash scripts/run_attack_suite_pathc_realtime.sh datasets/MQTT-IoT/dataset.yaml
#   make attack-suite-pathc-realtime DATASET=mqtt-iot   (target wraps the sudo check)
#
# Env knobs:
#   BRIDGE_IFACE=veth-attacker      — host-visible bridge (default veth-attacker)
#   ATTACKER_IFACE=eth0      — iface inside attacker container
#   MBPS=10                  — tcpreplay rate (0 = topspeed)
#   STARTUP_GRACE=4          — seconds to wait for rustiflow + inference to attach
#   SETTLE_SECS=15           — quiet window after tcpreplay before stop
#   INFER_DURATION=3600      — upper bound for inference loop

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUSTIFLOW_BIN="${RUSTIFLOW_BIN:-$REPO_ROOT/RustiFlow/target/release/rustiflow}"
MODEL_PATH="${MODEL_PATH:-$REPO_ROOT/modular_inference/models/xgboost_cic.joblib}"
BRIDGE_IFACE="${BRIDGE_IFACE:-veth-attacker}"
ATTACKER_IFACE="${ATTACKER_IFACE:-eth0}"
MBPS="${MBPS:-10}"
STARTUP_GRACE="${STARTUP_GRACE:-4}"
SETTLE_SECS="${SETTLE_SECS:-15}"
INFER_DURATION="${INFER_DURATION:-3600}"

if [ "$(id -u)" -ne 0 ]; then
    echo "❌ Must run as root (rustiflow realtime + eBPF need privileges)"
    echo "   Re-run:  sudo -E bash $0 $*"
    exit 1
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <dataset.yaml> [--only attack1,attack2] [--skip a,b]"
    exit 1
fi

DATASET_YAML="$1"
shift
[ -f "$DATASET_YAML" ] || { echo "❌ dataset.yaml not found: $DATASET_YAML"; exit 1; }
DATASET_YAML="$(cd "$(dirname "$DATASET_YAML")" && pwd)/$(basename "$DATASET_YAML")"

ONLY=""
SKIP=""
while [ $# -gt 0 ]; do
    case "$1" in
        --only) ONLY="$2"; shift 2 ;;
        --skip) SKIP="$2"; shift 2 ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

# Containers required.
for ctr in sec_attacker sec_switch sec_victim sec_monitor; do
    if ! docker ps --format "{{.Names}}" | grep -q "^${ctr}$"; then
        echo "❌ Container $ctr not running. Bring up testbed:"
        echo "    cd sec-testbed && docker compose up -d switch victim monitor attacker"
        exit 1
    fi
done

# Bridge must exist on host.
if ! ip link show "$BRIDGE_IFACE" >/dev/null 2>&1; then
    echo "❌ Bridge $BRIDGE_IFACE not visible on host."
    echo "   Check: ip link | grep -E 'br|ovs'"
    exit 1
fi

[ -x "$RUSTIFLOW_BIN" ] || { echo "❌ rustiflow binary not found at $RUSTIFLOW_BIN"; exit 1; }
[ -f "$MODEL_PATH" ]   || { echo "❌ model not found at $MODEL_PATH"; exit 1; }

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

RUSTIFLOW_PID=""
INFERENCE_PID=""
cleanup_procs() {
    [ -n "$INFERENCE_PID" ] && kill -TERM "$INFERENCE_PID" 2>/dev/null
    [ -n "$RUSTIFLOW_PID" ] && kill -INT "$RUSTIFLOW_PID" 2>/dev/null
    sleep 1
    [ -n "$INFERENCE_PID" ] && kill -KILL "$INFERENCE_PID" 2>/dev/null
    [ -n "$RUSTIFLOW_PID" ] && kill -KILL "$RUSTIFLOW_PID" 2>/dev/null
    wait 2>/dev/null || true
    RUSTIFLOW_PID=""
    INFERENCE_PID=""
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
    local live_csv="/tmp/sec_pathc_rt_${attack_type}.csv"
    : > "$live_csv"
    chmod 666 "$live_csv"

    echo ""
    echo "════════════════════════════════════════════════════════════════"
    echo "▶  $attack_type   ($description)   [Path C — REAL-TIME]"
    echo "   pcap (host):   $pcap_host  ($(du -h "$pcap_host" | cut -f1))"
    echo "   pcap (cont):   $pcap_container"
    echo "   bridge:        $BRIDGE_IFACE (host-visible OVS)"
    echo "   replay rate:   ${MBPS}Mbps from sec_attacker"
    echo "   live csv:      $live_csv"
    echo "   results dir:   $out_dir"
    echo "════════════════════════════════════════════════════════════════"

    # Stage 1: rustiflow realtime on bridge.
    echo "   🐍 rustiflow realtime → $BRIDGE_IFACE..."
    RUST_LOG="${RUST_LOG:-info}" "$RUSTIFLOW_BIN" \
        --features "$FEATURE_SET" \
        --output csv --export-path "$live_csv" \
        --header --early-export 5 --active-timeout 60 --idle-timeout 10 \
        --threads 4 \
        realtime "$BRIDGE_IFACE" >"$out_dir/rustiflow.log" 2>&1 &
    RUSTIFLOW_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$RUSTIFLOW_PID" 2>/dev/null; then
        echo "   ❌ rustiflow exited early — log:"
        tail -10 "$out_dir/rustiflow.log"
        RUSTIFLOW_PID=""
        return 1
    fi
    echo "   ✅ rustiflow PID=$RUSTIFLOW_PID"

    # Stage 2: python inference tailing live CSV.
    local config_yaml="$out_dir/config.yaml"
    cat > "$config_yaml" <<YAMLEOF
name: pathc_rt_${attack_type}
run_id: ${attack_type}_$(date +%s)
ingester:
  type: csv
  file_path: $live_csv
  batch_size: 32
  tail: true
  poll_interval: 0.2
preprocessor:
  type: validator
  feature_schema: $FEATURE_SET
reasoning:
  type: noop
inference_model:
  type: xgboost
  model_path: $MODEL_PATH
  feature_schema: $FEATURE_SET
  confidence_threshold: 0.5
postprocessor:
  type: threshold
  threshold: 0.5
loggers:
  - type: json
    output_path: $out_dir/predictions.jsonl
  - type: sqlite
    output_path: $out_dir/results.db
  - type: text
    output_path: $out_dir/predictions.log
YAMLEOF

    rm -f "$out_dir/results.db" "$out_dir/predictions.jsonl" "$out_dir/predictions.log" 2>/dev/null

    echo "   🧠 python inference (tail mode, live)..."
    cd "$REPO_ROOT"
    python3 -m modular_inference "$config_yaml" --duration "$INFER_DURATION" \
        > "$out_dir/inference.log" 2>&1 &
    INFERENCE_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$INFERENCE_PID" 2>/dev/null; then
        echo "   ❌ inference exited early — log:"
        tail -10 "$out_dir/inference.log"
        cleanup_procs
        return 1
    fi
    echo "   ✅ inference PID=$INFERENCE_PID"

    # Stage 3: tcpreplay inside attacker.
    echo "   ▶  docker exec sec_attacker tcpreplay (live traffic now flowing)..."
    local rate_arg
    if [ "$MBPS" = "0" ]; then rate_arg="--topspeed"; else rate_arg="--mbps=$MBPS"; fi
    docker exec sec_attacker tcpreplay --intf1="$ATTACKER_IFACE" $rate_arg "$pcap_container" 2>&1 \
        | tee "$out_dir/tcpreplay.log" | tail -8

    # Stage 4: settle to capture late flows.
    echo "   ⏳ settling ${SETTLE_SECS}s for flow timeouts + late predictions..."
    sleep "$SETTLE_SECS"

    # Stage 5: stop.
    echo "   🛑 stopping inference + rustiflow..."
    cleanup_procs

    # Stage 6: metrics.
    local biflow_arg=""
    if [ -n "$biflow" ] && [ -f "$BIFLOW_BASE/$biflow" ]; then
        biflow_arg="BIFLOW=$BIFLOW_BASE/$biflow"
    fi
    echo "   📊 computing metrics..."
    make metrics DB="$out_dir/results.db" $biflow_arg 2>&1 | tee "$out_dir/metrics.txt" | tail -15 || true

    # Stage 7: manifest.
    local n_csv
    n_csv=$(( $(wc -l < "$live_csv" 2>/dev/null || echo 1) - 1 ))
    python3 - "$out_dir" "$attack_type" "$pcap" "$biflow" "$description" "$n_csv" "$BRIDGE_IFACE" "$MBPS" <<'PYEOF'
import json, sys, sqlite3, os, time
out_dir, attack_type, pcap, biflow, description, n_csv, iface, mbps = sys.argv[1:9]
db = os.path.join(out_dir, "results.db")
n = n_attack = 0
avg_lat = 0.0
if os.path.exists(db):
    c = sqlite3.connect(db); cur = c.cursor()
    try:
        n = cur.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
        n_attack = cur.execute("SELECT COUNT(*) FROM predictions WHERE predicted_label='1'").fetchone()[0]
        avg_lat = cur.execute("SELECT ROUND(AVG(total_latency_ms),3) FROM predictions").fetchone()[0] or 0.0
    except Exception as e:
        print(f"   ⚠️  sqlite read failed: {e}")
    c.close()

tx_packets = 0
try:
    for line in open(os.path.join(out_dir, "tcpreplay.log")):
        if "Actual:" in line and "packets" in line:
            tx_packets = int(line.split()[1]); break
except Exception: pass

m = {
    "attack_type": attack_type, "pcap": pcap, "biflow": biflow or None,
    "description": description,
    "mode": "path_c_realtime_host_bridge",
    "iface_attacker": "eth0", "iface_host_capture": iface,
    "rate_mbps": mbps,
    "tcpreplay_tx_packets": tx_packets,
    "rustiflow_flows_extracted": int(n_csv),
    "predictions_total": n,
    "predictions_attack": n_attack,
    "predictions_benign": n - n_attack,
    "attack_ratio": round(n_attack / n, 4) if n else 0.0,
    "avg_total_latency_ms": avg_lat,
    "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
open(os.path.join(out_dir, "manifest.json"), "w").write(json.dumps(m, indent=2))
print(f"   ✅ tx={tx_packets} | {n_csv} flows | {n} preds | atk={n_attack} ({m['attack_ratio']*100:.1f}%) | lat={avg_lat}ms")
PYEOF

    # Keep live CSV next to results for forensics (small, tiny per run).
    if [ -f "$live_csv" ]; then
        cp -f "$live_csv" "$out_dir/live_flows.csv" 2>/dev/null || true
        rm -f "$live_csv" 2>/dev/null || true
    fi
}

echo ""
echo "🚀 Path C REAL-TIME suite: $DATASET_NAME"
echo "   attacker(eth0) → OVS(sec-br) → victim    |   host rustiflow on $BRIDGE_IFACE"
echo "   rate=${MBPS}Mbps  settle=${SETTLE_SECS}s"
echo "   model:    $MODEL_PATH"
echo "   results → $RESULTS_BASE"
[ -n "$ONLY" ] && echo "   --only:  $ONLY"
[ -n "$SKIP" ] && echo "   --skip:  $SKIP"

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
print(f"\n📋 Path C real-time summary: {out}")
print(f"{'attack_type':<18} {'tx_pkts':>10} {'flows':>8} {'preds':>8} {'atk':>8} {'ratio':>7} {'lat_ms':>8}")
print("─" * 82)
for r in summary:
    tx = r.get('tcpreplay_tx_packets', 0)
    print(f"{r['attack_type']:<18} {tx:>10} {r.get('rustiflow_flows_extracted',0):>8} "
          f"{r['predictions_total']:>8} {r['predictions_attack']:>8} "
          f"{r['attack_ratio']*100:>6.1f}% {r['avg_total_latency_ms']:>8}")
PYEOF

echo ""
echo "✅ Path C real-time suite complete: $RESULTS_BASE"
