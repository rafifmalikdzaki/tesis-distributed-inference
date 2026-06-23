# Research System Summary

## Purpose

Canonical doc for the high-level architecture of the RustiFlow + modular inference thesis stack.

## When to Read

Read when you need system boundaries, data flow, or component contracts before implementation or experiments.

## Related Docs

- Entry path: [START_HERE.md](START_HERE.md)
- Commands and checks: [QUICK_REFERENCE.md](QUICK_REFERENCE.md)
- Visual flow: [SYSTEM_FLOW_DIAGRAM.md](SYSTEM_FLOW_DIAGRAM.md)

## System Purpose

Convert network traffic into flow-level IDS predictions with measurable performance/accuracy metrics for thesis analysis.

## End-to-End Flow

```text
Network packets
  -> RustiFlow capture + flow feature extraction
  -> transport (ZMQ for realtime, JSONL for offline)
  -> modular inference pipeline (6 phases)
  -> outputs: predictions.jsonl + results.db
  -> thesis analysis via SQL/metrics CLI
```

## Layered Architecture (Canonical)

1. **Capture layer (RustiFlow)**
   - Builds bidirectional flows from packets.
   - Exports feature vectors (commonly CIC feature set).

2. **Transport layer**
   - `zmq`: low-latency stream for realtime.
   - `file`: deterministic batch/offline processing.

3. **Inference layer (modular pipeline)**
   - Ingestion
   - Preprocessing
   - Reasoning (optional)
   - Inference model
   - Postprocessing
   - Logging

4. **Persistence layer**
   - `output/predictions.jsonl` for stream records.
   - `output/results.db` for queryable experiment analysis.

5. **Research layer**
   - Compute precision/recall/F1, latency distributions, throughput, and model trade-offs.

## Component Contract (what is swappable)

All major phases are plug-in style and selected in YAML:
- ingester
- preprocessor
- reasoning module
- inference model
- postprocessor
- logger

See full configuration and API details in [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md).

## Typical Operating Modes

### Realtime thesis mode
- RustiFlow realtime + ZMQ ingester.
- Best for operational latency/throughput studies.

### Offline reproducibility mode
- RustiFlow PCAP export + file ingester.
- Best for repeatable benchmark comparisons.

Run commands are centralized in [QUICK_REFERENCE.md](QUICK_REFERENCE.md).

## What to Read Next

- Hands-on execution and code map: [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md)
- Metrics and SQL catalog: [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md)
- Visual architecture: [SYSTEM_FLOW_DIAGRAM.md](SYSTEM_FLOW_DIAGRAM.md)

## Health Check Checklist

```bash
pytest modular_inference/tests/ -q
sqlite3 output/results.db "SELECT COUNT(*) FROM predictions;"
```
