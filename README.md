# tesis-distributed-inference

Reproducible distributed network-flow intrusion detection. Live packets →
[RustiFlow](RustiFlow/) (eBPF flow features) → IPC transport (ZMQ / NSQ) →
[modular_inference](modular_inference/) (6-phase ML pipeline) → predictions + thesis metrics.

Built and evaluated on the public **MQTT-IoT-IDS2020** dataset.

## Layout

```
RustiFlow/          # submodule (fork) — Rust/eBPF flow feature extraction
sec-testbed/        # submodule (fork) — Docker attack/traffic testbed
CBR_Research/       # submodule (fork) — distributed NSQ inference workers + training
modular_inference/  # the ML inference pipeline (this repo)
scripts/            # ablation sweeps, metric aggregation, model training
examples/           # YAML pipeline configs
models/             # baseline trained model (xgboost_cic) + feature schema
docs/               # operational guides
datasets/           # NOT tracked — fetch per datasets/README.md
```

## Quick start

```bash
# 1. clone WITH submodules
git clone --recurse-submodules <repo-url> && cd tesis-distributed-inference
#    (already cloned? → git submodule update --init --recursive)

# 2. python env
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# 3. datasets (multi-GB, not in git) — see datasets/README.md
cd datasets/MQTT-IoT/pcap_files && sha256sum -c SHA256SUMS && cd -

# 4. build + test
make build          # RustiFlow release binary
make test           # all component tests

# 5. run offline end-to-end
cd RustiFlow
cargo run --release -- pcap ../datasets/MQTT-IoT/pcap_files/scan_A.pcap cic \
  -o json --export-path ../flows.jsonl
cd ..
python3 -m modular_inference examples/config_xgboost_only.yaml
sqlite3 output/results.db "SELECT COUNT(*), ROUND(AVG(total_latency_ms),2) FROM predictions;"
```

## Distributed path (Docker + NSQ)

```bash
docker compose up -d
docker logs -f sec_inference --tail=100
tail -20 output/predictions.jsonl
```

## Reproducing the ablation study

```bash
bash scripts/run_custom_ablation.sh                       # load-balance sweep
python3 scripts/aggregate_metrics.py ...                  # roll up results
python3 -m modular_inference.metrics.analyzer output/results.db output/metrics_export
```

See [`CLAUDE.md`](CLAUDE.md) for the full architecture and [`docs/`](docs/) for operational
guides (experiment framework, result tracking, troubleshooting).

## Submodules

The submodules live under `rafifmalikdzaki` (all public, HTTPS — clone needs no auth):

| Submodule | Repo | Origin |
|---|---|---|
| RustiFlow | rafifmalikdzaki/RustiFlow | fork of idlab-discover/RustiFlow |
| sec-testbed | rafifmalikdzaki/sec-testbed-tesis | fork of abazh/sec-testbed |
| CBR_Research | rafifmalikdzaki/cbr2-distributed-inference | standalone (was Lab-ICN/cbr2-project) |
