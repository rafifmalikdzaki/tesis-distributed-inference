# Thesis Inference System — How to Use

End-to-end runbook. Brings the stack up, replays a pcap, captures predictions, computes every metric defined in §3.6 of the thesis.

All commands run from repo root `/home/dzakirm/Research/tesis-research` unless noted.

---

## 0. TL;DR

```bash
# 1. Bring stack up
cd sec-testbed
docker compose up -d switch victim monitor attacker rustiflow-inference

# 2. Replay pcap (optional — inference also reads pcap directly via INFERENCE_PCAP)
docker exec -d sec_attacker /attack_scenarios/attack_tools.sh \
    --pcap-replay /datasets/MQTT-IoT/pcap_files/scan_A.pcap

# 3. Watch predictions live
tail -f data/inference_results/predictions.log

# 4. Compute thesis metrics
cd ..
make metrics \
    DB=sec-testbed/data/inference_results/results.db \
    BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv \
    TX_GEN=$(capinfos -c datasets/MQTT-IoT/pcap_files/scan_A.pcap | grep -oE '[0-9]+ k?$' | tr -d k) \
    CPU_LOG=output/cpu.jsonl
```

---

## 1. Prerequisites

| Need | Why | Verify |
|---|---|---|
| Docker (native, not Desktop) | OVS bridge + eBPF needs host kernel | `docker run --rm hello-world` |
| Linux kernel 5.8+ | eBPF (TC) for realtime mode | `uname -r` |
| `tcpdump`, `capinfos`, `tcpreplay` | Packet counts, replay | `which tcpdump capinfos tcpreplay` |
| `sudo` for OVS cleanup | Bridge orphans on crash | `sudo -v` |
| Python 3.10+ | host-side metrics | `python3 --version` |
| pre-built RustiFlow binary | inference container reuses it | `ls RustiFlow/target/release/rustiflow` |
| trained model | XGBoost CIC | `ls modular_inference/models/xgboost_cic.joblib` |

Build RustiFlow once if missing:

```bash
cd RustiFlow && cargo build --release && cd ..
cargo run --manifest-path RustiFlow/Cargo.toml -p xtask -- ebpf-ipv4 --release
cargo run --manifest-path RustiFlow/Cargo.toml -p xtask -- ebpf-ipv6 --release
```

---

## 2. Architecture (what runs where)

```
host kernel + OVS daemon  ── sec-br ─── attacker  (sec_attacker, tcpreplay)
                                  ├──── victim    (sec_victim)
                                  ├──── monitor   (sec_monitor, tcpdump → pcap)
                                  └──── inference (sec_inference)
                                                  ├── RustiFlow (pcap or realtime → CSV)
                                                  └── modular_inference (Python pipeline)
                                                      └── SQLite + JSONL + text logs
```

**Mode of operation in this build:** `sec_inference` reads a pcap file directly (`INFERENCE_PCAP=/datasets/...`) — kernel 7.0.8-zen has an aya/TC compatibility bug that breaks realtime eBPF attach. `sec_monitor` still captures wire traffic from the attacker for archival. Drop the env var on a working kernel to switch back to realtime.

---

## 3. Start the stack

```bash
cd sec-testbed
docker compose up -d switch victim monitor attacker rustiflow-inference
```

cadvisor / prometheus / grafana are optional and skipped by default (kernel 7.0.8-zen lacks `xt_DNAT`, so containers with port mappings fail to start — see Troubleshooting). Add them back when the kernel issue is resolved.

Health check:

```bash
docker ps --format '{{.Names}}\t{{.Status}}'
# expect: switch / victim / monitor / attacker / inference all "healthy"
```

Bring everything down (also deletes the OVS bridge):

```bash
docker compose down
```

---

## 4. Replay a pcap

Two parallel paths — both run together, no conflict:

### 4a. Inference reads pcap directly (deterministic)

Set in `.env`:

```
INFERENCE_PCAP=/datasets/MQTT-IoT/pcap_files/scan_A.pcap
```

`sec_inference` processes that pcap file end-to-end. Independent of attacker.

### 4b. Attacker replays to OVS (wire traffic + monitor capture)

```bash
docker exec -d sec_attacker /attack_scenarios/attack_tools.sh \
    --pcap-replay /datasets/MQTT-IoT/pcap_files/scan_A.pcap
```

Traffic crosses the bridge to victim. `sec_monitor` captures all of it to `data/captures/full_capture_*.pcap` (tcpdump on container `eth0`). Tx_Gen lands in `data/attacker_logs/pcap_replay.log` after completion.

Override the file:

```bash
docker exec -d sec_attacker /attack_scenarios/attack_tools.sh \
    --pcap-replay /datasets/MQTT-IoT/pcap_files/poc_combined.pcap
```

---

## 5. Watch predictions live

Three logs land in `sec-testbed/data/inference_results/`:

| File | Format | Use for |
|---|---|---|
| `predictions.log` | one human-friendly line per flow | `tail -f` live |
| `predictions.jsonl` | structured JSON, one per line | feed scripts |
| `results.db` | SQLite, queryable | metrics + thesis tables |

```bash
# live tail
tail -f sec-testbed/data/inference_results/predictions.log
# sample line:
# 2026-05-26T08:00:56.769  label=1 conf=0.9998  flow=flow_3  10.0.0.16:32968 -> 192.168.1.7:1883 proto=6  lat=0.62ms

# JSONL sample
head -1 sec-testbed/data/inference_results/predictions.jsonl | python3 -m json.tool

# row count
docker exec sec_inference python3 -c "import sqlite3; print(sqlite3.connect('/data/inference_results/results.db').execute('SELECT COUNT(*) FROM predictions').fetchone()[0])"
```

---

## 6. Compute thesis metrics (§3.6)

`make metrics` runs the full pipeline. Inputs map onto the thesis equations:

```bash
make metrics \
    DB=sec-testbed/data/inference_results/results.db \
    BIFLOW=datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv \
    TX_GEN=114015 \
    CPU_LOG=output/cpu.jsonl
```

| Equation | Variable | How to obtain |
|---|---|---|
| 3.1 ZLT | `ZLT_SAMPLES=path.json` | Run rate-sweep harness (TODO) and dump `[{"rate_mbps":R,"pdr_pct":L}, …]` |
| 3.2 PDR | `TX_GEN=N` or `TCPREPLAY_LOG=path` | `capinfos -c <pcap>` or parse log |
| 3.3 TTD | DB column `total_latency_ms` | Auto |
| 3.4 CPU | `CPU_LOG=output/cpu.jsonl` | `make metrics-cpu-sample` |
| 3.5–3.7 | `BIFLOW=path.csv` | Use the dataset's biflow ground-truth CSV |

### 6a. Sample CPU during a run

```bash
# In a second terminal while the replay is running:
make metrics-cpu-sample CPU_LOG=output/cpu.jsonl DURATION=120 INTERVAL=1
```

Writes `output/cpu.jsonl` (one record per second, per-core %). `make metrics` then aggregates to Eq. 3.4.

### 6b. Just classification metrics

```bash
# Label first (one-off after a new run):
python3 -m modular_inference.metrics.label_predictions \
    sec-testbed/data/inference_results/results.db \
    datasets/MQTT-IoT/biflow_features/biflow_scan_A.csv

# Then read individual metrics:
python3 -c "
from modular_inference.metrics.queries import ThesisMetricsExtractor
with ThesisMetricsExtractor('sec-testbed/data/inference_results/results.db') as x:
    print(x.precision_recall_f1())
"
```

### 6c. Sample output

```
[CLASSIFICATION METRICS — Eq. 3.5/3.6/3.7]
  Precision (3.5):  1.0000
  Recall    (3.6):  1.0000
  F1-Score  (3.7):  1.0000
  Confusion: TP=20261  FP=0  FN=0  TN=5997

[TIME-TO-DECISION — Eq. 3.3]
  Avg:  1.264 ms   P95: 2.130 ms   P99: 4.477 ms

[PACKET DROP RATE — Eq. 3.2]
  Tx_Gen=114015   Rx_App=26258   PDR(%)=76.97

[CPU UTILISATION — Eq. 3.4]
  CPU_Util(avg over 20 cores): 76.126 %
```

**Caveat — PDR semantics:** Tx_Gen is packets emitted by tcpreplay; Rx_App is flows classified. Many packets bundle into one biflow, so a non-zero PDR here does not strictly mean packet loss. For strict thesis interpretation, instrument a packet-level Rx counter in RustiFlow.

**Caveat — perfect P/R/F1:** The MQTT-IoT model scores ≈1.000 on its own held-out split. Treat as a red flag, not a result. See `THESIS_METRICS_GUIDE.md` §"MQTT-IoT dataset notes & generalization caveat" — run `poc_combined.pcap` as the generalization check.

---

## 7. Exported artefacts

After `make metrics` succeeds:

```
output/metrics_export/
├── predictions.csv            # full DB dump
└── analysis_summary.json      # all metrics in one JSON

sec-testbed/data/inference_results/
├── predictions.log            # human-readable, live-tailable
├── predictions.jsonl          # structured stream
└── results.db                 # SQLite, queryable

sec-testbed/data/captures/
└── full_capture_*.pcap        # monitor tcpdump (wire traffic from attacker→victim)

sec-testbed/data/attacker_logs/
├── attack_timeline.log        # replay start/complete events
└── pcap_replay.log            # tcpreplay summary (Tx_Gen / rate / flows)
```

---

## 8. Troubleshooting

### sec_inference unhealthy / RustiFlow exits with `NetlinkError`

Kernel 7.0.8-zen has an aya/TC compat bug. Inference must use `INFERENCE_PCAP=/datasets/...` to bypass realtime eBPF attach. Already set in `.env`. To use realtime on a working kernel, unset `INFERENCE_PCAP` and rebuild.

### `failed to set up container networking: ... bridge sec-br ... operation not supported`

OVS bridge orphan from a prior crash. The cleanup script in `sec-testbed/switch/cleanup_pre_stop.sh` honors `OVS_BRIDGE_NAME` from `.env` now, but a kill -9 or oom-kill can still leave the kernel interface behind.

```bash
docker compose down
sudo ovs-vsctl --if-exists del-br sec-br
ip link show sec-br 2>&1 | head -2   # if still present, reboot needed
```

### `sqlite3.OperationalError: attempt to write a readonly database`

Output dir is container-root-owned. Fixed at startup by `entrypoint.sh` (chmods `/data/inference_results` to 777). If you see this on an older container, fix manually:

```bash
docker exec sec_inference chmod 777 /data/inference_results
docker exec sec_inference chmod 666 /data/inference_results/results.db
```

### `sec_victim` / cadvisor fail with `xt_DNAT` iptables error

Kernel 7.0.8-zen lacks the DNAT extension nf_tables backend expects. Solution: don't expose host ports. `sec_victim` ports are already commented out; attacker reaches victim via 100.64.0.20 internal IP. cadvisor needs port mapping, so skip it.

### Predictions all `label=0`

Model + features mismatch. Verify `<model>.features.json` sidecar exists next to the joblib:

```bash
ls modular_inference/models/xgboost_cic.features.json
```

Without it the pipeline runs with empty feature names → silent zero-vector input. The pipeline log says `Loaded 0 features from …` when this happens.

### Path C realtime won't work, only PCAP mode

Documented kernel limitation. Workaround:
1. **Inference**: keep `INFERENCE_PCAP=...` (read file directly inside container)
2. **Monitor**: still records wire traffic via tcpdump for archival / forensics
3. **Attacker**: still useful — exercises bridge, fills monitor capture
4. **Metrics**: produces identical numbers (model output depends on flows, not on capture mechanism)

When kernel is fixed: unset `INFERENCE_PCAP` in `.env`, redeploy. Realtime resumes automatically.

---

## 9. Adding a new dataset

1. Drop pcap into `datasets/<DATASET>/pcap_files/`.
2. If labeled, drop biflow CSV into `datasets/<DATASET>/biflow_features/biflow_<name>.csv` with `is_attack` column.
3. Set:
   ```bash
   INFERENCE_PCAP=/datasets/<DATASET>/pcap_files/<file>.pcap
   ```
4. `docker compose up -d --force-recreate rustiflow-inference` (or run a fresh stack).
5. After run completes:
   ```bash
   make metrics DB=sec-testbed/data/inference_results/results.db \
                BIFLOW=datasets/<DATASET>/biflow_features/biflow_<name>.csv
   ```

Generalization check (no biflow → only latency + class distribution):

```bash
INFERENCE_PCAP=/datasets/MQTT-IoT/pcap_files/poc_combined.pcap \
    docker compose up -d --force-recreate rustiflow-inference
# After processing:
make metrics DB=sec-testbed/data/inference_results/results.db
# (no BIFLOW → no P/R/F1, but TTD/throughput numbers print)
```

---

## 10. Where the code lives

| Layer | File |
|---|---|
| Flow capture / feature extraction | `RustiFlow/src/` (Rust + eBPF) |
| Inference orchestrator | `modular_inference/core/pipeline.py` |
| Ingestion | `modular_inference/ingesters/csv_ingester.py` |
| XGBoost model | `modular_inference/inference_models/xgboost_model.py` |
| Postprocessor | `modular_inference/postprocessors/threshold.py` |
| SQLite logger (schema source of truth) | `modular_inference/loggers/sqlite_logger.py` |
| JSON / text loggers | `modular_inference/loggers/{json_logger,text_logger}.py` |
| Biflow ground-truth labeler | `modular_inference/metrics/label_predictions.py` |
| Thesis metrics queries | `modular_inference/metrics/queries.py` |
| System metrics (ZLT/PDR/CPU) | `modular_inference/metrics/system_metrics.py` |
| Metrics CLI / analyzer | `modular_inference/metrics/analyzer.py` |
| Container entrypoint | `sec-testbed/inference/entrypoint.sh` |
| Inference Dockerfile (prebuilt-binary variant) | `sec-testbed/inference/Dockerfile.prebuilt` |
| Compose stack | `sec-testbed/docker-compose.yaml` |

---

## 11. Tests

```bash
# Inference pipeline (199 tests):
python3 -m pytest modular_inference/tests/ -q

# Rust unit tests:
cd RustiFlow && cargo test --lib && cd ..

# Full CI gate:
make check
```

---

## 12. Related docs

| Topic | File |
|---|---|
| Metric definitions + SQL | `THESIS_METRICS_GUIDE.md` |
| Modular-inference API + YAML config | `MODULAR_INFERENCE_USAGE.md` |
| Architecture overview | `RESEARCH_SYSTEM_SUMMARY.md` |
| Build prerequisites | `BUILD.md` |
| Troubleshooting (full) | `docs/TROUBLESHOOTING.md` |
| Testing playbook | `THE_ULTIMATE_TESTING_GUIDE.md` |
