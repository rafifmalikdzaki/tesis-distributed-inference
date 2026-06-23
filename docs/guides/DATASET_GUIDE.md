# Adding a New Dataset

How to onboard a new PCAP corpus so it works with the generic trainer (`make train`) and per-attack inference harness (`make attack-suite`).

---

## 0. Prerequisites

For every pcap you want to **train on** you need a matching **biflow CSV** with 5-tuple + `is_attack` column. Unlabeled pcaps can still be replayed via the attack suite but won't contribute to P/R/F1 metrics.

Biflow CSV must contain (column-name aliases are accepted, see `modular_inference/training/labelers/biflow_labeler.py`):
- `ip_src` / `src_ip`
- `ip_dst` / `dst_ip`
- `prt_src` / `src_port`
- `prt_dst` / `dst_port`
- `proto` / `protocol`
- `is_attack` (0 = benign, 1 = attack)

---

## 1. Scaffold

```bash
make new-dataset NAME=CICIoT2023
```

Creates:
```
datasets/CICIoT2023/
├── pcap_files/
├── biflow_features/
└── dataset.yaml.template   ← rename to dataset.yaml after editing
```

---

## 2. Drop Files

```bash
cp /path/to/*.pcap          datasets/CICIoT2023/pcap_files/
cp /path/to/biflow_*.csv    datasets/CICIoT2023/biflow_features/
```

---

## 3. Edit `dataset.yaml`

```yaml
name: ciciot2023                # slug — used in result paths (output/results/<slug>/)
description: "CIC IoT 2023 attack scenarios"
pcap_dir: pcap_files            # relative to this YAML
biflow_dir: biflow_features
feature_set: cic                # RustiFlow profile: cic | basic | cidds | nfstream | rustiflow
model_name: xgboost_cic         # output stem: <model_name>.joblib

pairs:
  - pcap: benign.pcap
    biflow: biflow_benign.csv
    attack_type: benign
    description: "Baseline benign traffic"
  - pcap: ddos_syn.pcap
    biflow: biflow_ddos_syn.csv
    attack_type: ddos_syn
    description: "TCP SYN flood DDoS"
  - pcap: bruteforce_ssh.pcap
    biflow: biflow_bruteforce_ssh.csv
    attack_type: bruteforce_ssh
    description: "SSH credential bruteforce"
  - pcap: recon_combined.pcap
    biflow: null                # ← unlabeled: skipped at training time, replayed at suite time
    attack_type: recon_mixed
    description: "Combined recon — used for inference latency benchmarks only"
```

### Field reference

| Field | Required | Notes |
|---|---|---|
| `name` | yes | Lowercase slug. Becomes the `DATASET` variable value and result directory name. |
| `description` | no | Free text |
| `pcap_dir` | no | Defaults to `pcap_files` |
| `biflow_dir` | no | Defaults to `biflow_features` |
| `feature_set` | no | Defaults to `cic`. Must match a RustiFlow profile. |
| `model_name` | no | Defaults to `xgboost_cic`. Becomes `<model_name>.joblib` etc. |
| `pairs[].pcap` | yes | Filename inside `pcap_dir` |
| `pairs[].biflow` | nullable | Filename inside `biflow_dir`, or `null` for unlabeled |
| `pairs[].attack_type` | yes | Slug — becomes sub-directory under `output/results/<dataset>/` |
| `pairs[].description` | no | Shown in suite output |

---

## 4. Sanity Check

```bash
make train-dry DATASET=ciciot2023
```

Should print every planned pcap→biflow pair without extracting features. Catches missing files or typos before a multi-hour extract.

---

## 5. Train

```bash
make train DATASET=ciciot2023
```

This will:
1. Extract CIC features per pcap with RustiFlow (skipped if cached CSV exists)
2. Join biflow ground-truth (5-tuple match, bidirectional, attack-wins)
3. Combine, stratified 80/20 split
4. Train XGBoost
5. Publish model to `modular_inference/models/` and `sec-testbed/data/models/`
6. Write `output/training/ciciot2023_cic/run_manifest.json`

Outputs land in `output/training/<dataset>_<feature>/`.

---

## 6. Run Inference Suite

```bash
make attack-suite DATASET=ciciot2023
```

Per pcap:
1. Set `INFERENCE_PCAP` env var → restart `rustiflow-inference` container
2. Poll `results.db` until row count stabilises (`SETTLE_SECS=15` default)
3. Copy `results.db`, `predictions.jsonl`, `predictions.log` → `output/results/ciciot2023/<attack_type>/`
4. Compute thesis metrics (P/R/F1 if biflow available, latency always)
5. Write `manifest.json` per attack + aggregate `suite_summary.json`

### Selective runs

```bash
make attack-suite-only DATASET=ciciot2023 ONLY=ddos_syn,bruteforce_ssh
make attack-suite-skip DATASET=ciciot2023 SKIP=recon_mixed
```

### Inspect results

```bash
make results-summary DATASET=ciciot2023

# Drill down:
sqlite3 output/results/ciciot2023/ddos_syn/results.db \
  "SELECT predicted_label, COUNT(*) FROM predictions GROUP BY predicted_label;"

cat output/results/ciciot2023/ddos_syn/manifest.json | jq .
cat output/results/ciciot2023/suite_summary.json     | jq .
```

---

## 7. Common Gotchas

| Symptom | Cause | Fix |
|---|---|---|
| `❌ Dataset descriptor not found` | DATASET slug doesn't match dir name | Check `datasets/<NAME>/dataset.yaml` exists; slug is lowercased + hyphenated |
| Training fails on duplicate columns | Cached CSVs poisoned by old normalizer | `rm output/training/<dataset>_*/labeled_combined.csv train.csv test.csv` and re-run |
| Attack suite hangs on first pcap | Inference container not healthy | Check `docker logs sec_inference`; bridge issues see [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) troubleshooting |
| `predictions.true_label` all NULL after suite | Biflow path wrong / column names unrecognised | Verify biflow CSV columns match aliases in `biflow_labeler.py::_COL_ALIASES` |
| Sparse predictions | Pcap has few distinct flows | Inspect with `capinfos <pcap>` — short captures yield few biflows |

---

## 8. Directory Layout After Training + Suite

```
datasets/CICIoT2023/
├── dataset.yaml
├── pcap_files/
│   ├── benign.pcap
│   ├── ddos_syn.pcap
│   └── ...
└── biflow_features/
    ├── biflow_benign.csv
    └── ...

output/
├── training/
│   └── ciciot2023_cic/
│       ├── flows_benign.csv          ← extracted features (cached)
│       ├── flows_ddos_syn.csv
│       ├── labeled_combined.csv
│       ├── train.csv  test.csv
│       └── run_manifest.json
└── results/
    └── ciciot2023/
        ├── benign/
        │   ├── results.db
        │   ├── predictions.jsonl
        │   ├── predictions.log
        │   ├── metrics.txt
        │   └── manifest.json
        ├── ddos_syn/  ...
        ├── bruteforce_ssh/  ...
        └── suite_summary.json
```

This per-attack split makes downstream analysis trivial — load any single `results.db` independently, or aggregate via `suite_summary.json`.

---

## See Also

- [MAKEFILE_GUIDE.md](MAKEFILE_GUIDE.md) — All `make` targets
- [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) — sec-testbed end-to-end
- [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md) — Metric equations + SQL
- `modular_inference/training/labelers/biflow_labeler.py` — Biflow column aliases + join logic
- `modular_inference/training/extractors/rustiflow.py` — RustiFlow extractor wrapper
