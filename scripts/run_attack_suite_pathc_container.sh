#!/usr/bin/env bash
# Containerized per-attack tcpreplay harness — Path C.
# Run from repo root.
#
# All processing (capturing, RustiFlow feature extraction, modular_inference,
# metrics, and summaries) runs entirely inside the docker containers.
# No host-side Python or RustiFlow dependencies are required.

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MBPS="${MBPS:-10}"
SETTLE_SECS="${SETTLE_SECS:-10}"
INFER_DURATION="${INFER_DURATION:-1800}"
MONITOR_IFACE="${MONITOR_IFACE:-eth0}"
ATTACKER_IFACE="${ATTACKER_IFACE:-eth0}"

if [ $# -lt 1 ]; then
    echo "Usage: $0 <dataset.yaml> [--only attack1,attack2] [--skip a,b]"
    exit 1
fi

DATASET_YAML="$1"
shift
[ -f "$DATASET_YAML" ] || { echo "❌ dataset.yaml not found: $DATASET_YAML"; exit 1; }
DATASET_YAML_CONTAINER="/datasets/$(echo "$(cd "$(dirname "$DATASET_YAML")" && pwd)/$(basename "$DATASET_YAML")" | sed "s|^${REPO_ROOT}/datasets/||")"

ONLY=""
SKIP=""
while [ $# -gt 0 ]; do
    case "$1" in
        --only) ONLY="$2"; shift 2 ;;
        --skip) SKIP="$2"; shift 2 ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

for ctr in sec_attacker sec_switch sec_monitor sec_victim sec_inference; do
    if ! docker ps --format "{{.Names}}" | grep -q "^${ctr}$"; then
        echo "❌ Container $ctr not running. Bring up the testbed first:"
        echo "    cd sec-testbed && docker compose up -d switch victim monitor attacker inference"
        exit 1
    fi
done

read_yaml() {
    docker exec -i sec_inference python3 - "$DATASET_YAML_CONTAINER" "$@" <<'PYEOF'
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

# Results base directory under /ids_results inside the containers
RESULTS_BASE="/ids_results/results/$DATASET_NAME"
RESULTS_BASE_HOST="$REPO_ROOT/sec-testbed/data/ids_results/results/$DATASET_NAME"
mkdir -p "$RESULTS_BASE_HOST"

cleanup_capture() {
    docker exec sec_monitor pkill -INT tcpdump 2>/dev/null || true
    sleep 1
    docker exec sec_monitor pkill -KILL tcpdump 2>/dev/null || true
}
trap cleanup_capture EXIT INT TERM

run_one() {
    local pair_json="$1"
    local pcap biflow attack_type description
    pcap=$(docker exec sec_inference python3 -c "import json,sys; print(json.loads(sys.argv[1])['pcap'])" "$pair_json")
    biflow=$(docker exec sec_inference python3 -c "import json,sys; print(json.loads(sys.argv[1]).get('biflow') or '')" "$pair_json")
    attack_type=$(docker exec sec_inference python3 -c "import json,sys; print(json.loads(sys.argv[1])['attack_type'])" "$pair_json")
    description=$(docker exec sec_inference python3 -c "import json,sys; print(json.loads(sys.argv[1]).get('description',''))" "$pair_json")

    if [ -n "$ONLY" ] && ! [[ ",$ONLY," == *",$attack_type,"* ]]; then return 0; fi
    if [ -n "$SKIP" ] &&   [[ ",$SKIP," == *",$attack_type,"* ]]; then echo "  ⏭️   $attack_type (skip)"; return 0; fi

    local pcap_container="/datasets/$(echo "$PCAP_BASE/$pcap" | sed "s|^${REPO_ROOT}/datasets/||")"
    local biflow_container=""
    if [ -n "$biflow" ]; then
        biflow_container="/datasets/$(echo "$BIFLOW_BASE/$biflow" | sed "s|^${REPO_ROOT}/datasets/||")"
    fi

    local out_dir="$RESULTS_BASE/$attack_type"
    local out_dir_host="$RESULTS_BASE_HOST/$attack_type"
    mkdir -p "$out_dir_host"

    docker exec sec_inference mkdir -p "$out_dir"
    docker exec sec_inference mkdir -p "$out_dir/metrics_export"

    local cap_name="$out_dir/captured.pcap"

    echo ""
    echo "════════════════════════════════════════════════════════════════"
    echo "▶  $attack_type   ($description)   [Path C — Containerized]"
    echo "   pcap (container): $pcap_container"
    echo "   capture target:   sec_monitor:$cap_name  (iface $MONITOR_IFACE)"
    echo "   replay rate:      ${MBPS}Mbps"
    echo "   results dir:      $out_dir"
    echo "════════════════════════════════════════════════════════════════"

    # Stage 1: start tcpdump on monitor.
    echo "   📡 Starting tcpdump on sec_monitor:$MONITOR_IFACE..."
    docker exec sec_monitor rm -f "$cap_name" 2>/dev/null || true
    docker exec -d sec_monitor sh -c "tcpdump -i $MONITOR_IFACE -w $cap_name -U"
    sleep 2
    if ! docker exec sec_monitor pgrep -x tcpdump >/dev/null; then
        echo "   ❌ tcpdump failed to start on monitor"
        return 1
    fi

    # Stage 2: tcpreplay on attacker.
    echo "   ▶  tcpreplay on sec_attacker:$ATTACKER_IFACE..."
    local rate_arg
    if [ "$MBPS" = "0" ]; then rate_arg="--topspeed"; else rate_arg="--mbps=$MBPS"; fi
    
    # Store tcpreplay.log directly into our host dir so we can tee/read it
    docker exec sec_attacker tcpreplay --intf1="$ATTACKER_IFACE" $rate_arg "$pcap_container" 2>&1 \
        | grep -v -E "Warning in flows.c|unsupported DLT type" \
        | tee "$out_dir_host/tcpreplay.log" | tail -8

    # Stage 3: settle.
    echo "   ⏳ Settling ${SETTLE_SECS}s..."
    sleep "$SETTLE_SECS"

    # Stage 4: stop tcpdump.
    cleanup_capture
    sleep 1

    if ! docker exec sec_inference [ -s "$cap_name" ]; then
        echo "   ❌ Capture file missing or empty inside container: $cap_name"
        return 1
    fi

    # Get captured packets count inside container using tcpdump
    local cap_pkts
    cap_pkts=$(docker exec sec_monitor sh -c "tcpdump -r $cap_name -n 2>/dev/null | wc -l" || echo "?")
    echo "   ✅ Captured $cap_pkts packets inside monitor"

    # Stage 5: RustiFlow extract inside sec_inference container.
    local flows_csv="$out_dir/flows.csv"
    echo "   🔧 Extracting features (RustiFlow → CSV)..."
    docker exec sec_inference rustiflow \
        --features "$FEATURE_SET" \
        --output csv --export-path "$flows_csv" \
        --header --active-timeout 3600 --idle-timeout 120 --threads 4 \
        pcap "$cap_name" 2>&1 | tail -3 || { echo "   ❌ RustiFlow failed"; return 1; }
    
    local n_flows
    n_flows=$(docker exec sec_inference sh -c "wc -l < $flows_csv 2>/dev/null" || echo 1)
    n_flows=$(( n_flows - 1 ))
    echo "   ✅ extracted $n_flows flows"

    # Stage 6: modular_inference config inside container.
    docker exec -i sec_inference sh -c "cat > $out_dir/config.yaml" <<YAMLEOF
name: pathc_${attack_type}
run_id: ${attack_type}_$(date +%s)
ingester:
  type: csv
  file_path: $flows_csv
  batch_size: 64
  tail: false
preprocessor:
  type: validator
  feature_schema: $FEATURE_SET
reasoning:
  type: noop
inference_model:
  type: xgboost
  model_path: /data/models/xgboost_cic.joblib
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

    # Stage 7: run inference in sec_inference container.
    echo "   🧠 Running inference (max ${INFER_DURATION}s)..."
    docker exec sec_inference python3 -m modular_inference "$out_dir/config.yaml" --duration "$INFER_DURATION" 2>&1 | tail -3

    # Stage 8: compute metrics in sec_inference container.
    if [ -n "$biflow_container" ]; then
        echo "   🏷  Labelling predictions from $biflow_container…"
        docker exec sec_inference python3 -m modular_inference.metrics.label_predictions "$out_dir/results.db" "$biflow_container"
    fi
    echo "   📊 Computing metrics..."
    docker exec sec_inference sh -c "python3 -m modular_inference.metrics.analyzer $out_dir/results.db $out_dir/metrics_export" 2>&1 | tee "$out_dir_host/metrics.txt" | tail -15

    # Stage 9: parse tcpreplay tx + generate manifest.json inside container.
    # Copy host log files back to container so container python script can read them.
    docker exec sec_inference sh -c "cat > $out_dir/tcpreplay.log" < "$out_dir_host/tcpreplay.log"
    docker exec sec_inference sh -c "cat > $out_dir/metrics.txt" < "$out_dir_host/metrics.txt"

    docker exec -i sec_inference python3 - "$out_dir" "$attack_type" "$pcap" "$biflow" "$description" "$n_flows" "$cap_pkts" "$MBPS" <<'PYEOF'
import json, sys, sqlite3, os, time
out_dir, attack_type, pcap, biflow, description, n_flows, cap_pkts, mbps = sys.argv[1:9]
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

try: cap_pkts_int = int(cap_pkts)
except Exception: cap_pkts_int = 0

drop_rate = round(1 - cap_pkts_int / tx_packets, 4) if tx_packets else None

m = {
    "attack_type": attack_type, "pcap": pcap, "biflow": biflow or None,
    "description": description,
    "mode": "path_c_containerized",
    "iface_attacker": "eth0", "iface_monitor": "eth0",
    "rate_mbps": mbps,
    "tcpreplay_tx_packets": tx_packets,
    "monitor_captured_packets": cap_pkts_int,
    "packet_drop_rate": drop_rate,
    "rustiflow_flows_extracted": int(n_flows),
    "predictions_total": n,
    "predictions_attack": n_attack,
    "predictions_benign": n - n_attack,
    "attack_ratio": round(n_attack / n, 4) if n else 0.0,
    "avg_total_latency_ms": avg_lat,
    "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
open(os.path.join(out_dir, "manifest.json"), "w").write(json.dumps(m, indent=2))
pdr_str = f"{drop_rate*100:.1f}%" if drop_rate is not None else "n/a"
print(f"   ✅ tx={tx_packets} cap={cap_pkts_int} drop={pdr_str} | {n} preds | atk={n_attack} ({m['attack_ratio']*100:.1f}%) | lat={avg_lat}ms")
PYEOF
}

echo ""
echo "🚀 Containerized Path C tcpreplay suite: $DATASET_NAME"
echo "   attacker→switch→victim, mirrored to monitor (tcpdump)"
echo "   rate=${MBPS}Mbps  settle=${SETTLE_SECS}s"
echo "   results → $RESULTS_BASE_HOST"
[ -n "$ONLY" ] && echo "   --only:  $ONLY"
[ -n "$SKIP" ] && echo "   --skip:  $SKIP"

while IFS= read -r pair; do
    run_one "$pair" || echo "   ⚠️  pair failed, continuing..."
done < <(read_yaml pairs)

docker exec -i sec_inference python3 - "$RESULTS_BASE" <<'PYEOF'
import json, os, sys, glob
base = sys.argv[1]
summary = []
for mf in sorted(glob.glob(os.path.join(base, "*", "manifest.json"))):
    try: summary.append(json.load(open(mf)))
    except Exception: pass
out = os.path.join(base, "suite_summary.json")
open(out, "w").write(json.dumps({"runs": summary, "total_attacks": len(summary)}, indent=2))
print(f"\n📋 Path C suite summary: {out}")
print(f"{'attack_type':<18} {'tx':>8} {'cap':>8} {'drop':>7} {'flows':>8} {'preds':>8} {'atk':>8} {'lat_ms':>8}")
print("─" * 88)
for r in summary:
    tx = r.get('tcpreplay_tx_packets', 0)
    cap = r.get('monitor_captured_packets', 0)
    pdr = r.get('packet_drop_rate')
    pdr_s = f"{pdr*100:.1f}%" if pdr is not None else "n/a"
    print(f"{r['attack_type']:<18} {tx:>8} {cap:>8} {pdr_s:>7} "
          f"{r.get('rustiflow_flows_extracted',0):>8} {r['predictions_total']:>8} "
          f"{r['predictions_attack']:>8} {r['avg_total_latency_ms']:>8}")
PYEOF

echo ""
echo "✅ Containerized Path C suite complete: $RESULTS_BASE_HOST"
