# Thesis Metrics and Analysis Guide

This is the canonical metrics document for thesis reporting on the RustiFlow + modular_inference IDS pipeline.
For pipeline execution steps, see [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md) and [QUICK_REFERENCE.md](QUICK_REFERENCE.md).

---

## Overview

This guide covers every metric needed to evaluate the end-to-end intrusion detection pipeline:

- **Classification Metrics** — how accurately the ML model distinguishes attack from benign traffic
- **Latency / TTD (Time to Detection)** — per-flow pipeline latency from ingestion to prediction
- **Throughput** — flows classified per second under load
- **Confidence** — model certainty per prediction and sensitivity to threshold choices

Results are persisted in `output/results.db` (SQLite) and `output/predictions.jsonl` (JSONL stream).
All SQL in this guide runs against `output/results.db` unless otherwise stated.

The pipeline under evaluation is: **RustiFlow** (eBPF packet capture → bidirectional flow feature extraction) feeding into **modular_inference** (6-phase ML classification pipeline). Evaluation is done in two modes: offline (PCAP replay for reproducibility) and realtime (live capture via ZMQ). For thesis experiments, the CIC feature set (83 features) is the standard, and XGBoost is the primary model. Random Forest and other models serve as comparison baselines.

A complete thesis evaluation requires results from at least one labeled dataset so that ground-truth labels can be joined against predictions. The recommended dataset source is the sec-testbed, which generates labeled attack traffic (SYN flood, port scan, Slowloris) alongside benign background traffic in an isolated Docker network. See [sec-testbed/docs/ARCHITECTURE.md](sec-testbed/docs/ARCHITECTURE.md) for dataset generation details.

---

## Thesis Equation Map (Bab 3.6)

Each metric in §3.6 of the thesis is computed by a specific module here:

| Eq. | Metric | Formula | Module · function | DB / artefact source |
|---|---|---|---|---|
| 3.1 | **ZLT** | max{R \| Loss(R) = 0} | `metrics/system_metrics.py::zero_loss_throughput` | JSON list of `{rate_mbps, pdr_pct}` samples from a rate-sweep harness |
| 3.2 | **PDR(%)** | ((Tx_Gen − Rx_App) / Tx_Gen) × 100 | `metrics/system_metrics.py::packet_drop_rate` | `Tx_Gen` parsed from tcpreplay log; `Rx_App` = `SELECT COUNT(*) FROM predictions` |
| 3.3 | **TTD** | T_ingest + T_feat + T_batch + T_infer | `metrics/queries.py::total_time_detection` + `latency_breakdown` | `total_latency_ms`, phase cols |
| 3.4 | **CPU_Util** | (1/N) Σ (U_user + U_kernel) | `metrics/system_metrics.py::sample_cpu_util` / `summarize_cpu_log` | `/proc/stat` per-core deltas → JSONL log |
| 3.5 | **Precision** | TP / (TP + FP) | `metrics/queries.py::precision_recall_f1` | `predictions.predicted_label` ∧ `predictions.true_label` |
| 3.6 | **Recall** | TP / (TP + FN) | same | same |
| 3.7 | **F1-Score** | 2 · P·R / (P+R) | same | same |

### TTD decomposition — column mapping

| Thesis term | What it captures | Where it lives now |
|---|---|---|
| `T_ingest` | Kernel XDP packet capture | RustiFlow internal — **not** exposed per flow yet (instrumentation TODO) |
| `T_feat`   | RustiFlow userspace feature extraction | RustiFlow internal — same caveat |
| `T_batch`  | Micro-batch wait + Python ingest + preprocess + reasoning | `ingestion_ms + preprocessing_ms + reasoning_ms` |
| `T_infer`  | ML model forward pass | `inference_ms` |

Until RustiFlow exports per-flow timing, the analyzer prints `T_ingest`
and `T_feat` as *not measured in Python pipeline* and reports the
observable sum (`T_batch + T_infer + postprocessing_ms`) as `total_ms`.
For thesis tables that need the full equation, supplement with an
aggregate RustiFlow throughput benchmark (median capture-to-CSV
latency × packet count) and document the measurement method in the
results chapter.

### One-shot CLI

```bash
# Run everything the DB + supplementary logs can yield in one command.
make metrics DB=sec-testbed/data/inference_results/results.db \
    BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv \
    TCPREPLAY_LOG=sec-testbed/data/attacker_logs/pcap_replay.log \
    CPU_LOG=output/cpu.jsonl \
    ZLT_SAMPLES=output/zlt_samples.json
```

Sample CPU during a run:

```bash
make metrics-cpu-sample CPU_LOG=output/cpu.jsonl DURATION=120 INTERVAL=1
```

---

## Key Research Metrics

### Classification Metrics

Classification quality is measured using the standard four-metric set. All are derivable from the confusion matrix computed over ground-truth labels vs. predicted labels.

| Metric | Formula | Notes |
|---|---|---|
| Precision | TP / (TP + FP) | Fraction of attack predictions that are correct |
| Recall | TP / (TP + FN) | Fraction of actual attacks that were detected |
| F1-Score | 2 × P × R / (P + R) | Harmonic mean; primary thesis metric |
| Accuracy | (TP + TN) / total | Secondary if class-imbalanced |

Where:
- TP = True Positive (attack correctly flagged)
- TN = True Negative (benign correctly passed)
- FP = False Positive (benign wrongly flagged)
- FN = False Negative (attack missed)

**Interpreting the tradeoff:**
- High Precision + Low Recall → conservative detector; misses attacks but few false alarms
- Low Precision + High Recall → aggressive detector; catches attacks but creates alert fatigue
- High F1-Score → balanced operating point; recommended default for thesis evaluation

### Latency Metrics

Latency is measured end-to-end per flow, from receipt of the flow record to emission of a prediction.
The pipeline decomposes total latency into per-stage contributions.

**TTD (Time to Detection)** = total wall-clock time from flow ingestion to classification output.
Reported as: min, average, p50, p95, p99, max (all in milliseconds).

| Stage | Column | Description |
|---|---|---|
| Ingestion | `ingestion_ms` | Reading + deserializing the flow record |
| Preprocessing | `preprocessing_ms` | Feature validation and normalization |
| Reasoning | `reasoning_ms` | Optional CBR/rule pre-filter (0 if disabled) |
| Inference | `inference_ms` | ML model forward pass |
| Postprocessing | `postprocessing_ms` | Confidence threshold + output formatting |
| **Total** | `total_latency_ms` | Sum of all stages (TTD) |

Typical thesis target: average TTD < 5 ms per flow for XGBoost on the CIC (83-feature) set.

### Throughput

Throughput measures the pipeline's sustained classification rate under realistic traffic loads.
Reported as: flows per second (fps) per model configuration.

Since individual flow latencies are stored, an approximate throughput can be derived as:
```
approx_fps = 1000.0 / avg_total_latency_ms
```

For accurate throughput, use a dedicated benchmark run that counts predictions over a fixed time window (e.g., 60 seconds of traffic replay). The latency-derived approximation assumes sequential processing, which underestimates throughput when the pipeline uses batch inference. Always note the batch size and concurrency settings alongside throughput numbers in the thesis, as these significantly affect comparability across experiments.

### Confidence

Each prediction includes a `confidence_score` (0.0–1.0) from the model's probability output.
Report:
- Mean confidence across all predictions
- Standard deviation (spread)
- Threshold sensitivity: how F1-Score, Precision, and Recall change as the threshold varies from 0.3 to 0.9

A well-calibrated model produces confidence scores that reflect the actual probability of correctness — a score of 0.9 should be correct roughly 90% of the time. Calibration can be checked with a reliability diagram (predicted probability vs. actual accuracy in bucketed intervals). Poorly calibrated models may still achieve high F1-Score but should be noted in the thesis discussion, as they behave unpredictably when the operating threshold is adjusted in deployment.

---

## Extracting Metrics

The `ThesisMetricsExtractor` class in `modular_inference/metrics/analyzer.py` provides a programmatic interface for pulling metrics directly from `results.db`.

```python
from modular_inference.metrics.analyzer import ThesisMetricsExtractor

extractor = ThesisMetricsExtractor("output/results.db")

# Classification metrics (requires ground-truth labels in DB)
metrics = extractor.compute_classification_metrics()
print(metrics)  # {"precision": 0.97, "recall": 0.94, "f1_score": 0.955, "accuracy": 0.96}

# Latency summary
latency = extractor.get_latency_summary()
print(latency)  # {"min_ms": 0.4, "avg_ms": 1.8, "p95_ms": 4.2, "max_ms": 22.1}

# Stage breakdown
stages = extractor.get_stage_breakdown()

# Model comparison table
comparison = extractor.compare_models()
```

**CLI shortcuts** — same extractor, invoked from the command line:

```bash
python3 modular_inference/metrics/analyzer.py output/results.db precision_recall_f1
python3 modular_inference/metrics/analyzer.py output/results.db total_time_detection
python3 modular_inference/metrics/analyzer.py output/results.db latency_breakdown
python3 modular_inference/metrics/analyzer.py output/results.db model_comparison
python3 modular_inference/metrics/analyzer.py output/results.db export_to_csv results.csv
```

---

## Analysis Workflows

### Standard thesis evaluation workflow

1. **Run pipeline** on a labeled dataset (offline PCAP or sec-testbed capture):
   ```bash
   cd RustiFlow
   cargo run --release -- pcap /path/to/traffic.pcap cic -o json --export-path flows.jsonl
   cd ..
   python3 -m modular_inference examples/config_xgboost_only.yaml
   ```

2. **Check record counts** to confirm the pipeline processed all flows:
   ```bash
   sqlite3 output/results.db "SELECT COUNT(*) FROM predictions;"
   ```

3. **Extract classification metrics** using the analyzer:
   ```bash
   python3 modular_inference/metrics/analyzer.py output/results.db precision_recall_f1
   ```

4. **Extract latency and throughput** numbers:
   ```bash
   python3 modular_inference/metrics/analyzer.py output/results.db latency_breakdown
   python3 modular_inference/metrics/analyzer.py output/results.db model_comparison
   ```

5. **Threshold sweep** — vary confidence threshold, record precision/recall/F1 at each:
   ```bash
   for t in 0.3 0.4 0.5 0.6 0.7 0.8 0.9; do
     python3 modular_inference/metrics/analyzer.py output/results.db threshold_sensitivity $t
   done
   ```

6. **Export to CSV** for plotting in R/Python/Excel:
   ```bash
   python3 modular_inference/metrics/analyzer.py output/results.db export_to_csv thesis_results.csv
   ```

### Multi-model comparison workflow

Run the same traffic through each model configuration, keeping results in separate DB files:

```bash
python3 -m modular_inference examples/config_xgboost_only.yaml   # output/results_xgb.db
python3 -m modular_inference examples/config_random_forest.yaml  # output/results_rf.db
```

Then merge and compare:
```bash
python3 modular_inference/metrics/analyzer.py output/results_xgb.db model_comparison
python3 modular_inference/metrics/analyzer.py output/results_rf.db model_comparison
```

---

## SQL Queries for Advanced Analysis

All queries run against `output/results.db`. Open with: `sqlite3 output/results.db`

### Volume and class distribution

```sql
SELECT COUNT(*) AS total_flows,
       SUM(CASE WHEN predicted_label='attack' THEN 1 ELSE 0 END) AS predicted_attacks,
       SUM(CASE WHEN predicted_label='benign' THEN 1 ELSE 0 END) AS predicted_benign
FROM predictions;
```

### Latency summary (TTD statistics)

```sql
SELECT ROUND(MIN(total_latency_ms),2) AS min_ms,
       ROUND(AVG(total_latency_ms),2) AS avg_ms,
       ROUND(MAX(total_latency_ms),2) AS max_ms
FROM predictions;
```

### Per-stage latency breakdown

```sql
SELECT ROUND(AVG(ingestion_ms),3)      AS ingestion_ms,
       ROUND(AVG(preprocessing_ms),3)  AS preprocessing_ms,
       ROUND(AVG(reasoning_ms),3)      AS reasoning_ms,
       ROUND(AVG(inference_ms),3)      AS inference_ms,
       ROUND(AVG(postprocessing_ms),3) AS postprocessing_ms,
       ROUND(AVG(total_latency_ms),3)  AS total_ms
FROM predictions;
```

### Model comparison (Precision, Recall, Throughput)

```sql
SELECT model_used,
       COUNT(*) AS flows,
       ROUND(AVG(total_latency_ms),2) AS avg_ttd_ms,
       ROUND(AVG(confidence_score),3) AS avg_confidence
FROM predictions
GROUP BY model_used
ORDER BY avg_ttd_ms;
```

### Confidence distribution by class

```sql
SELECT predicted_label,
       COUNT(*) AS count,
       ROUND(AVG(confidence_score),3) AS avg_confidence,
       ROUND(MIN(confidence_score),3) AS min_confidence
FROM predictions
GROUP BY predicted_label;
```

### Slow-flow outliers (potential bottleneck candidates)

```sql
SELECT run_id, flow_id, model_used, total_latency_ms
FROM predictions
WHERE total_latency_ms > (SELECT AVG(total_latency_ms) * 2 FROM predictions)
ORDER BY total_latency_ms DESC
LIMIT 20;
```

### Approximate throughput per run (derived from latency)

```sql
SELECT run_id,
       COUNT(*) AS total_flows,
       ROUND(AVG(total_latency_ms),2) AS avg_latency_ms,
       ROUND(1000.0 / AVG(total_latency_ms),1) AS approx_flows_per_sec
FROM predictions
GROUP BY run_id
ORDER BY approx_flows_per_sec DESC;
```

### Threshold sensitivity analysis

```sql
SELECT ROUND(confidence_score, 1) AS threshold_bucket,
       COUNT(*) AS count,
       SUM(CASE WHEN predicted_label='attack' THEN 1 ELSE 0 END) AS attacks
FROM predictions
GROUP BY threshold_bucket
ORDER BY threshold_bucket;
```

---

## Interpreting Results

### Reading the numbers

| Pattern | Interpretation | Action |
|---|---|---|
| High Precision + Low Recall | Conservative; missing attacks | Lower threshold or retrain |
| Low Precision + High Recall | Noisy; too many false alarms | Raise threshold or add post-filter |
| High F1-Score + High Latency | Accurate but too slow for realtime | Profile inference stage; try simpler model |
| Low Latency + Low F1-Score | Fast but weak detection quality | Retrain with more features |
| Confidence spread is narrow | Model is certain (good) or poorly calibrated | Check calibration curve |

### Latency interpretation

- Inference stage typically dominates (>60% of TTD) for tree-based models
- Preprocessing spikes often indicate excessive feature normalization or validation overhead
- p95 >> average suggests occasional large flows or GC pauses — check outlier analysis
- Ingestion latency should be near-zero in offline (JSONL file) mode; non-trivial ingestion latency in realtime mode usually reflects ZMQ socket backpressure, meaning the inference pipeline is too slow to keep up with RustiFlow's output rate

### Throughput interpretation

- Single-threaded modular_inference: expect 2000–10000 fps depending on model
- ZMQ IPC overhead adds 0.1–0.5 ms per flow vs. JSONL file mode
- Throughput below 500 fps usually indicates a data pipeline bottleneck, not model bottleneck
- To determine which stage is the bottleneck, compare the stage latency breakdown: if preprocessing_ms is large relative to inference_ms, the normalizer is doing unnecessary work; if reasoning_ms is large, the CBR module may be querying a large case base without an index

### Dataset and label quality

Before trusting any classification metric, verify label quality in the test dataset. Even small labeling errors (misclassified background traffic, off-by-one flow windows) can produce misleadingly high or low F1-Score values. Cross-check predictions against known attack time windows from the sec-testbed experiment logs, and confirm that the ground-truth label join is using the correct flow identifiers (`flow_id` is a hash of the 5-tuple and timestamp bucket).

### MQTT-IoT dataset notes & generalization caveat

The MQTT-IoT XGBoost model (`xgboost_cic`, 95 CIC features) is trained on five
labeled PCAP/biflow pairs. Class balance is heavily attack-skewed:

| PCAP | Attack | Benign | Note |
|---|---|---|---|
| normal | 0 | 88,462 | Pure benign baseline |
| mqtt_bruteforce | 1,000,432 | 2,873 | Heavily skewed |
| scan_A | 20,261 | 5,977 | Good mix |
| scan_sU | 22,434 | 17,704 | Best balanced |
| sparta | 1,043,714 | 79,320 | Largest (3.4 GB) |
| **Total** | **2,086,841 (91.5%)** | **194,336 (8.5%)** | 2,281,177 flows; 80/20 stratified split |

**Caveat — near-perfect test metrics are suspicious.** This model scores
≈1.000 precision/recall/F1/AUC on its own held-out split. Treat that as a
red flag, not a result. Likely causes, in order of probability:

1. **Controlled-lab cleanliness** — MQTT-IoT 2020 is a synthetic capture; attack
   flows have very distinctive signatures (e.g. bruteforce = thousands of near-identical short flows).
2. **Split leakage** — the stratified split is row-level, not 5-tuple-level, so
   flows from the same attack session can appear in both train and test.
3. **Feature leakage** — features like `total_fwd_packet` / `fin_flag_count`
   trivially separate attack patterns without requiring generalization.

**Before citing IDS results in the thesis, run this generalization check:**

- Replay the unseen `datasets/MQTT-IoT/pcap_files/poc_combined.pcap` (no biflow
  labels) through the live pipeline and inspect predictions qualitatively.
- Quantify train/test 5-tuple overlap; if non-trivial, the headline metrics are inflated.
- Inspect `model.feature_importances_` — if `dst_port=1883` (MQTT) alone
  dominates, the model memorized the protocol rather than learned attack behavior.

Report the held-out (cross-dataset) numbers, not just the in-distribution split,
as the primary IDS evidence.

---

## Writing Your Thesis

### Recommended figures

1. **Confusion matrix heatmap** — visualizes TP/FP/TN/FN counts per model
2. **Latency CDF** — shows p50/p95/p99 TTD across all flows
3. **Precision–Recall curve** — plots the tradeoff at varying confidence thresholds
4. **Stage latency bar chart** — stacked bars per stage, one column per model
5. **Model comparison table** — side-by-side Precision, Recall, F1-Score, avg TTD, throughput

### Export data for figures

```python
import sqlite3
import pandas as pd

conn = sqlite3.connect("output/results.db")
df = pd.read_sql("SELECT * FROM predictions", conn)

# Confusion matrix inputs
from sklearn.metrics import confusion_matrix, classification_report
cm = confusion_matrix(df["true_label"], df["predicted_label"])
print(classification_report(df["true_label"], df["predicted_label"]))

# Latency CDF
import matplotlib.pyplot as plt
df["total_latency_ms"].sort_values().reset_index(drop=True).plot()
plt.xlabel("Flow index")
plt.ylabel("Latency (ms)")
plt.title("Latency CDF")
plt.savefig("figures/latency_cdf.png")
```

### Table template for thesis chapter

| Model | Precision | Recall | F1-Score | Avg TTD (ms) | Throughput (fps) |
|---|---|---|---|---|---|
| XGBoost (CIC) | — | — | — | — | — |
| Random Forest (CIC) | — | — | — | — | — |
| XGBoost (basic) | — | — | — | — | — |

Fill in from `model_comparison` query output. Report values to 3 decimal places.

---

## Thesis Checklist

Use this checklist before submitting results chapters. Each item maps to a specific deliverable.

- [ ] **Metrics Computed** — precision, recall, F1-Score, and accuracy calculated and verified against ground truth labels
- [ ] **Comparative Analysis** — at least two models compared side-by-side on the same dataset
- [ ] **Latency Breakdown** — per-stage latency reported (ingestion, preprocessing, reasoning, inference, postprocessing)
- [ ] **Throughput Reported** — flows-per-second figure included for each model configuration
- [ ] **Confidence Analysis** — average confidence and threshold sensitivity documented
- [ ] **Outlier Analysis** — slow-flow outliers identified and explained
- [ ] **Model Comparison Table** — table with Precision, Recall, F1-Score, avg TTD, and Throughput
- [ ] **Latency CDF Figure** — figure showing p50, p95, p99 TTD for primary model
- [ ] **Precision-Recall Curve** — threshold sweep plotted
- [ ] **Writing** — results chapter draft written with all figures and tables referenced inline
- [ ] **Artifacts Exported** — CSV and figures saved to `output/thesis_artifacts/`
- [ ] **DB Backed Up** — `output/results.db` copied to a versioned location before new runs

---

## Related Docs

| Topic | Document |
|---|---|
| End-to-end architecture | [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md) |
| Pipeline execution steps | [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md) |
| Quick command/SQL cheat sheet | [QUICK_REFERENCE.md](QUICK_REFERENCE.md) |
| tcpreplay data-collection runbook | [docs/TCPREPLAY_DATA_COLLECTION.md](docs/TCPREPLAY_DATA_COLLECTION.md) |
