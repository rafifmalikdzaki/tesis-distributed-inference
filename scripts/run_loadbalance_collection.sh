#!/bin/bash
# Load-balance ablation data-collection wrapper + completion guard.
#
# Runs the instrumented sweep (load-balance topology + CPU/RAM sampler + granular TTD),
# validates the output, and drops a sentinel so the doc-sync (Phase 2) can trigger on
# real data. Writes to a SEPARATE results dir so the archived fan-out dataset is intact.
#
# Non-root (one-time: bash scripts/setcap_rustiflow.sh + be in the docker group):
#   MICRO=1 bash scripts/run_loadbalance_collection.sh   # 1-cell validation first
#   bash scripts/run_loadbalance_collection.sh           # full grid (custom_sweep.env)
# (root still works too.)
#
# Sentinel (watched by the Phase 2 trigger):
#   <results>/.DONE     written on validation PASS (+ verdict)
#   <results>/.FAILED   written on validation FAIL
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if [ "${MICRO:-0}" = "1" ]; then
    export ABLATION_CONFIG_FILE="ablation_configs/custom_sweep_micro.env"
    export ABLATION_CONFIG_NAME="custom_sweep_micro"
else
    export ABLATION_CONFIG_FILE="${ABLATION_CONFIG_FILE:-ablation_configs/custom_sweep.env}"
    export ABLATION_CONFIG_NAME="${ABLATION_CONFIG_NAME:-custom_sweep_loadbalance}"
fi
export MB_NSQ_CHANNEL="${MB_NSQ_CHANNEL:-workers}"   # enforce load-balance

OUT_DIR="$REPO_ROOT/output/results_ablation/$ABLATION_CONFIG_NAME"
SUMMARY="$OUT_DIR/summary_results.csv"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/.DONE" "$OUT_DIR/.FAILED"

echo "=================================================================="
echo " Load-balance collection"
echo "   config:  $ABLATION_CONFIG_FILE"
echo "   out dir: $OUT_DIR"
echo "   channel: $MB_NSQ_CHANNEL (shared = load-balance)"
echo "=================================================================="

START=$(date -u +%FT%TZ)
bash "$REPO_ROOT/scripts/run_custom_ablation.sh"
RC=$?
END=$(date -u +%FT%TZ)

echo ""
echo "== sweep exited rc=$RC ; validating =="
python3 "$REPO_ROOT/scripts/validate_loadbalance.py" "$SUMMARY" | tee "$OUT_DIR/VALIDATION.txt"
VRC=${PIPESTATUS[0]}

{
    echo "started:  $START"
    echo "ended:    $END"
    echo "sweep_rc: $RC"
    echo "config:   $ABLATION_CONFIG_FILE"
    echo "summary:  $SUMMARY"
} > "$OUT_DIR/.collection_meta"

if [ "$VRC" -eq 0 ]; then
    cp "$OUT_DIR/.collection_meta" "$OUT_DIR/.DONE"
    echo "verdict:  PASS" >> "$OUT_DIR/.DONE"
    echo "✅ validation PASS — sentinel: $OUT_DIR/.DONE"
else
    cp "$OUT_DIR/.collection_meta" "$OUT_DIR/.FAILED"
    echo "verdict:  FAIL" >> "$OUT_DIR/.FAILED"
    echo "❌ validation FAIL — sentinel: $OUT_DIR/.FAILED (do not sync docs on this data)"
fi
exit "$VRC"
