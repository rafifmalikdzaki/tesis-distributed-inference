# tcpreplay Data Collection Runbook

How to replay MQTT-IoT pcaps through the trained `xgboost_cic` inference
pipeline and collect thesis metrics (precision/recall/F1, time-to-detection,
latency breakdown, throughput).

There are **three** equivalent paths. All produce a SQLite `results.db` +
`predictions.jsonl` that `make metrics` reads. No model retraining is needed —
`modular_inference/models/xgboost_cic.{json,joblib,features.json}` (95 features)
is current.

## Prerequisites

- RustiFlow release binary: `make build-rustiflow` → `RustiFlow/target/release/rustiflow`
- `tcpreplay` installed; realtime capture needs **root** (eBPF).
- Python deps: `pip install -r requirements-dev.txt`
- Recommended pcap: `datasets/MQTT-IoT/pcap_files/scan_A.pcap`
  (16 MB, ~26K flows, good attack/benign mix, ~2 min @10 Mbps).
  `poc_combined.pcap` is the unseen-data generalization test (no biflow labels).

---

## Path A — Local 3-terminal (reproducible, recommended)

RustiFlow → CSV → `modular_inference` tails it → SQLite. No Docker/OVS.

```bash
make replay-test PCAP=datasets/MQTT-IoT/pcap_files/scan_A.pcap   # prints exact commands
```

Then, from repo root:

```bash
# T1 (root)
sudo RustiFlow/target/release/rustiflow \
  --features cic --output csv --export-path /tmp/rustiflow_live.csv \
  --header --early-export 5 --active-timeout 60 --idle-timeout 10 \
  realtime lo

# T2  (runs until Ctrl-C; --duration defaults to infinite)
python3 -m modular_inference examples/config_realtime_local.yaml

# T3 (root)
sudo tcpreplay --intf1=lo --mbps=10 datasets/MQTT-IoT/pcap_files/scan_A.pcap
```

After tcpreplay finishes, wait ~15 s for idle flows to expire, Ctrl-C T1+T2:

```bash
make metrics DB=output/realtime_local_results.db
```

---

## Path B — Docker root compose (one command)

Single host-networked container running RustiFlow + `modular_inference`
(same image as sec-testbed). Predictions land directly in `./output/`.

```bash
make replay-test-docker                                  # build + start + print commands
sudo tcpreplay --intf1=lo --mbps=10 datasets/MQTT-IoT/pcap_files/scan_A.pcap
docker logs -f thesis_inference                          # watch
tail -f output/predictions.jsonl
make metrics DB=output/results.db
docker compose down
```

Override interface/model via env, e.g. `CAPTURE_INTERFACE=eth0 make replay-test-docker`.

---

## Path C — sec-testbed full stack (OVS bridge, attack VMs)

Closest to a real deployment: tcpreplay runs inside `sec_attacker`, traffic
crosses the OVS bridge, `sec_inference` captures it.

```bash
cd sec-testbed && make init && make start && cd ..
# datasets/ is now mounted into sec_attacker at /datasets
make -C sec-testbed pcap-replay PCAP_DATASET_PATH=/datasets/MQTT-IoT/pcap_files/scan_A.pcap
tail -f sec-testbed/data/inference_results/predictions.jsonl
make metrics DB=sec-testbed/data/inference_results/results.db
```

> OVS-bridge delivery of replayed (foreign-MAC) frames to `sec_inference`
> relies on bridge flooding. If predictions stay empty, fall back to Path B.

---

## Metrics

`make metrics DB=<path>` runs `modular_inference.metrics.analyzer`, printing
classification metrics, TTD percentiles, per-phase latency breakdown, and model
comparison, and exporting `output/metrics_export/{predictions.csv,analysis_summary.json}`.
See `THESIS_METRICS_GUIDE.md` for metric definitions and raw SQL.

> The MQTT-IoT model scores near-perfect on its own test split — likely
> dataset cleanliness / 5-tuple leakage. Validate generalization by replaying
> `poc_combined.pcap` (unseen) before citing IDS results in the thesis.
