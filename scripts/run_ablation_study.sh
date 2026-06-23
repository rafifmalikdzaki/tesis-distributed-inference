#!/bin/bash
# Ablation Study Automation Script for Distributed Inference Pipeline
# Usage: ./run_ablation_study.sh [CONFIG_FILE] [TARGET_PCAP] [DATASET]
# Example: ./run_ablation_study.sh ablation_configs/zlt.env scan_aggressive mqtt-iot

set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

CONFIG_FILE="${1:-ablation_configs/zlt.env}"
TARGET_PCAP="${2:-scan_aggressive}"
DATASET="${3:-mqtt-iot}"

# Derive a clean name from the config file (e.g., "zlt" from "ablation_configs/zlt.env")
CONFIG_NAME=$(basename "$CONFIG_FILE" .env)
ABLATION_DIR="$REPO_ROOT/output/results_ablation/$CONFIG_NAME"
OUT_CSV="$ABLATION_DIR/summary_results.csv"

mkdir -p "$ABLATION_DIR"

if [ ! -f "$CONFIG_FILE" ]; then
    echo "❌ Config file not found: $CONFIG_FILE"
    exit 1
fi

echo "=========================================================="
echo "🚀 Starting Ablation Study using $CONFIG_FILE"
echo "Dataset: $DATASET | PCAP: $TARGET_PCAP"
echo "Results will be saved to: $OUT_CSV"
echo "=========================================================="

# Load the config file parameters
source "$CONFIG_FILE"

# Convert space-separated strings to arrays
read -r -a MBPS_RATES <<< "$MBPS_RATES"
read -r -a WORKERS_COUNTS <<< "$WORKERS_COUNTS"
read -r -a RUSTIFLOW_THREADS_COUNTS <<< "$RUSTIFLOW_THREADS_COUNTS"
read -r -a XGB_THREADS_COUNTS <<< "$XGB_THREADS_COUNTS"
read -r -a BATCH_SIZES <<< "$BATCH_SIZES"

# Initialize CSV header if it doesn't exist
if [ ! -f "$OUT_CSV" ]; then
    echo "mbps_rate,workers,rustiflow_threads,xgb_threads,batch_size,tx_packets,tx_mbps_actual,extracted_flows,flow_thru_fps,avg_latency_ms,inference_ms_per_row,attack_preds,total_preds,pred_thru_pps" > "$OUT_CSV"
fi

# ==========================================================
# 🎛️ ABLATION PARAMETER GRIDS are loaded from the CONFIG_FILE
# ==========================================================

total_runs=$(( ${#MBPS_RATES[@]} * ${#WORKERS_COUNTS[@]} * ${#RUSTIFLOW_THREADS_COUNTS[@]} * ${#XGB_THREADS_COUNTS[@]} * ${#BATCH_SIZES[@]} ))
current_run=1

echo ""
printf "%-7s | %-6s | %-7s | %-7s | %-8s | %-8s | %-12s | %-10s | %-10s | %-10s\n" "RUN" "MBPS" "WORKERS" "RUST_TH" "XGB_TH" "BATCH_SZ" "FLOWS" "FLOW_F/S" "LATENCY" "PRED_P/S"
echo "------------------------------------------------------------------------------------------------------------------------"

for mbps in "${MBPS_RATES[@]}"; do
    for w in "${WORKERS_COUNTS[@]}"; do
        for rt in "${RUSTIFLOW_THREADS_COUNTS[@]}"; do
            for xt in "${XGB_THREADS_COUNTS[@]}"; do
                for bs in "${BATCH_SIZES[@]}"; do
                    # 1. Update the attack_suite.env file dynamically
                    cat <<EOF > "$REPO_ROOT/attack_suite.env"
WORKERS=$w
RUSTIFLOW_THREADS=$rt
MB_XGB_THREADS=$xt
BATCH_SIZE=$bs
FLUSH_INTERVAL_MS=100
MBPS=$mbps
INFER_DURATION=300
SETTLE_SECS=15
EOF
                    
                    # 2. Run the testbed for the specific PCAP
                    # Suppressing standard output to keep the console clean, but showing errors
                    sudo -E make attack-suite-pathc-realtime-mb DATASET="$DATASET" ONLY="$TARGET_PCAP" > /dev/null 2>&1 || true
                    
                    # 3. Parse results from the JSON manifest
                    manifest_path="output/results/$DATASET/$TARGET_PCAP/manifest.json"
                    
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
                        
                        # 4. Save to CSV
                        echo "$mbps,$w,$rt,$xt,$bs,$tx,$tx_mbps,$csv,$flow_thru,$lat,$inf,$atk,$preds,$pred_thru" >> "$OUT_CSV"
                        
                        # Neat Live Output
                        printf "%-7s | %-6s | %-7s | %-7s | %-8s | %-8s | %-12s | %-10s | %-10s | %-10s\n" "$current_run/$total_runs" "$mbps" "$w" "$rt" "$xt" "$bs" "$csv" "$flow_thru" "${lat}ms" "$pred_thru"
                        
                        # 5. Archive raw artifacts for easy analysis (so they aren't overwritten by the next loop)
                        run_archive_dir="$ABLATION_DIR/run_${current_run}_mbps${mbps}_w${w}_rt${rt}_xt${xt}_bs${bs}"
                        mkdir -p "$run_archive_dir"
                        cp -r "output/results/$DATASET/$TARGET_PCAP/"* "$run_archive_dir/" 2>/dev/null || true
                    else
                        echo "⚠️  Failed to generate manifest. Did it crash?"
                        echo "$mbps,$w,$rt,$xt,$bs,ERROR,ERROR,ERROR,ERROR,ERROR,ERROR,ERROR,ERROR,ERROR" >> "$OUT_CSV"
                    fi
                    
                    current_run=$((current_run + 1))
                done
            done
        done
    done
done

echo ""
echo "=========================================================="
echo "🎉 Ablation study complete!"
echo "=========================================================="
echo "📊 Final Summary Table:"
column -t -s, "$OUT_CSV"
echo "=========================================================="
echo "📁 All raw files isolated in: $ABLATION_DIR/"
