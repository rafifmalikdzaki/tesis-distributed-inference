# Datasets

The pcap inputs are **not tracked in git** (multi-GB). Fetch them yourself and place
them at the paths below, then verify with the shipped checksums.

## Expected layout

```
datasets/MQTT-IoT/pcap_files/
├── normal.pcap            # 184 MB — benign MQTT-IoT traffic
├── mqtt_bruteforce.pcap   # 865 MB — MQTT brute-force attack
├── scan_A.pcap            #  16 MB — aggressive port scan
├── scan_sU.pcap           #  40 MB — UDP scan
├── sparta.pcap            # 3.2 GB — SPARTA recon
└── poc_combined.pcap      # 220 MB — locally generated (see below)
```

## Source

`normal`, `mqtt_bruteforce`, `scan_A`, `scan_sU`, `sparta` come from the public
**MQTT-IoT-IDS2020** dataset (Hindy et al.):

- IEEE DataPort: https://ieee-dataport.org/open-access/mqtt-iot-ids2020-mqtt-internet-things-intrusion-detection-dataset
- Download the "PCAP files" bundle and copy the six captures above into
  `datasets/MQTT-IoT/pcap_files/`. File names may differ in the upstream archive —
  rename to match the layout above.

## `poc_combined.pcap` (locally generated)

`poc_combined.pcap` is **not** part of the upstream dataset. It is a combined
proof-of-concept capture used by `scripts/train_mqtt_xgboost.py` /
`scripts/poc_host_ids.py`. Regenerate it from the upstream pcaps with those scripts
(see their headers for the exact merge/label procedure) if you need it; it is not
required to reproduce the ablation sweep.

## Verify integrity

```bash
cd datasets/MQTT-IoT/pcap_files
sha256sum -c SHA256SUMS
```

All six lines must report `OK`. A mismatch means the wrong file/version — re-download
or regenerate before running any experiment, otherwise results will not match the thesis.
