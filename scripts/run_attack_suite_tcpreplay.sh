#!/usr/bin/env bash
# Per-attack tcpreplay harness — live capture mode.
#
# Real-network simulation: for each pcap in dataset.yaml,
#   1. RustiFlow attaches eBPF to a loopback interface (realtime mode)
#   2. modular_inference tails the live CSV
#   3. tcpreplay sends the pcap over the same interface
#   4. After tcpreplay finishes + settle window, processes are stopped
#   5. Outputs copied to output/results/<dataset>/<attack_type>/
#   6. Thesis metrics computed (P/R/F1 if biflow present)
#
# REQUIRES sudo (rustiflow realtime + tcpreplay both need NET_ADMIN/raw sockets).
# Run as:   sudo -E bash scripts/run_attack_suite_tcpreplay.sh datasets/MQTT-IoT/dataset.yaml
#   or:    make attack-suite-replay DATASET=mqtt-iot
#
# Env knobs:
#   IFACE=lo               — interface to replay on (default lo)
#   MBPS=10                — tcpreplay rate (default 10 Mbps; 0 = topspeed)
#   SETTLE_SECS=15         — quiet window after tcpreplay before stopping inference
#   STARTUP_GRACE=3        — seconds to wait for rustiflow + inference to attach
#   INFER_DURATION=3600    — upper bound on inference run

set -uo pipefail
# NOTE: no -e because we trap and cleanup explicitly.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUSTIFLOW_BIN="${RUSTIFLOW_BIN:-$REPO_ROOT/RustiFlow/target/release/rustiflow}"
MODEL_PATH="${MODEL_PATH:-$REPO_ROOT/modular_inference/models/xgboost_cic.joblib}"
IFACE="${IFACE:-lo}"
MBPS="${MBPS:-10}"
SETTLE_SECS="${SETTLE_SECS:-15}"
STARTUP_GRACE="${STARTUP_GRACE:-3}"
INFER_DURATION="${INFER_DURATION:-3600}"

if [ "$(id -u)" -ne 0 ]; then
    echo "❌ Must run as root (rustiflow realtime + tcpreplay need privileges)"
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

[ -x "$RUSTIFLOW_BIN" ] || { echo "❌ rustiflow binary not found at $RUSTIFLOW_BIN"; exit 1; }
[ -f "$MODEL_PATH" ]   || { echo "❌ model not found at $MODEL_PATH"; exit 1; }
command -v tcpreplay >/dev/null || { echo "❌ tcpreplay not installed"; exit 1; }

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

RUSTIFLOW_PID=""
INFERENCE_PID=""
CURRENT_LIVE_CSV=""

cleanup_procs() {
    [ -n "$INFERENCE_PID" ] && kill -TERM "$INFERENCE_PID" 2>/dev/null
    [ -n "$RUSTIFLOW_PID" ] && kill -TERM "$RUSTIFLOW_PID" 2>/dev/null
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
    local live_csv="/tmp/sec_attack_suite_${attack_type}.csv"
    CURRENT_LIVE_CSV="$live_csv"
    : > "$live_csv"

    echo ""
    echo "════════════════════════════════════════════════════════════════"
    echo "▶  $attack_type   ($description)"
    echo "   pcap:        $pcap_host  ($(du -h "$pcap_host" | cut -f1))"
    echo "   iface:       $IFACE   rate: ${MBPS}Mbps"
    echo "   live csv:    $live_csv"
    echo "   results dir: $out_dir"
    echo "════════════════════════════════════════════════════════════════"

    # Stage 1: Start RustiFlow realtime in background.
    echo "   🐍 Starting RustiFlow realtime on $IFACE..."
    "$RUSTIFLOW_BIN" \
        --features "$FEATURE_SET" \
        --output csv --export-path "$live_csv" \
        --header --early-export 5 --active-timeout 60 --idle-timeout 10 \
        --threads 4 \
        realtime "$IFACE" >"$out_dir/rustiflow.log" 2>&1 &
    RUSTIFLOW_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$RUSTIFLOW_PID" 2>/dev/null; then
        echo "   ❌ RustiFlow exited early — check $out_dir/rustiflow.log"
        tail -10 "$out_dir/rustiflow.log"
        RUSTIFLOW_PID=""
        return 1
    fi
    echo "   ✅ RustiFlow PID=$RUSTIFLOW_PID"

    # Stage 2: Start inference tailing the live CSV.
    local config_yaml="$out_dir/config.yaml"
    cat > "$config_yaml" <<YAMLEOF
name: tcpreplay_${attack_type}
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

    echo "   🧠 Starting inference (tail mode)..."
    cd "$REPO_ROOT"
    python3 -m modular_inference "$config_yaml" --duration "$INFER_DURATION" \
        > "$out_dir/inference.log" 2>&1 &
    INFERENCE_PID=$!
    sleep "$STARTUP_GRACE"
    if ! kill -0 "$INFERENCE_PID" 2>/dev/null; then
        echo "   ❌ Inference exited early — check $out_dir/inference.log"
        tail -10 "$out_dir/inference.log"
        cleanup_procs
        return 1
    fi
    echo "   ✅ Inference PID=$INFERENCE_PID"

    # Stage 3: tcpreplay.
    echo "   ▶  tcpreplay sending..."
    local tcpr_args=()
    [ "$MBPS" != "0" ] && tcpr_args+=(--mbps="$MBPS") || tcpr_args+=(--topspeed)
    tcpreplay --intf1="$IFACE" "${tcpr_args[@]}" "$pcap_host" 2>&1 \
        | tee "$out_dir/tcpreplay.log" | tail -8

    # Stage 4: Settle.
    echo "   ⏳ Settling ${SETTLE_SECS}s (flow timeouts, late predictions)..."
    sleep "$SETTLE_SECS"

    # Stage 5: Stop processes.
    echo "   🛑 Stopping inference + rustiflow..."
    cleanup_procs

    # Stage 6: Metrics.
    local biflow_arg=""
    if [ -n "$biflow" ] && [ -f "$BIFLOW_BASE/$biflow" ]; then
        biflow_arg="BIFLOW=$BIFLOW_BASE/$biflow"
    fi
    echo "   📊 Computing metrics..."
    make metrics DB="$out_dir/results.db" $biflow_arg 2>&1 | tee "$out_dir/metrics.txt" | tail -15 || true

    # Stage 7: Manifest.
    local n_csv
    n_csv=$(( $(wc -l < "$live_csv" 2>/dev/null || echo 1) - 1 ))
    python3 - "$out_dir" "$attack_type" "$pcap" "$biflow" "$description" "$n_csv" "$IFACE" "$MBPS" "$pcap_host" <<'PYEOF'
import json, sys, sqlite3, os, time, subprocess
out_dir, attack_type, pcap, biflow, description, n_csv, iface, mbps, pcap_path = sys.argv[1:10]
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

# Extract tcpreplay tx count from log
tx_packets = 0
try:
    log = open(os.path.join(out_dir, "tcpreplay.log")).read()
    for line in log.splitlines():
        if "Actual:" in line and "packets" in line:
            tx_packets = int(line.split()[1])
            break
except Exception: pass

m = {
    "attack_type": attack_type, "pcap": pcap, "biflow": biflow or None,
    "description": description,
    "mode": "tcpreplay_realtime",
    "iface": iface, "rate_mbps": mbps,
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
print(f"   ✅ tx={tx_packets} pkts | {n} preds | attack={n_attack} ({m['attack_ratio']*100:.1f}%) | lat={avg_lat}ms")
PYEOF

    rm -f "$live_csv" 2>/dev/null || true
    CURRENT_LIVE_CSV=""
}

echo ""
echo "🚀 tcpreplay attack suite: $DATASET_NAME"
echo "   iface=$IFACE  rate=${MBPS}Mbps  settle=${SETTLE_SECS}s"
echo "   model:    $MODEL_PATH"
echo "   results → $RESULTS_BASE"
[ -n "$ONLY" ] && echo "   --only:  $ONLY"
[ -n "$SKIP" ] && echo "   --skip:  $SKIP"

while IFS= read -r pair; do
    run_one "$pair" || echo "   ⚠️  pair failed, continuing..."
done < <(read_yaml pairs)

# Aggregate summary.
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
print(f"{'attack_type':<20} {'tx_pkts':>10} {'flows':>8} {'preds':>8} {'attack':>8} {'ratio':>7} {'lat_ms':>8}")
print("─" * 80)
for r in summary:
    tx = r.get('tcpreplay_tx_packets', 0)
    print(f"{r['attack_type']:<20} {tx:>10} {r.get('rustiflow_flows_extracted',0):>8} "
          f"{r['predictions_total']:>8} {r['predictions_attack']:>8} "
          f"{r['attack_ratio']*100:>6.1f}% {r['avg_total_latency_ms']:>8}")
PYEOF

echo ""
echo "✅ tcpreplay suite complete: $RESULTS_BASE"
