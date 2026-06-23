#!/bin/bash
# Custom Ablation Study Automation Script for Thesis sweeps
# Sweeps multiple PCAPs, batch sizes, and timeout flush intervals.
# Enforces a strict CPU core cap to keep 4 cores free on a 20-core system.
# Usage (non-root; needs rustiflow eBPF caps + docker group — see scripts/setcap_rustiflow.sh):
#   ./scripts/run_custom_ablation.sh

set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

CONFIG_FILE="${ABLATION_CONFIG_FILE:-ablation_configs/custom_sweep.env}"
# Output dir is overridable so the load-balance re-run does NOT clobber the archived
# fan-out dataset (the thesis still cites it). For the corrected sweep:
#   ABLATION_CONFIG_NAME=custom_sweep_loadbalance ./scripts/run_custom_ablation.sh
CONFIG_NAME="${ABLATION_CONFIG_NAME:-custom_sweep}"
ABLATION_DIR="$REPO_ROOT/output/results_ablation/$CONFIG_NAME"
OUT_CSV="$ABLATION_DIR/summary_results.csv"
SAMPLER="$REPO_ROOT/scripts/resource_sampler.py"
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-0.2}"

mkdir -p "$ABLATION_DIR"

if [ ! -f "$CONFIG_FILE" ]; then
    echo "❌ Config file not found: $CONFIG_FILE"
    exit 1
fi

# Load custom config parameters
source "$CONFIG_FILE"

# Enforce LOAD-BALANCE topology (audit C1): all workers share one NSQ channel so each
# batch goes to exactly ONE worker. Without this the per-worker default would broadcast
# (fan-out) and inflate predictions. Exported so the make -> attack-suite -> worker chain
# inherits it; the run is invalid (and replication_factor >> 1) if it is unset.
export MB_NSQ_CHANNEL="${MB_NSQ_CHANNEL:-workers}"
echo "🔀 NSQ topology: load-balance (MB_NSQ_CHANNEL=$MB_NSQ_CHANNEL)"

# Convert space-separated strings to arrays
read -r -a TARGET_PCAPS <<< "$TARGET_PCAPS"
read -r -a MBPS_RATES <<< "$MBPS_RATES"
read -r -a BATCH_SIZES <<< "$BATCH_SIZES"
read -r -a FLUSH_INTERVALS <<< "$FLUSH_INTERVALS"
read -r -a WORKERS_COUNTS <<< "$WORKERS_COUNTS"
read -r -a RUSTIFLOW_THREADS_COUNTS <<< "$RUSTIFLOW_THREADS_COUNTS"
read -r -a XGB_THREADS_COUNTS <<< "$XGB_THREADS_COUNTS"

# Initialize CSV header if it doesn't exist
if [ ! -f "$OUT_CSV" ]; then
    echo "pcap,mbps_rate,workers,rustiflow_threads,xgb_threads,batch_size,flush_interval_ms,tx_packets,tx_mbps_actual,extracted_flows,flow_thru_fps,avg_latency_ms,inference_ms_per_row,attack_preds,total_preds,pred_thru_pps,attack_ratio,replication_factor,ttd_ingest_feat_mean,ttd_ingest_feat_p95,ttd_queue_mean,ttd_queue_p95,ttd_proc_mean,ttd_proc_p95,ttd_infer_mean,ttd_infer_p95,cpu_extract_mean,cpu_extract_peak,cpu_bridge_mean,cpu_bridge_peak,cpu_worker_mean,cpu_worker_peak,cpu_user_pct,cpu_kernel_pct,cpu_system_peak,rss_extract_mb_peak,rss_bridge_mb_peak,rss_worker_mb_peak,rss_total_mb_peak" > "$OUT_CSV"
fi

# Determine number of system cores
CORES=$(nproc)
MAX_PIPELINE_THREADS=$((CORES - 4))
if [ $MAX_PIPELINE_THREADS -lt 1 ]; then
    MAX_PIPELINE_THREADS=1
fi

CPU_RANGE="0-$((MAX_PIPELINE_THREADS - 1))"

echo "=========================================================="
echo "🚀 Starting Custom Thesis Ablation Sweep"
echo "System Cores: $CORES | Max Threads Allowed: $MAX_PIPELINE_THREADS (keeping 4 cores free)"
echo "CPU Affinity Capped via Taskset to: Cores $CPU_RANGE"
echo "PCAPs to Sweep: ${TARGET_PCAPS[*]}"
echo "Results will be saved to: $OUT_CSV"
echo "=========================================================="

# Calculate total runs (excluding skipped ones)
total_runs=0
for pcap in "${TARGET_PCAPS[@]}"; do
    for mbps in "${MBPS_RATES[@]}"; do
        for bs in "${BATCH_SIZES[@]}"; do
            for fi in "${FLUSH_INTERVALS[@]}"; do
                for w in "${WORKERS_COUNTS[@]}"; do
                    for rt in "${RUSTIFLOW_THREADS_COUNTS[@]}"; do
                        for xt in "${XGB_THREADS_COUNTS[@]}"; do
                            thread_sum=$((w * xt + rt))
                            if [ $thread_sum -le $MAX_PIPELINE_THREADS ]; then
                                total_runs=$((total_runs + 1))
                            fi
                        done
                    done
                done
            done
        done
    done
done

echo "🔍 Total scheduled runs matching CPU safety constraints: $total_runs"
echo ""
printf "%-18s | %-5s | %-4s | %-6s | %-6s | %-8s | %-8s | %-8s | %-10s | %-10s\n" "PCAP" "RUN" "MBPS" "WORKER" "RUST_T" "XGB_T" "BATCH_S" "FLUSH_T" "LATENCY" "PRED_P/S"
echo "------------------------------------------------------------------------------------------------------------------------"

current_run=1

for pcap in "${TARGET_PCAPS[@]}"; do
    for mbps in "${MBPS_RATES[@]}"; do
        for bs in "${BATCH_SIZES[@]}"; do
            for fi in "${FLUSH_INTERVALS[@]}"; do
                for w in "${WORKERS_COUNTS[@]}"; do
                    for rt in "${RUSTIFLOW_THREADS_COUNTS[@]}"; do
                        for xt in "${XGB_THREADS_COUNTS[@]}"; do
                            # CPU safety constraint
                            thread_sum=$((w * xt + rt))
                            if [ $thread_sum -gt $MAX_PIPELINE_THREADS ]; then
                                continue
                            fi

                            # Checkpoint / Resume check: Skip if already recorded in CSV
                            if [ -f "$OUT_CSV" ] && grep -q "^$pcap,$mbps,$w,$rt,$xt,$bs,$fi," "$OUT_CSV"; then
                                current_run=$((current_run + 1))
                                continue
                            fi
                            
                            # 1. Update the attack_suite.env file dynamically
                            cat <<EOF > "$REPO_ROOT/attack_suite.env"
WORKERS=$w
RUSTIFLOW_THREADS=$rt
MB_XGB_THREADS=$xt
BATCH_SIZE=$bs
FLUSH_INTERVAL_MS=$fi
MBPS=$mbps
INFER_DURATION=300
SETTLE_SECS=15
STARTUP_GRACE=2
EOF
                            
                            # 2. Pre-flight reaper: clear any straggler from a prior crashed
                            #    cell before launching. Safe between cells — prior cell's
                            #    cleanup_procs already returned, so this never races a live pool.
                            # Bracket-regex on first char so the pattern never matches
                            # this pkill's own (sudo) command line — avoids self-kill noise.
                            pkill -KILL -f "[m]ain.py --engine nsq" 2>/dev/null || true
                            pkill -KILL -f "[c]sv_nsq_bridge.py" 2>/dev/null || true
                            pkill -KILL -x rustiflow 2>/dev/null || true

                            # Consumer-side staleness guard (defense-in-depth). run_one clears
                            # these too, but ONLY if it is reached — when a cell's make fails
                            # before the pcap loop (e.g. prior rustiflow still holding the TC
                            # qdisc), run_one never runs and the PREVIOUS cell's manifest/db
                            # persist. The harness would then re-read them and record an identical
                            # duplicate row (observed: all cells = cell-1's 45856). Delete them
                            # here so a failed cell has NO manifest -> recorded as ERROR, not a dup.
                            rm -f "output/results/mqtt-iot/$pcap/manifest.json" \
                                  "output/results/mqtt-iot/$pcap/results.db" \
                                  "output/results/mqtt-iot/$pcap/live_flows.csv" \
                                  "output/results/mqtt-iot/$pcap/resource.json" 2>/dev/null || true

                            # Memory headroom guard: a loaded desktop + rustiflow (~4GB) +
                            # worker pool can brush the RAM ceiling -> OOM/swap freeze. Wait
                            # for free RAM before launching; also a short settle so the prior
                            # cell's rustiflow releases before this one allocates.
                            sleep "${INTERCELL_SETTLE:-4}"
                            MIN_AVAIL_MB="${MIN_AVAIL_MB:-6000}"
                            for _ in $(seq 1 36); do
                                avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
                                [ "${avail:-0}" -ge "$MIN_AVAIL_MB" ] && break
                                echo "   ⏳ low memory (${avail}MB avail < ${MIN_AVAIL_MB}MB) — waiting 5s..."
                                sleep 5
                            done

                            # 3. Launch the per-process CPU%/RAM sampler for this cell (audit C2).
                            #    Runs as the same (non-root) user as the pipeline; psutil reads
                            #    /proc stat/statm directly.
                            sampler_json="output/results/mqtt-iot/$pcap/resource.json"
                            mkdir -p "output/results/mqtt-iot/$pcap"
                            rm -f "$sampler_json"
                            python3 "$SAMPLER" --out "$sampler_json" --interval "$SAMPLE_INTERVAL" &
                            SAMPLER_PID=$!

                            # 4. Run the testbed for the specific PCAP
                            # Use the -only target — base target ignores ONLY and runs ALL attacks per cell.
                            # Bind the execution strictly to CPU_RANGE via taskset to keep cores idle.
                            # No sudo: rustiflow has eBPF caps (setcap), docker via group, taskset
                            # pins our own process — all non-root.
                            taskset -c "$CPU_RANGE" make attack-suite-pathc-realtime-mb-only DATASET="mqtt-iot" ONLY="$pcap" > /dev/null 2>&1 || true

                            # 5. Stop sampler; let it flush its reduced JSON.
                            kill -TERM "$SAMPLER_PID" 2>/dev/null || true
                            wait "$SAMPLER_PID" 2>/dev/null || true

                            # 6. Parse results from JSON manifest
                            manifest_path="output/results/mqtt-iot/$pcap/manifest.json"
                            
                            if [ -f "$manifest_path" ]; then
                                tx=$(jq -r '.tcpreplay_tx_packets' "$manifest_path")
                                tx_mbps=$(jq -r '.tcpreplay_rate_mbps_actual' "$manifest_path")
                                csv=$(jq -r '.rustiflow_flows_extracted' "$manifest_path")
                                flow_thru=$(jq -r '.throughput_flows_sec' "$manifest_path")
                                preds=$(jq -r '.predictions_total' "$manifest_path")
                                pred_thru=$(jq -r '.throughput_preds_sec' "$manifest_path")
                                atk=$(jq -r '.predictions_attack' "$manifest_path")
                                lat=$(jq -r '.avg_total_latency_ms' "$manifest_path")
                                inf=$(jq -r '.avg_inference_ms_per_row' "$manifest_path")
                                
                                # Parse classification + replication metrics. replication_factor
                                # (= total_preds / extracted_flows) must be ~1.0 under load-balance;
                                # >>1 means fan-out / NSQ-requeue duplication (run is invalid, audit C1/D5).
                                atk_ratio=$(jq -r '.attack_ratio // 0.0' "$manifest_path")
                                if [ "$csv" -gt 0 ] 2>/dev/null; then
                                    repl_factor=$(awk "BEGIN {printf \"%.6f\", $preds / $csv}")
                                else
                                    repl_factor="0.0"
                                fi

                                # Granular 5-stage TTD aggregates (mean + P95 per stage) from manifest.
                                tif_m=$(jq -r '.ttd_ingest_feat_mean // ""' "$manifest_path"); tif_p=$(jq -r '.ttd_ingest_feat_p95 // ""' "$manifest_path")
                                tq_m=$(jq -r '.ttd_queue_mean // ""' "$manifest_path");        tq_p=$(jq -r '.ttd_queue_p95 // ""' "$manifest_path")
                                tp_m=$(jq -r '.ttd_proc_mean // ""' "$manifest_path");         tp_p=$(jq -r '.ttd_proc_p95 // ""' "$manifest_path")
                                ti_m=$(jq -r '.ttd_infer_mean // ""' "$manifest_path");        ti_p=$(jq -r '.ttd_infer_p95 // ""' "$manifest_path")

                                # Resource sampler aggregates (CPU% + RSS) for this cell.
                                if [ -f "$sampler_json" ]; then
                                    ce_m=$(jq -r '.extract.cpu_mean // ""' "$sampler_json"); ce_p=$(jq -r '.extract.cpu_peak // ""' "$sampler_json")
                                    cb_m=$(jq -r '.bridge.cpu_mean // ""' "$sampler_json");  cb_p=$(jq -r '.bridge.cpu_peak // ""' "$sampler_json")
                                    cw_m=$(jq -r '.worker.cpu_mean // ""' "$sampler_json");  cw_p=$(jq -r '.worker.cpu_peak // ""' "$sampler_json")
                                    cu=$(jq -r '.worker.cpu_user_pct // ""' "$sampler_json"); ck=$(jq -r '.worker.cpu_kernel_pct // ""' "$sampler_json")
                                    cs_p=$(jq -r '.system.cpu_peak // ""' "$sampler_json")
                                    re_p=$(jq -r '.extract.rss_mb_peak // ""' "$sampler_json"); rb_p=$(jq -r '.bridge.rss_mb_peak // ""' "$sampler_json")
                                    rw_p=$(jq -r '.worker.rss_mb_peak // ""' "$sampler_json");  rtot_p=$(jq -r '.system.rss_mb_peak // ""' "$sampler_json")
                                else
                                    ce_m=""; ce_p=""; cb_m=""; cb_p=""; cw_m=""; cw_p=""; cu=""; ck=""; cs_p=""; re_p=""; rb_p=""; rw_p=""; rtot_p=""
                                fi

                                # 7. Save to CSV (39 columns — see header)
                                echo "$pcap,$mbps,$w,$rt,$xt,$bs,$fi,$tx,$tx_mbps,$csv,$flow_thru,$lat,$inf,$atk,$preds,$pred_thru,$atk_ratio,$repl_factor,$tif_m,$tif_p,$tq_m,$tq_p,$tp_m,$tp_p,$ti_m,$ti_p,$ce_m,$ce_p,$cb_m,$cb_p,$cw_m,$cw_p,$cu,$ck,$cs_p,$re_p,$rb_p,$rw_p,$rtot_p" >> "$OUT_CSV"
                                
                                # Neat Live Output
                                printf "%-18s | %-5s | %-4s | %-6s | %-6s | %-8s | %-8s | %-8s | %-10s | %-10s\n" "$pcap" "$current_run/$total_runs" "$mbps" "$w" "$rt" "$xt" "$bs" "${fi}ms" "${lat}ms" "$pred_thru"
                                
                                # 5. Archive raw artifacts using a deterministic directory name
                                run_archive_dir="$ABLATION_DIR/run_${pcap}_mbps${mbps}_w${w}_rt${rt}_xt${xt}_bs${bs}_flush${fi}"
                                mkdir -p "$run_archive_dir"
                                cp -r "output/results/mqtt-iot/$pcap/"* "$run_archive_dir/" 2>/dev/null || true
                            else
                                echo "⚠️  Failed to generate manifest for pcap=$pcap w=$w xt=$xt rt=$rt bs=$bs"
                                # 39-column header → 7 key fields + 32 ERROR placeholders.
                                err_tail=$(printf ',ERROR%.0s' $(seq 1 32))
                                echo "$pcap,$mbps,$w,$rt,$xt,$bs,$fi$err_tail" >> "$OUT_CSV"
                            fi
                            
                            current_run=$((current_run + 1))
                        done
                    done
                done
            done
        done
    done
done

echo ""
echo "=========================================================="
echo "🎉 Thesis custom ablation sweeps complete!"
echo "=========================================================="
echo "📊 Final Summary Table:"
column -t -s, "$OUT_CSV"
echo "=========================================================="
echo "📁 All raw files isolated in: $ABLATION_DIR/"
