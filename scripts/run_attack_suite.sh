#!/usr/bin/env bash
# Per-attack inference + metrics harness — Docker-free local mode.
#
# For each pcap in dataset.yaml:
#   1. RustiFlow extracts CIC features → CSV
#   2. modular_inference processes CSV → results.db + predictions.jsonl + .log
#   3. Outputs land in output/results/<dataset-name>/<attack_type>/
#   4. make metrics computes thesis metrics with biflow ground truth (if present)
#
# Avoids the kernel 7.0.8-zen OVS bridge bug that breaks docker recreate.
#
# Usage:
#   scripts/run_attack_suite.sh datasets/MQTT-IoT/dataset.yaml
#   scripts/run_attack_suite.sh datasets/MQTT-IoT/dataset.yaml --only scan_aggressive
#   scripts/run_attack_suite.sh datasets/MQTT-IoT/dataset.yaml --skip sparta_recon,combined
#   RUSTIFLOW_BIN=/path/to/rustiflow scripts/run_attack_suite.sh ...

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUSTIFLOW_BIN="${RUSTIFLOW_BIN:-$REPO_ROOT/RustiFlow/target/release/rustiflow}"
MODEL_PATH="${MODEL_PATH:-$REPO_ROOT/modular_inference/models/xgboost_cic.joblib}"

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

[ -x "$RUSTIFLOW_BIN" ] || { echo "❌ rustiflow binary not found at $RUSTIFLOW_BIN — run 'make build-rustiflow'"; exit 1; }
[ -f "$MODEL_PATH" ]   || { echo "❌ model not found at $MODEL_PATH — run 'make train DATASET=<name>'"; exit 1; }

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
    print(data.get("model_name", "xgboost_cic"))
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
MODEL_NAME="${META[4]}"

DATASET_BASE="$(cd "$(dirname "$DATASET_YAML")" && pwd)"
PCAP_BASE="$DATASET_BASE/$PCAP_DIR"
BIFLOW_BASE="$DATASET_BASE/$BIFLOW_DIR"
RESULTS_BASE="$REPO_ROOT/output/results/$DATASET_NAME"
mkdir -p "$RESULTS_BASE"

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

    echo ""
    echo "════════════════════════════════════════════════════════════════"
    echo "▶  $attack_type   ($description)"
    echo "   pcap:        $pcap_host  ($(du -h "$pcap_host" | cut -f1))"
    echo "   results dir: $out_dir"
    echo "════════════════════════════════════════════════════════════════"

    # Stage 1: RustiFlow extract.
    local flows_csv="$out_dir/flows.csv"
    echo "   🔧 Extracting features (RustiFlow → CSV)..."
    "$RUSTIFLOW_BIN" \
        --features "$FEATURE_SET" \
        --output csv --export-path "$flows_csv" \
        --header --active-timeout 3600 --idle-timeout 120 --threads 4 \
        pcap "$pcap_host" 2>&1 | tail -3 || { echo "   ❌ RustiFlow failed"; return 1; }
    local n_flows
    n_flows=$(( $(wc -l < "$flows_csv") - 1 ))
    echo "   ✅ extracted $n_flows flows"

    # Stage 2: Inference (generate per-run config).
    local config_yaml="$out_dir/config.yaml"
    cat > "$config_yaml" <<YAMLEOF
name: suite_${attack_type}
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

    # Clean prior run.
    rm -f "$out_dir/results.db" "$out_dir/predictions.jsonl" "$out_dir/predictions.log" 2>/dev/null || true

    # Cap duration generously; tail=false ingester should exit on EOF, but
    # default --duration is inf which can hang on edge cases. 10 min upper bound.
    local infer_duration="${INFER_DURATION:-600}"
    echo "   🧠 Running inference (max ${infer_duration}s; exits at EOF)..."
    cd "$REPO_ROOT"
    python3 -m modular_inference "$config_yaml" --duration "$infer_duration" 2>&1 | tail -5 || { echo "   ❌ inference failed"; return 1; }

    # Stage 3: Metrics.
    local biflow_arg=""
    if [ -n "$biflow" ] && [ -f "$BIFLOW_BASE/$biflow" ]; then
        biflow_arg="BIFLOW=$BIFLOW_BASE/$biflow"
    fi
    echo "   📊 Computing metrics..."
    make metrics DB="$out_dir/results.db" $biflow_arg 2>&1 | tee "$out_dir/metrics.txt" | tail -15 || true

    # Stage 4: Manifest.
    python3 - "$out_dir" "$attack_type" "$pcap" "$biflow" "$description" "$n_flows" <<'PYEOF'
import json, sys, sqlite3, os, time
out_dir, attack_type, pcap, biflow, description, n_flows = sys.argv[1:7]
db = os.path.join(out_dir, "results.db")
n = n_attack = 0
avg_lat = p95_lat = 0.0
if os.path.exists(db):
    c = sqlite3.connect(db); cur = c.cursor()
    try:
        n = cur.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
        n_attack = cur.execute("SELECT COUNT(*) FROM predictions WHERE predicted_label='1'").fetchone()[0]
        avg_lat = cur.execute("SELECT ROUND(AVG(total_latency_ms),3) FROM predictions").fetchone()[0] or 0.0
    except Exception as e:
        print(f"   ⚠️  sqlite read failed: {e}")
    c.close()
m = {
    "attack_type": attack_type, "pcap": pcap, "biflow": biflow or None,
    "description": description,
    "rustiflow_flows_extracted": int(n_flows),
    "predictions_total": n,
    "predictions_attack": n_attack,
    "predictions_benign": n - n_attack,
    "attack_ratio": round(n_attack / n, 4) if n else 0.0,
    "avg_total_latency_ms": avg_lat,
    "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
open(os.path.join(out_dir, "manifest.json"), "w").write(json.dumps(m, indent=2))
print(f"   ✅ {n} preds | attack={n_attack} ({m['attack_ratio']*100:.1f}%) | lat={avg_lat}ms")
PYEOF
}

echo ""
echo "🚀 Attack suite: $DATASET_NAME  (local mode — no Docker)"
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
print(f"{'attack_type':<20} {'flows':>8} {'preds':>8} {'attack':>8} {'ratio':>7} {'lat_ms':>8}")
print("─" * 70)
for r in summary:
    print(f"{r['attack_type']:<20} {r['rustiflow_flows_extracted']:>8} "
          f"{r['predictions_total']:>8} {r['predictions_attack']:>8} "
          f"{r['attack_ratio']*100:>6.1f}% {r['avg_total_latency_ms']:>8}")
PYEOF

echo ""
echo "✅ Attack suite complete: $RESULTS_BASE"
