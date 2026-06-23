# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project Overview

**Distributed network-flow intrusion detection** — a reproducible port of the active thesis
stack. Live packets are captured and turned into flow feature vectors, streamed over an IPC
transport, classified by an ML pipeline, and scored against ground-truth metrics.

Three components are **git submodules** (forked under `rafifmalikdzaki`, upstream preserved as
the `upstream`/`origin` remote inside each); the inference pipeline and analysis code live
directly in this repo.

| Component | Location | Language | Role | In repo as |
|---|---|---|---|---|
| **RustiFlow** | `RustiFlow/` | Rust/eBPF | Packet capture → bidirectional flow features | submodule (fork) |
| **modular_inference** | `modular_inference/` | Python | 6-phase ML classification pipeline | tracked code |
| **sec-testbed** | `sec-testbed/` | Python/Docker | Attack simulation + traffic generation testbed | submodule (fork) |
| **CBR_Research** | `CBR_Research/` | Python/ML | Distributed NSQ inference workers + model training | submodule (fork) |
| analysis scripts | `scripts/` | Python/Bash | Ablation sweeps, metric aggregation, training | tracked code |

## First-time setup

```bash
# clone WITH submodules (required — the three components above are submodules)
git clone --recurse-submodules <repo-url>
# or, if already cloned:
git submodule update --init --recursive

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# fetch datasets (NOT in git) — see datasets/README.md, then:
cd datasets/MQTT-IoT/pcap_files && sha256sum -c SHA256SUMS && cd -
```

## Build & Test

```bash
make build                         # build RustiFlow release binary (submodule)
make test                          # RustiFlow + modular_inference + submodule Python tests
pytest modular_inference/tests/ -q # the inference pipeline tests directly
make lint                          # clippy + python lint
make check                         # lint + build + test (CI equivalent)
```

`make help` lists every target grouped by category.

## Running the pipeline

### Offline (reproducible)
```bash
cd RustiFlow
cargo run --release -- pcap /path/to/traffic.pcap cic -o json --export-path flows.jsonl
cd ..
python3 -m modular_inference examples/config_xgboost_only.yaml
```

### Realtime (root, eBPF)
```bash
cd RustiFlow && sudo cargo xtask run -- realtime eth0 cic --output zmq   # terminal 1
python3 -m modular_inference examples/config_xgboost_only.yaml           # terminal 2
```

### Distributed (Docker testbed + NSQ load-balanced workers)
```bash
docker compose up -d
docker logs -f sec_inference --tail=100
tail -20 output/predictions.jsonl
```

IPC transport selected via `INFERENCE_IPC_MODE`: `zmq` (TCP pub/sub, default), `socket`
(Unix domain), `csv` (file-poll, debug/offline).

## modular_inference internals

Six plug-in phases selected per-experiment in YAML (`examples/`). Contracts in
`modular_inference/core/interfaces.py`; orchestrator `modular_inference/core/pipeline.py`;
config loader `modular_inference/config/loader.py`.

| Phase | Interface | Dir |
|---|---|---|
| Ingestion | `Ingester` | `modular_inference/ingesters/` |
| Preprocessing | `Preprocessor` | `modular_inference/preprocessors/` |
| Reasoning (optional) | `ReasoningModule` | `modular_inference/reasoning/` |
| Inference | `InferenceModel` | `modular_inference/inference_models/` |
| Postprocessing | `Postprocessor` | `modular_inference/postprocessors/` |
| Logging | `Logger` | `modular_inference/loggers/` |

**Add a component:** implement the interface → register in `pipeline.py` factory → add a test
→ optionally add an example YAML.

**Model metadata:** the pipeline auto-loads feature names from `<model_stem>.features.json`
beside the model file (e.g. `models/xgboost_cic.json` → `models/xgboost_cic.features.json`).

## Feature sets (RustiFlow positional arg)

`basic` (5) · **`cic` (83, thesis default)** · `cidds` (10) · `nfstream` (69) · `rustiflow` (120).

## Outputs

- `output/predictions.jsonl` — one JSON object per classified flow.
- `output/results.db` — SQLite (`predictions`, `metrics`, `configurations`).

```sql
SELECT COUNT(*), ROUND(AVG(total_latency_ms),2) FROM predictions;
```

```bash
python3 -m modular_inference.metrics.analyzer output/results.db output/metrics_export
```

## Reproducing the ablation study

```bash
bash scripts/run_custom_ablation.sh            # the load-balance sweep
python3 scripts/compute_pdr.py ...             # packet-delivery / detection metrics
python3 scripts/aggregate_metrics.py ...       # roll up per-cell results
```
See `docs/EXPERIMENT_FRAMEWORK.md` and `docs/RESULT_TRACKING.md`.

## Key constraints

- **Clone with `--recurse-submodules`** or the three components are empty dirs.
- **RustiFlow realtime** needs root + Linux 5.8+ eBPF + nightly Rust; native Docker (not Docker Desktop) for `--network host`.
- **sec-testbed** needs native Docker; eBPF features don't work in Docker Desktop.
- **Datasets are not in git** — fetch per `datasets/README.md` and verify checksums before running.

## Documentation

`docs/` holds the operational guides: `EXPERIMENT_FRAMEWORK.md`, `RESULT_TRACKING.md`,
`TESTING_GUIDE.md`, `TROUBLESHOOTING.md`, `ARCHITECTURE.md`, `VALIDATION.md`,
`ERROR_HANDLING.md`. `BUILD.md` covers per-component build prerequisites.
