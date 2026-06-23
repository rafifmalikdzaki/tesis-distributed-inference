# Makefile Reference Guide

Single entry-point for every workflow in the thesis monorepo. Run `make help` for a categorised list of all targets; this file is the long-form reference with usage patterns and variable definitions.

---

## Quick Index

| I want to… | Command |
|---|---|
| See all targets | `make help` |
| See current variable values | `make vars` |
| Build everything | `make build` |
| Run all tests | `make test` |
| CI-equivalent check (lint+build+test) | `make check` |
| Train model on a dataset | `make train DATASET=mqtt-iot` |
| Run inference on all attacks | `make attack-suite DATASET=mqtt-iot` |
| Compute metrics on one DB | `make metrics DB=... BIFLOW=...` |
| Scaffold a new dataset | `make new-dataset NAME=MyDataset` |
| Per-attack summary table | `make results-summary DATASET=mqtt-iot` |

---

## Variables (override on CLI)

| Variable | Default | Purpose |
|---|---|---|
| `DATASET` | `mqtt-iot` | Dataset slug (resolves to `datasets/<NAME>/dataset.yaml`) |
| `DATASET_YAML` | derived | Override path to dataset descriptor directly |
| `PCAP` | `datasets/MQTT-IoT/pcap_files/scan_A.pcap` | Single pcap path for `replay-test` |
| `DB` | `output/realtime_local_results.db` | Path to results.db for `metrics` |
| `BIFLOW` | unset | Ground-truth CSV for `metrics` join (enables P/R/F1) |
| `TX_GEN` | unset | Transmitted packet count (PDR numerator) |
| `TCPREPLAY_LOG` | unset | Log file to parse for tx counts |
| `CPU_LOG` | unset | JSONL CPU samples for utilisation metric |
| `ZLT_SAMPLES` | unset | Rate-sweep JSON for Zero-Loss-Throughput |
| `ONLY` / `SKIP` | unset | Attack-type filters for `attack-suite-only`/`-skip` |
| `RUSTIFLOW_BIN` | `RustiFlow/target/release/rustiflow` | Path to built binary |

Override syntax: `make <target> VAR=value VAR2=value2`.

---

## Target Reference

### General

- **`help`** — Prints all targets grouped by section, with current variable hints. Default goal.
- **`vars`** — Dumps resolved variable values (useful for debugging path issues).

### Building

- **`build`** — Builds RustiFlow release binary. Depends on `build-rustiflow`.
- **`build-rustiflow`** — `cargo build --release` in `RustiFlow/`.
- **`build-python-check`** — Lightweight Python syntax sweep (no full lint).

### Testing

- **`test`** — All component tests: `test-rustiflow` + `test-python` + `test-inference`.
- **`test-inference`** — `pytest modular_inference/tests/ -q`.
- **`test-rustiflow`** — `cargo test --lib`.
- **`test-python`** — CBR_Research pytest if `pyproject.toml` present.

### Linting / Formatting

- **`lint`** — Clippy + pylint/flake8 across components.
- **`fmt`** — `cargo fmt` + `black`.

### Cleaning

- **`clean`** — Cargo clean + Python `__pycache__` removal.
- **`distclean`** — `clean` + delete `target/` and `Cargo.lock`.

### Training (any dataset via `dataset.yaml`)

- **`train DATASET=<slug>`** — Generic trainer. Reads `datasets/<NAME>/dataset.yaml`, extracts CIC features from every labeled pcap, joins biflow labels, trains XGBoost, publishes artefacts to `modular_inference/models/` and `sec-testbed/data/models/`.
  ```bash
  make train DATASET=mqtt-iot
  make train DATASET=ciciot2023   # if you've added it
  ```
- **`train-dry`** — Dry-run: prints planned pcap→biflow pairs without extraction.
- **`new-dataset NAME=...`** — Scaffolds `datasets/<NAME>/{pcap_files,biflow_features}/` and copies a `dataset.yaml.template`. See [`DATASET_GUIDE.md`](DATASET_GUIDE.md) for the rest.
- **`train-mqtt`** — Legacy MQTT-IoT-specific wrapper around `scripts/train_mqtt_xgboost.py`. Use `train` for new work.

### Attack Suite — per-attack inference + metrics

Runs inference on every pcap defined in `dataset.yaml`. Each pcap produces an isolated result directory under `output/results/<dataset-name>/<attack_type>/` containing `results.db`, `predictions.jsonl`, `predictions.log`, `metrics.txt`, `manifest.json`. Top-level `suite_summary.json` aggregates all runs.

Five modes — pick by realism vs. speed trade-off:

| Mode | Make target | What happens | When to use |
|---|---|---|---|
| **Path A (offline)** | `attack-suite` | RustiFlow reads pcap directly (no network) → inference | Fast, deterministic, every flow captured. Best for thesis numbers when network realism doesn't matter. |
| **Path C (Docker capture)** | `attack-suite-pathc` | `sec_attacker` runs `tcpreplay` over OVS bridge → `sec_victim`; OVS mirrors to `sec_monitor` where `tcpdump` captures; capture extracted to host → RustiFlow → inference | Full Docker testbed. Real network conditions (drops, ordering). Includes Packet Drop Rate metric. Capture-then-process, **not** live. |
| **Path C real-time** | `attack-suite-pathc-realtime` | Host `rustiflow realtime` on `sec-br` (OVS bridge visible on host) → tail-mode CSV → host Python tail inference; `tcpreplay` runs inside `sec_attacker`. Per-row XGBoost. | Live thesis evidence with per-row inference path (baseline). Needs sudo. |
| **Path C real-time CBR/NSQ** | `attack-suite-pathc-realtime-cbr` | Host rustiflow → CSV tail → bridge (dual-trigger bucket size+time) → NSQ topic → worker pool does **single vectorized** `model.predict(batch)` per bucket. Workers run on host or in `sec_cbr_workers` container. | CBR thesis architecture: batched inference, NSQ-managed queue, multiple workers. Use to measure batch-size / latency trade-off. Needs sudo. |
| **Local loopback** | `attack-suite-tcpreplay-host` | `tcpreplay` on `lo`, host-level RustiFlow realtime + Python (needs sudo) | Realistic capture without Docker. Useful when testbed containers aren't up. |

**Path A targets (no Docker, no sudo):**
- `attack-suite DATASET=<slug>` — Full sweep
- `attack-suite-only ONLY=a,b,c` — Subset
- `attack-suite-skip SKIP=a,b` — All except
- `results-summary DATASET=<slug>` — Tabular summary

**Path C targets — capture-then-process (Docker testbed must be up):**
- `attack-suite-pathc DATASET=<slug>` — Full sweep through Docker
- `attack-suite-pathc-only ONLY=a,b,c` — Subset
- `attack-suite-pathc-skip SKIP=a,b` — All except

**Path C real-time targets — live inference (Docker testbed up + sudo):**
- `sudo -E make attack-suite-pathc-realtime DATASET=<slug>` — Full sweep, live inference
- `sudo -E make attack-suite-pathc-realtime-only ONLY=a,b,c` — Subset, live inference
- `sudo -E make attack-suite-pathc-realtime-skip SKIP=a,b` — All except, live inference

**Path C real-time CBR/NSQ targets — batched inference (Docker testbed up + sudo):**
- `sudo -E make attack-suite-pathc-realtime-cbr DATASET=<slug>` — Full sweep, CBR batched
- `sudo -E make attack-suite-pathc-realtime-cbr-only ONLY=a,b,c` — Subset
- `sudo -E make attack-suite-pathc-realtime-cbr-skip SKIP=a,b` — All except
- Add `MODE=container` to any of these to run workers inside `sec_cbr_workers` container (default `MODE=host`)
- CBR mode auto-starts `sec_nsqlookupd` + `sec_nsqd` via the `cbr` docker compose profile

Prereqs for Path C (all three modes):
```bash
cd sec-testbed && docker compose up -d switch victim monitor attacker
# (sec_inference container can stay down — Path C captures via monitor or host sec-br)
```

**Local loopback target:**
- `sudo -E make attack-suite-tcpreplay-host DATASET=<slug>` — needs root (rustiflow realtime + tcpreplay)

Env overrides for the harnesses:
- `INFER_DURATION=1800` — max seconds the inference stage runs per pcap (Path A & C; real-time default 3600)
- `MBPS=10` — tcpreplay rate Mbps; `0` = topspeed (Path C, loopback)
- `SETTLE_SECS=10` — quiet window after tcpreplay before stopping capture/inference (real-time default 15)
- `STARTUP_GRACE=4` — Path C real-time: seconds to wait for host rustiflow + Python to attach before launching tcpreplay
- `BRIDGE_IFACE=sec-br` — Path C real-time: host-visible OVS bridge interface
- `MODE=host|container` — Path C CBR: worker placement (default `host`)
- `WORKERS=2` — Path C CBR: NSQ worker process count
- `BATCH_SIZE=128` — Path C CBR: bridge bucket size trigger (rows)
- `FLUSH_INTERVAL_MS=100` — Path C CBR: bridge bucket time trigger (ms)
- `CBR_SCHEMA=cic` — Path C CBR: worker preprocessor schema (`cic` or `argus`)
- `MONITOR_IFACE=eth0` — Path C capture: which iface tcpdump listens on inside monitor container
- `ATTACKER_IFACE=eth0` — Path C (all modes): which iface tcpreplay sends from inside attacker
- `IFACE=lo` — local loopback mode interface
- `RUSTIFLOW_BIN=path` / `MODEL_PATH=path` — override defaults

```bash
# Full sweep
make attack-suite DATASET=mqtt-iot

# Skip the 3GB sparta pcap and unlabeled combined pcap
make attack-suite-skip DATASET=mqtt-iot SKIP=sparta_recon,combined

# Faster local turn-around
SETTLE_SECS=10 INFERENCE_TIMEOUT=300 make attack-suite-only ONLY=scan_aggressive
```

### Local Replay (manual 3-terminal runbook)

- **`replay-test PCAP=...`** — Prints the local 3-terminal tcpreplay sequence.
- **`replay-test-docker PCAP=...`** — Brings up the root-compose stack + prints replay commands.

### Metrics (single DB)

- **`metrics DB=path [BIFLOW=path] [TX_GEN=N] [CPU_LOG=path]`** — Computes Eq. 3.1–3.7 from thesis:
  - Without BIFLOW: latency + TTD + class distribution only
  - With BIFLOW: + Precision / Recall / F1 (joins biflow ground truth into `predictions.true_label`)
  - With TX_GEN or TCPREPLAY_LOG: + Packet Drop Rate
  - With CPU_LOG: + CPU utilisation
  - With ZLT_SAMPLES: + Zero-Loss Throughput
- **`metrics-cpu-sample CPU_LOG=path DURATION=N`** — Samples CPU% every `INTERVAL` seconds into JSONL.

```bash
# Bare latency only
make metrics DB=output/results.db

# Full thesis metrics
make metrics DB=output/results.db BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv

# With PDR + CPU
make metrics DB=output/results.db \
    BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv \
    TX_GEN=52516 CPU_LOG=output/cpu.jsonl
```

### Info

- **`info`** — Dumps component presence/status overview.
- **`docs`** — Lists key documentation files.

---

## Common Workflows

### A. Add a brand-new dataset → train → evaluate

```bash
# 1. Scaffold
make new-dataset NAME=CICIoT2023
# 2. Drop pcaps + biflow CSVs into datasets/CICIoT2023/
# 3. Edit dataset.yaml.template → dataset.yaml (see DATASET_GUIDE.md)
# 4. Train
make train DATASET=ciciot2023
# 5. Run per-attack inference suite
make attack-suite DATASET=ciciot2023
# 6. Inspect
make results-summary DATASET=ciciot2023
```

### B. Re-run inference on one pcap with metrics

```bash
INFERENCE_PCAP=/datasets/MQTT-IoT/pcap_files/mqtt_bruteforce.pcap \
    docker compose -f sec-testbed/docker-compose.yaml up -d --force-recreate rustiflow-inference

# wait for inference to settle, then:
make metrics DB=sec-testbed/data/inference_results/results.db \
             BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_mqtt_bruteforce.csv
```

### C. CI-style sanity check before commit

```bash
make check        # lint + build + test
make test-inference  # explicit Python pipeline tests
```

---

## Output Layout

```
output/
├── training/
│   └── <dataset>_<feature>/        ← train_dataset.py outputs
│       ├── flows_<pcap>.csv
│       ├── labeled_combined.csv
│       ├── train.csv  test.csv
│       └── run_manifest.json
├── results/
│   └── <dataset>/                  ← attack-suite outputs
│       ├── <attack_type>/
│       │   ├── results.db          ← SQLite predictions
│       │   ├── predictions.jsonl   ← structured per-flow
│       │   ├── predictions.log     ← human-readable
│       │   ├── metrics.txt         ← captured Eq. 3.x output
│       │   └── manifest.json       ← run metadata + summary counts
│       └── suite_summary.json      ← aggregate across all attacks
└── metrics_export/                 ← analyzer.py JSON dumps
```

---

## See Also

- [DATASET_GUIDE.md](DATASET_GUIDE.md) — Adding a new dataset, dataset.yaml schema
- [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) — End-to-end sec-testbed Path C runbook
- [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md) — Equation definitions + raw SQL
- [THE_ULTIMATE_TESTING_GUIDE.md](THE_ULTIMATE_TESTING_GUIDE.md) — Tiered testing workflow
