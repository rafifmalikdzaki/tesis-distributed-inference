# Modular Inference Walkthrough

This is the canonical operational walkthrough for running, inspecting, and extending the modular inference pipeline.

For architecture theory, read [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md).  
For thesis metrics and SQL interpretation, read [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md).

## 1) Pre-flight

```bash
# from repository root
pytest modular_inference/tests/ -q
```

If setup/build dependencies are missing, use [BUILD.md](BUILD.md).

## 2) Pick an execution mode

### Realtime (RustiFlow -> ZMQ)
```bash
# Terminal 1
cd RustiFlow
sudo cargo xtask run -- realtime eth0 cic --output zmq

# Terminal 2
python3 -m modular_inference examples/config_xgboost_only.yaml
```

### Offline (PCAP -> JSONL -> file ingester)
```bash
cd RustiFlow
cargo run --release -- pcap /path/to/traffic.pcap cic -o json --export-path flows.jsonl

cd ..
python3 -m modular_inference examples/config_xgboost_only.yaml
```

## 3) Understand outputs

```bash
# JSON stream output
head -n 5 output/predictions.jsonl

# DB schema + count
sqlite3 output/results.db ".schema predictions"
sqlite3 output/results.db "SELECT COUNT(*) FROM predictions;"
```

## 4) Change behavior without code edits

Edit any example config in `examples/`:
- `config_xgboost_only.yaml`
- `config_random_forest.yaml`
- `config_cbr_xgboost_hybrid.yaml`
- `config_rules_based.yaml`

Most common changes:
- model type (`xgboost` / `random_forest`)
- reasoning module (`noop` / `cbr` / `rules`)
- ingester (`zmq` / `file`)
- feature set (`cic`, etc.)

Reference syntax lives in [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md).

## 5) Pipeline execution model

Per flow/batch, pipeline stages are:
1. ingestion
2. preprocessing
3. reasoning (optional decision gate)
4. inference
5. postprocessing
6. logging

Timing per stage is persisted to `predictions` records in SQLite.

## 6) Code map for contributors

### Core
- `modular_inference/core/interfaces.py` — abstract contracts
- `modular_inference/core/pipeline.py` — orchestrator
- `modular_inference/config/loader.py` — YAML loading/validation

### Implementations
- `modular_inference/components/` — pluggable ingesters/preprocessors/reasoning/models/postprocessors/loggers

### Metrics
- `modular_inference/metrics/schema.py`
- `modular_inference/metrics/queries.py`
- `modular_inference/metrics/analyzer.py`

### Tests
- `modular_inference/tests/`

## 7) Minimal extension path (new component)

1. Implement target interface in `modular_inference/components/...`.
2. Register/resolve it through existing pipeline/config selection paths.
3. Add tests under `modular_inference/tests/`.
4. Add config example if needed.
5. Validate with full relevant tests.

For full API contracts, use [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md).

## 8) Debugging pointers

- Environment/runtime issues: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- Error-handling conventions: [docs/ERROR_HANDLING.md](docs/ERROR_HANDLING.md)
- Research metrics interpretation: [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md)
