# Quick Reference Card

## Purpose

Short command/query sheet for running pipelines and validating thesis metrics quickly.

## When to Read

Read when you already know the architecture and need fast commands, SQL, or feature set toggles.

## Related Docs

- Architecture context: [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md)
- Code/process walkthrough: [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md)
- Metrics theory + advanced SQL: [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md)

## Run Inference

### Real-time
```bash
# Terminal 1
cd RustiFlow && sudo cargo xtask run -- realtime eth0 cic --output zmq

# Terminal 2
python3 -m modular_inference examples/config_xgboost_only.yaml
```

### Offline
```bash
cd RustiFlow && cargo run --release -- pcap data.pcap cic -o json --export-path flows.jsonl
python3 -m modular_inference examples/config_xgboost_only.yaml
```

## Common YAML Tweaks

```yaml
# examples/config_xgboost_only.yaml
model:
  type: random_forest   # or xgboost

reasoning_module:
  type: cbr             # or rules / noop

ingester:
  type: file            # or zmq
  config:
    file_path: /path/to/flows.jsonl

features:
  set_type: cic         # or basic/cidds/nfstream/rustiflow
```

## SQL Essentials (`output/results.db`)

```sql
-- volume
SELECT COUNT(*) AS flows FROM predictions;

-- average end-to-end latency
SELECT ROUND(AVG(total_latency_ms), 2) AS avg_ttd_ms FROM predictions;

-- model comparison
SELECT model_used, COUNT(*) AS flows, ROUND(AVG(total_latency_ms),2) AS avg_ttd_ms,
       ROUND(AVG(confidence_score),3) AS avg_conf
FROM predictions
GROUP BY model_used
ORDER BY avg_ttd_ms;

-- phase breakdown
SELECT ROUND(AVG(ingestion_ms),2) AS ingestion,
       ROUND(AVG(preprocessing_ms),2) AS preprocessing,
       ROUND(AVG(reasoning_ms),2) AS reasoning,
       ROUND(AVG(inference_ms),2) AS inference,
       ROUND(AVG(postprocessing_ms),2) AS postprocessing,
       ROUND(AVG(total_latency_ms),2) AS total
FROM predictions;
```

## Metrics CLI

```bash
python3 modular_inference/metrics/analyzer.py output/results.db precision_recall_f1
python3 modular_inference/metrics/analyzer.py output/results.db total_time_detection
python3 modular_inference/metrics/analyzer.py output/results.db latency_breakdown
python3 modular_inference/metrics/analyzer.py output/results.db model_comparison
python3 modular_inference/metrics/analyzer.py output/results.db export_to_csv results.csv
```

## Tests

```bash
pytest modular_inference/tests/ -v
pytest modular_inference/tests/test_pipeline.py -v
```

## Fast Troubleshooting Pointers

- Setup/build/env: [BUILD.md](BUILD.md)
- System-level troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- Pipeline behavior and debugging flow: [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md)
