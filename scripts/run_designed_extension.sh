#!/bin/bash
# Designed extension sweep — the 4 OFAT/surface tiers that compose with the base
# 180-cell grid (output/results_ablation/custom_sweep_loadbalance). Each tier maps
# to one research question; see thesis_diagrams/journal/EXPERIMENT_DESIGN.md.
#
# Robustness: headline tiers (T1 scaling, T2 saturation) run x3 reps into SEPARATE
# dirs so replicates are not blocked by the per-line dedup in run_custom_ablation.sh.
# scripts/aggregate_reps.py then collapses reps to mean +/- 95% CI for error bars.
#
# Safety: refuses to start while the base sweep is still running (one pipeline per box;
# concurrent runs would poison the CPU/throughput numbers). All timing/metric knobs
# stay at default — no settle/drain/grace/metrics changes.
#
# Run (non-root, after base run's .DONE; one-time setcap + docker group):
#   bash scripts/run_designed_extension.sh
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# --- Safety guard: never run two pipelines on one box ---
if pgrep -f 'run_custom_ablation.sh' >/dev/null 2>&1; then
    echo "❌ A sweep (run_custom_ablation.sh) is still running. Wait for it to finish."
    echo "   Concurrent pipelines contend for CPU/RAM and invalidate the resource metrics."
    exit 1
fi

export MB_NSQ_CHANNEL="${MB_NSQ_CHANNEL:-workers}"   # enforce load-balance

# tier_name | config_file | reps
TIERS=(
    "extend_t1_scaling|ablation_configs/extend_t1_scaling.env|3"
    "extend_t2_saturation|ablation_configs/extend_t2_saturation.env|3"
    "extend_t3_latency|ablation_configs/extend_t3_latency.env|1"
    "extend_t4_threads|ablation_configs/extend_t4_threads.env|1"
)

OUT_ROOT="$REPO_ROOT/output/results_ablation"
START=$(date -u +%FT%TZ)
echo "=================================================================="
echo " Designed extension sweep — 4 tiers, load-balance, default knobs"
echo " started: $START"
echo "=================================================================="

for entry in "${TIERS[@]}"; do
    IFS='|' read -r name file reps <<< "$entry"
    for r in $(seq 1 "$reps"); do
        cfgname="${name}_rep${r}"
        echo ""
        echo "------------------------------------------------------------------"
        echo " TIER $name  rep $r/$reps  ->  $OUT_ROOT/$cfgname"
        echo "------------------------------------------------------------------"
        ABLATION_CONFIG_FILE="$file" \
        ABLATION_CONFIG_NAME="$cfgname" \
        MB_NSQ_CHANNEL="$MB_NSQ_CHANNEL" \
        bash "$REPO_ROOT/scripts/run_custom_ablation.sh"
        echo " tier $name rep $r exited rc=$?"
    done
done

END=$(date -u +%FT%TZ)
echo ""
echo "== all tiers done ($START -> $END) ; aggregating replicates =="
python3 "$REPO_ROOT/scripts/aggregate_reps.py" \
    --root "$OUT_ROOT" \
    --out "$OUT_ROOT/extend_aggregated.csv" | tee "$OUT_ROOT/EXTEND_AGGREGATE.txt"
ARC=${PIPESTATUS[0]}

{
    echo "started:    $START"
    echo "ended:      $END"
    echo "tiers:      ${TIERS[*]}"
    echo "aggregated: $OUT_ROOT/extend_aggregated.csv"
    echo "aggregate_rc: $ARC"
} > "$OUT_ROOT/.EXTENSION_DONE"
echo "✅ extension complete — sentinel: $OUT_ROOT/.EXTENSION_DONE"
echo "   aggregated (mean +/- 95% CI): $OUT_ROOT/extend_aggregated.csv"
exit "$ARC"
