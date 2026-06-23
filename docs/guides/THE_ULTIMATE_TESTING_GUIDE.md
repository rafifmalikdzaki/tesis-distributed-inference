# 🧪 The Ultimate Testing Guide

**One stop, zero → live inference → thesis metrics.** Everything you need to
test the thesis stack (RustiFlow + modular_inference + sec-testbed). For metric
*definitions* and raw SQL see `THESIS_METRICS_GUIDE.md`; for deep dives the
linked canonical docs are authoritative — this guide is the map.

All commands run from the repo root `/home/dzakirm/Research/tesis-research`
unless noted.

---

## 0. TL;DR — pick your test by goal

| Your goal | Run this | Time | Section |
|---|---|---|---|
| "Does anything even work?" | `make check` | ~3 min | [Tier 1](#tier-1--fast-sanity) |
| Verify Python inference logic | `pytest modular_inference/tests/ -q` | ~15 s | [Tier 1](#tier-1--fast-sanity) |
| Reproducible, citable result | offline pcap → pipeline | ~2 min | [Tier 2](#tier-2--offline-reproducible-pipeline) |
| Live IDS like production | tcpreplay Path A/B/C | 5–15 min | [Tier 3](#tier-3--live-tcpreplay) |
| Thesis numbers (P/R/F1, TTD) | `make metrics DB=...` | ~10 s | [Metrics](#4-thesis-metrics) |
| Honesty check (generalization) | replay `poc_combined.pcap` | ~5 min | [Metrics](#4-thesis-metrics) |

**Default thesis run:** Tier 2 offline with `scan_A.pcap` → `make metrics`.
Cite Tier 3 only after the generalization check passes.

---

## 1. Prerequisites & one-time setup

```bash
# RustiFlow binary (eBPF realtime needs root + kernel 5.8+)
make build-rustiflow                 # → RustiFlow/target/release/rustiflow

# Python deps
pip install -r requirements-dev.txt

# sec-testbed (only for Tier 3 Path C)
cd sec-testbed && make init && cd ..  # creates .env + data/ dirs
```

Verify state:

```bash
ls RustiFlow/target/release/rustiflow                       # binary exists
ls modular_inference/models/xgboost_cic.features.json       # 95-feature model
ls datasets/MQTT-IoT/pcap_files/                            # scan_A, poc_combined, ...
which tcpreplay
```

pcap inventory (`datasets/MQTT-IoT/pcap_files/`): `scan_A.pcap` (16 MB,
~26K flows, labeled, the standard quick run), `poc_combined.pcap` (219 MB,
**unseen**, no biflow labels — generalization test), plus `normal`,
`scan_sU`, `mqtt_bruteforce`, `sparta` (large).

---

## Tier 1 — fast sanity

```bash
make check                              # lint → build → RustiFlow+CBR tests
pytest modular_inference/tests/ -q      # inference pipeline (NOT in make test)
pytest sec-testbed/training/tests/ -q   # training/labeling pipeline
```

Minimal end-to-end smoke (no capture, uses bundled flows):

```bash
python3 -m modular_inference examples/config_xgboost_only.yaml
sqlite3 output/results.db "SELECT COUNT(*), ROUND(AVG(total_latency_ms),2) FROM predictions;"
```

`config_xgboost_only.yaml` reads `data/flows.jsonl`, model
`models/xgboost_cic.json`, writes `output/predictions.jsonl` +
`output/results.db`. Expect >0 predictions and sub-5 ms avg latency.

---

## Tier 2 — offline reproducible pipeline

The canonical, citable path: pcap → RustiFlow feature extraction →
modular_inference → SQLite. Deterministic, no root, no Docker.

```bash
# 1. Extract CIC (83/95-feature) flows from a pcap
RustiFlow/target/release/rustiflow \
  --features cic --output csv \
  --export-path /tmp/flows.csv --header \
  pcap datasets/MQTT-IoT/pcap_files/scan_A.pcap

# 2. Classify (point an ingester at /tmp/flows.csv — e.g. a csv-ingester
#    config, or convert to data/flows.jsonl for config_xgboost_only.yaml)
python3 -m modular_inference examples/config_xgboost_only.yaml

# 3. Metrics
make metrics DB=output/results.db
```

See `MODULAR_INFERENCE_USAGE.md` for YAML ingester options and
`docs/TCPREPLAY_DATA_COLLECTION.md` for the exact reproducible recipe.

---

## Tier 3 — live tcpreplay

Replays a pcap onto a wire so RustiFlow captures it **realtime** (root +
eBPF), exactly like a production IDS. Three equivalent paths — all produce
`results.db` + `predictions.jsonl` that `make metrics` reads. No retraining.

> **Recommended dataset:** `datasets/MQTT-IoT/pcap_files/scan_A.pcap`
> (~2 min @10 Mbps, good attack/benign mix).

### Path A — local 3-terminal (most reproducible)

RustiFlow on `lo` → CSV → modular_inference tails it → SQLite. No Docker.

```bash
make replay-test PCAP=datasets/MQTT-IoT/pcap_files/scan_A.pcap   # prints exact cmds
```

```bash
# T1 (root)
sudo RustiFlow/target/release/rustiflow \
  --features cic --output csv --export-path /tmp/rustiflow_live.csv \
  --header --early-export 5 --active-timeout 60 --idle-timeout 10 realtime lo
# T2
python3 -m modular_inference examples/config_realtime_local.yaml
# T3 (root)
sudo tcpreplay --intf1=lo --mbps=10 datasets/MQTT-IoT/pcap_files/scan_A.pcap
```

After replay, wait ~15 s for idle flows to expire, Ctrl-C T1+T2, then
`make metrics DB=output/realtime_local_results.db`.

### Path B — Docker root compose (one command, robust fallback)

Single host-networked container runs RustiFlow + modular_inference.

```bash
make replay-test-docker                                      # build + start + cmds
sudo tcpreplay --intf1=lo --mbps=10 datasets/MQTT-IoT/pcap_files/scan_A.pcap
docker logs -f thesis_inference
make metrics DB=output/results.db
docker compose down
```

Override interface: `CAPTURE_INTERFACE=eth0 make replay-test-docker`.

### Path C — sec-testbed full stack (closest to real deployment)

tcpreplay runs inside `sec_attacker`, traffic crosses the OVS bridge,
`sec_inference` captures it. `../datasets` is mounted read-only at
`/datasets` inside `sec_attacker`.

```bash
cd sec-testbed && make init && make start && cd ..
make -C sec-testbed pcap-replay \
  PCAP_DATASET_PATH=/datasets/MQTT-IoT/pcap_files/scan_A.pcap
tail -f sec-testbed/data/inference_results/predictions.jsonl
make metrics DB=sec-testbed/data/inference_results/results.db
```

> ⚠️ **Known caveat:** OVS-bridge delivery of replayed (foreign-MAC) frames
> to `sec_inference` relies on bridge flooding. **If predictions stay at 0
> after a replay, fall back to Path B** — it is functionally equivalent for
> thesis metrics. This is expected behavior, not a pipeline bug.

---

## 3. Monitoring everything

| What | Command |
|---|---|
| Inference container logs (Path C) | `docker logs -f sec_inference --tail=100` |
| Inference container logs (Path B) | `docker logs -f thesis_inference` |
| Live predictions stream | `tail -f sec-testbed/data/inference_results/predictions.jsonl` |
| Live prediction count | `watch -n2 'sqlite3 sec-testbed/data/inference_results/results.db "SELECT COUNT(*) FROM predictions;"'` |
| Container/testbed status | `make -C sec-testbed status` &nbsp;·&nbsp; `docker ps` |
| Grafana dashboards | http://localhost:3000 (admin/admin) |
| Prometheus metrics | http://localhost:9090 |

Prediction record schema (`predictions.jsonl`): `flow_id, timestamp,
src_ip, dst_ip, prediction, confidence, total_latency_ms`.

---

## 4. Thesis metrics

```bash
make metrics DB=<path-to-results.db>
# = python3 -m modular_inference.metrics.analyzer <db> output/metrics_export
```

Prints classification metrics, TTD percentiles, per-phase latency breakdown,
model comparison; exports `output/metrics_export/{predictions.csv,
analysis_summary.json}`. Single-metric drilldowns:

```bash
python3 modular_inference/metrics/analyzer.py output/results.db precision_recall_f1
python3 modular_inference/metrics/analyzer.py output/results.db total_time_detection
python3 modular_inference/metrics/analyzer.py output/results.db latency_breakdown
```

**TTD** = wall-clock from flow ingestion to classification output
(`total_latency_ms`). Thesis target: avg TTD < 5 ms/flow for XGBoost CIC.

> ⚠️ **Generalization warning.** The MQTT-IoT model scores near-perfect on
> its own test split (likely dataset cleanliness / 5-tuple leakage).
> **Before citing IDS results, replay the unseen
> `datasets/MQTT-IoT/pcap_files/poc_combined.pcap`** and report those
> numbers too. `poc_combined.pcap` has no biflow labels, so treat its
> output as a behavioral generalization check, not a labeled P/R/F1.

---

## 5. Troubleshooting

| Symptom | Fix |
|---|---|
| Path C predictions stay 0 | Expected OVS flooding limitation → use Path B |
| eBPF program fails to load | `RustiFlow/fix_btf_error.sh`; need kernel 5.8+ |
| `make test` "passes" but inference untested | `make test` skips `modular_inference/` — run `pytest modular_inference/tests/` |
| Docker eBPF errors | Use native Docker, **not** Docker Desktop (`--network host` needed) |
| `feature_names` empty / no validation | Ensure `<model>.features.json` sidecar exists next to the model |
| No predictions, no errors | Wait for idle-timeout flow expiry (~15 s post-replay) before Ctrl-C |

Full guide: `docs/TROUBLESHOOTING.md`.

---

## 6. Success criteria & baselines

| Test | Expected time | Pass condition |
|---|---|---|
| `make check` | ~3 min | lint clean, build OK, tests green |
| `pytest modular_inference/tests/` | ~15 s | all green |
| Minimal offline | <5 s | ≥1 prediction, avg latency <5 ms |
| Tier 2 offline (scan_A) | ~2 min | ~26K flows, labeled P/R/F1 reported |
| Tier 3 live (any path) | 5–15 min | `predictions` count >0, `make metrics` runs |
| Generalization (poc_combined) | ~5 min | predictions produced; sanity-check class mix |

---

**Canonical deep-dive docs:** `docs/TCPREPLAY_DATA_COLLECTION.md` (replay
recipes) · `THESIS_METRICS_GUIDE.md` (metric defs + SQL) ·
`MODULAR_INFERENCE_USAGE.md` (YAML config) · `TESTING_PLAYBOOK.md` (scripted
scenarios) · `sec-testbed/docs/ARCHITECTURE.md` (testbed) ·
`docs/TROUBLESHOOTING.md`. Full inventory: `DOCUMENTATION_INDEX.md`.

_Last updated: 2026-05-18_
