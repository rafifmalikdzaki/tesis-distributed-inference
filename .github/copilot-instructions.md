# Copilot Instructions for tesis-research

This is a research monorepo for network flow monitoring and high-performance packet processing. It implements an end-to-end IDS pipeline: RustiFlow (packet capture) → modular_inference (ML classification) → results database.

**Phase 1 Complete:** Unified CI/CD, error handling framework, and logging standards are now in place across all components.

---

## Quick Start

**First time here?** Read in order:
1. [START_HERE.md](../../START_HERE.md) - 5-minute run paths and canonical docs
2. [RESEARCH_SYSTEM_SUMMARY.md](../../RESEARCH_SYSTEM_SUMMARY.md) - Architecture and component boundaries
3. [BUILD.md](../../BUILD.md) - Prerequisites and troubleshooting

**Just need to run tests/build?** Jump to [Building & Testing](#building--testing).

---

## Project Structure

| Component | Language | Purpose | Status |
|-----------|----------|---------|--------|
| **RustiFlow/** | Rust/eBPF | Packet capture + bidirectional flow extraction (recommended) | ✅ Active |
| **modular_inference/** | Python | 6-phase ML pipeline for flow classification | ✅ Active |
| **sec-testbed/** | Python/Docker | Attack simulation and inference testing environments | ✅ Active |
| **CBR_Research/** | Python/ML | Model training and experiment tracking (MLflow) | ✅ Active |
| **argus-tesis/** | C | Argus 5.0.3 flow sensor/server (reference implementation) | 📚 Reference |
| **ids-tesis/** | Python/XDP | XDP-based flow distribution (reference) | 📚 Reference |
| **katran-tesis/** | C++/BPF | XDP Layer 4 load balancer (reference) | 📚 Reference |
| **fastclick-tesis/** | C++ | FastClick packet processing (reference) | 📚 Reference |

---

## Building & Testing

For comprehensive build instructions, prerequisites, and troubleshooting, see **`BUILD.md`** in the root directory.

### Pre-commit validation

```bash
# Full lint, build, and test suite
make build
make test
make lint
```

### Individual Commands

```bash
make build         # Build all buildable components (RustiFlow + Python syntax check)
make test          # Run all tests (RustiFlow + Python)
make lint          # Lint all components (RustiFlow clippy + Python linters)
make clean         # Remove build artifacts
make distclean      # Deep clean (removes Cargo.lock, target/)
```

### RustiFlow (Recommended)

**Location:** `RustiFlow/`

**Build:**
```bash
cd RustiFlow/
cargo build --release
# eBPF programs are built automatically as part of this
```

**Run (offline PCAP analysis):**
```bash
cargo run --release -- pcap /path/to/file.pcap cic -o json --export-path flows.jsonl
```

**Run (real-time traffic capture):**
```bash
sudo RUST_LOG=info cargo xtask run -- realtime eth0 cic
```

**Run tests:**
```bash
cargo test --lib                          # Run all tests
cargo test --lib test_flow_table          # Run specific test
RUST_LOG=debug cargo test --lib -- --nocapture  # With logging
```

**Feature sets available:**
- `basic` - 5-tuple + packet counts (fastest)
- `cic` - 83 features for IDS detection (recommended for training)
- `rustiflow` - 120 comprehensive features
- `nfstream` - 69 nfstream-compatible features

**RustiFlow notes:**
- Real-time capture requires **root privileges** and Linux kernel with eBPF support
- eBPF compilation requires Rust **nightly** (automatic via xtask)
- Docker must be native Linux (not Docker Desktop) for `--network host`
- Adjust timeouts: `--active-timeout 3600 --idle-timeout 120`

### Modular Inference Pipeline (Python)

**Location:** `modular_inference/`

**Setup:**
```bash
cd modular_inference
pip install -e .
```

**Run (offline flows from file):**
```bash
python3 -m modular_inference examples/config_xgboost_only.yaml
```

**Run (real-time from RustiFlow ZMQ stream):**
```bash
# Terminal 1: Start RustiFlow capture
cd RustiFlow
sudo cargo xtask run -- realtime eth0 cic --output zmq

# Terminal 2: Start inference pipeline
cd ..
python3 -m modular_inference examples/config_xgboost_only.yaml
```

**Run tests:**
```bash
pytest modular_inference/tests/ -v            # All tests
pytest modular_inference/tests/test_pipeline.py -v   # Specific test
```

**Output:**
- `output/predictions.jsonl` - Stream of classified flows (JSON lines)
- `output/results.db` - SQLite database with aggregated metrics and latency stats

**Configuration:**
- Configs in `examples/` select which pipeline phases to use (ingestion, preprocessing, inference model, etc.)
- See [MODULAR_INFERENCE_USAGE.md](../../MODULAR_INFERENCE_USAGE.md) for full API

---

## Error Handling & Recovery

**All components must follow the unified error handling framework. See [`docs/ERROR_HANDLING.md`](../../docs/ERROR_HANDLING.md) for complete details.**

### Quick Reference by Language

**Rust** - Use `Result<T>` with error propagation:
```rust
fn load_config(path: &str) -> Result<Config> {
    let content = std::fs::read_to_string(path)?;
    Ok(serde_json::from_str(&content)?)
}
```

**C** - Use explicit status codes with goto cleanup pattern:
```c
int load_config(const char *path, config_t *out) {
    if (!path || !out) return ARG_EINVAL;
    FILE *f = fopen(path, "r");
    if (!f) return ARG_ENODEV;
    // ... process ...
    fclose(f);
    return ARG_OK;
}
```

**Python** - Use custom exceptions and context managers:
```python
try:
    with open_pcap(filename) as pcap:
        process_packets(pcap)
except ConfigError as e:
    logging.error(f"Invalid config: {e}")
    return False
```

### Logging Standards

Log levels follow a consistent pattern across the monorepo:

- **ERROR**: Operation failed and needs immediate handling
- **WARN**: Operation succeeded but with degradation or potential issues
- **INFO**: Significant state changes (startup, major transitions)
- **DEBUG**: Detailed operational flow for debugging (enable with `RUST_LOG=debug`)

**Critical rule:** Log only at error boundaries, not at every function layer. This prevents log spam and makes error messages actionable.

**Enable logging for RustiFlow:**
```bash
RUST_LOG=info cargo xtask run -- realtime eth0 cic
RUST_LOG=debug cargo xtask run -- pcap traffic.pcap basic
```

---

## High-Level Architecture

### System Overview

The research system connects three main processing pipelines:

```
Real-time/Offline Traffic → RustiFlow (eBPF) → Flow Features → Python ML Pipeline → Predictions
                                                                                    ↓
                                                                            output/results.db
```

**Component boundaries:**
- **RustiFlow** (Rust/eBPF): Packet capture, flow extraction, feature engineering
- **modular_inference** (Python): ML classification, metrics aggregation, result logging
- **sec-testbed** (Python/Docker): Security testing environments and isolated network harnesses

### Argus Flow Monitoring Pipeline (Reference)

For legacy reference contexts, Argus follows:

```
Network Packets → Packet Capture → Protocol Parsing → Flow Modeling → Output Distribution
```

Core components:
- **ArgusModeler** - Hash table-based flow tracking with O(1) lookup
- **ArgusSource** - Packet capture framework
- **ArgusOutput** - Flow record distribution to clients
- Flow records use TLV (Type-Length-Value) structure for extensibility

### XDP/eBPF Processing Chain

Multiple eBPF-based packet processing strategies available:

1. **RustiFlow** - Modern Aya-based eBPF with feature extraction (recommended)
2. **Katran** - XDP Layer 4 load balancer using Maglev consistent hashing
3. **XDP Soft RSS** - 5-tuple hashing for flow distribution to multiple Argus instances

### RustiFlow Architecture Details

**Real-time pipeline:**
```
Network Interface (eBPF via Aya) → Flow Table (DashMap) → Feature Extraction → Output (CSV/ZMQ/Console)
```

**Offline pipeline:**
```
PCAP File → Offline Reader → Flow Table → Feature Extraction → Output (CSV/JSON/Console)
```

**Feature sets available:**
- `basic` - Core flow fields (5-tuple, duration, byte/packet counts)
- `cic` - CIC intrusion detection (83 features, suitable for IDS training)
- `cidds` - CIDDS dataset format (10 features)
- `nfstream` - nfstream-compatible (69 features)
- `rustiflow` - Extended set (120 features, most comprehensive)
- `custom` - User-implementable feature set

**Flow table management:**
- Default active timeout: 3600s
- Default idle timeout: 120s
- Configurable via CLI flags
- Early export interval for open flows

## Key Conventions

### Feature Sets

All feature sets are swappable via CLI or configuration:
- `basic` - Core flow fields (5-tuple, duration, byte/packet counts) - fastest
- `cic` - CIC intrusion detection (83 features) - recommended for IDS training
- `cidds` - CIDDS dataset format (10 features)
- `nfstream` - nfstream-compatible (69 features)
- `rustiflow` - Extended set (120 features) - most comprehensive
- `custom` - User-implementable feature set

### Pipeline Phases (modular_inference)

All major phases are plug-in style and selected in YAML configuration:
1. **Ingester** - Reads from ZMQ stream or JSONL files
2. **Preprocessor** - Feature validation and normalization (Z-score, MinMax)
3. **Reasoning** - Optional CBR/rule-based pre-filtering
4. **Inference Model** - ML classifier (XGBoost, Random Forest, etc.)
5. **Postprocessor** - Confidence threshold filtering, ensemble logic
6. **Logger** - Writes to predictions.jsonl and results.db

See [MODULAR_INFERENCE_USAGE.md](../../MODULAR_INFERENCE_USAGE.md) for full configuration options.

### Output Schemas

**predictions.jsonl** - One JSON object per line:
```json
{
  "flow_id": "hash-of-5tuple",
  "timestamp": "2026-04-24T16:54:48Z",
  "src_ip": "192.168.1.100",
  "dst_ip": "10.0.0.1",
  "features": {...83 features for cic set...},
  "prediction": "benign",
  "confidence": 0.98,
  "total_latency_ms": 1.23
}
```

**results.db** - SQLite with tables: predictions, metrics, configurations
```sql
SELECT COUNT(*), ROUND(AVG(total_latency_ms), 2) FROM predictions WHERE confidence > 0.9;
SELECT COUNT(*) FROM predictions WHERE prediction = 'attack';
```

---

## Issue Tracking & Session Workflow

This project uses **bd** (beads) for issue tracking:

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --status in_progress  # Claim work
bd close <id>         # Complete work
bd sync               # Sync with git before ending session
```

**Session completion checklist:**
1. File issues for remaining work
2. Run quality gates: `make test && make lint`
3. Update issue statuses (close done, update in-progress)
4. Run `bd sync` and `git push` (mandatory before leaving)

---

## Prerequisites by Component

### RustiFlow (minimum)
- Rust stable + nightly with rust-src component
- libpcap-dev (system library)
- bpf-linker: `cargo install bpf-linker`
- Linux kernel 5.8+ with eBPF support
- Root privileges for real-time capture

### modular_inference (minimum)
- Python 3.10+
- scipy, numpy, scikit-learn, xgboost
- PyYAML for config loading
- Optional: zmq for real-time IPC

### sec-testbed (minimum)
- Docker + docker-compose
- Network namespace support (Linux)

---

## Reference: Alternative Architectures

These are reference implementations kept in the repo for context:

**Argus Flow Monitoring (C, legacy):**
- Hash table-based flow tracking (O(1) lookup)
- Packet capture framework
- TLV (Type-Length-Value) extensible records
- Location: `argus-tesis/`, `argus-clients-tesis/`

**XDP/eBPF Alternatives:**
- **Katran** - Facebook's XDP Layer 4 load balancer (Maglev hashing)
- **XDP Soft RSS** - 5-tuple hashing for flow distribution

---

## Common Usage Patterns

### One-off: Offline PCAP analysis
```bash
cd RustiFlow
cargo run --release -- pcap /path/to/traffic.pcap cic -o json --export-path flows.jsonl

cd ..
python3 -m modular_inference examples/config_xgboost_only.yaml

sqlite3 output/results.db "SELECT COUNT(*), ROUND(AVG(total_latency_ms),2) FROM predictions;"
```

### Real-time: Live traffic capture + classification
```bash
# Terminal 1
cd RustiFlow
sudo cargo xtask run -- realtime eth0 cic --output zmq

# Terminal 2
cd modular_inference
python3 -m modular_inference examples/config_xgboost_only.yaml

# Terminal 3 (monitor)
sqlite3 ../output/results.db "SELECT * FROM predictions ORDER BY timestamp DESC LIMIT 5;"
```

### sec-testbed: Attack simulation + inference
```bash
cd sec-testbed
cp .env.inference.template .env
docker compose up -d switch attacker victim monitor rustiflow-inference

# Monitor results
docker logs -f sec_inference --tail=100
tail -20 data/inference_results/predictions.jsonl
```

---

## Important Constraints

- **RustiFlow real-time:** Requires root privileges and Linux (not macOS/Windows)
- **eBPF compilation:** Requires Rust nightly (automatic via xtask)
- **Docker:** Must use native Linux Docker, not Docker Desktop, for `--network host`
- **Flow timeouts:** Default 3600s active / 120s idle (configurable)
- **Latency:** Per-flow classification typically <5ms (model-dependent)
---

## IDS Inference Pipeline (sec-testbed)

### Overview

The integrated RustiFlow + modular_inference service captures live traffic from the sec-testbed attack simulation and performs real-time intrusion detection classification.

**Components:**
- **RustiFlow** (Rust/eBPF) - Captures packets from OVS bridge, extracts flow features
- **modular_inference** (Python) - Classifies flows using ML models, outputs predictions and alerts

### Quick Start

1. **Copy and customize configuration:**
   ```bash
   cd sec-testbed
   cp .env.inference.template .env
   # Edit .env as needed (optional - defaults work for most cases)
   ```

2. **Start the testbed with inference:**
   ```bash
   docker compose up -d switch attacker victim monitor rustiflow-inference
   ```

3. **Monitor inference in real-time:**
   ```bash
   docker logs -f sec_inference --tail=100
   ```

4. **Check results:**
   ```bash
   # Predictions
   tail -20 sec-testbed/data/inference_results/predictions.jsonl
   
   # Alerts
   tail -20 sec-testbed/data/inference_alerts/alerts.jsonl
   
   # Database
   sqlite3 sec-testbed/data/inference_results/results.db "SELECT COUNT(*) FROM predictions;"
   ```

### Configuration

All behavior is controlled via environment variables. Edit `.env` in `sec-testbed/`:

**RustiFlow Settings:**
- `INFERENCE_IPC_MODE` - Communication mode: "zmq" (default), "socket", or "csv"
- `INFERENCE_FEATURE_SET` - Features: "cic" (default), "basic", or "rustiflow"
- `INFERENCE_ACTIVE_TIMEOUT` - Max flow duration (default: 3600s)
- `INFERENCE_IDLE_TIMEOUT` - Max inactivity (default: 120s)
- `INFERENCE_THREADS` - Processing threads (default: 4)

**Classifier Settings:**
- `INFERENCE_MODEL_PATH` - Path to ML model file (mounted in /data/models/)
- `LOG_LEVEL` - Logging verbosity: "DEBUG", "INFO", "WARNING", "ERROR"

### IPC Modes

**ZMQ (default)** - Scalable TCP-based publisher-subscriber:
```
RustiFlow → ZMQ PUB:tcp://127.0.0.1:5555 → Python SUB
Best for: High throughput, potential distributed use
```

**Socket** - Unix domain socket for local-only IPC (faster):
```
RustiFlow → Unix:/shared/rustiflow.sock → Python
Best for: Single-machine deployment, lower latency
```

**CSV** - File-based, poll-based consumption:
```
RustiFlow → /shared/flows.csv → Python (polls every second)
Best for: Offline analysis, debugging, integration with other tools
```

### Output Files

Predictions and alerts are written to `sec-testbed/data/inference_results/`:

**predictions.jsonl** - Stream of all classified flows:
```json
{"flow_id": "4-tuple-hash", "timestamp": "2026-04-24T16:54:48Z", "features": {...}, "prediction": "benign", "confidence": 0.98}
```

**alerts.jsonl** - Flagged anomalies only:
```json
{"timestamp": "2026-04-24T16:54:50Z", "flow_id": "...", "alert_type": "dos_detected", "severity": "high"}
```

**results.db** - SQLite database with aggregated results:
```sql
-- Query total attacks detected
SELECT alert_type, COUNT(*) FROM alerts WHERE severity IN ('high', 'critical') GROUP BY alert_type;

-- Query flows by classification
SELECT prediction, COUNT(*), AVG(confidence) FROM predictions GROUP BY prediction;
```

### Troubleshooting

**Service won't start:**
```bash
docker logs sec_inference --tail=50
# Check for: permission errors, interface not found, port already in use
```

**No predictions being generated:**
```bash
# Verify RustiFlow is capturing
docker exec sec_inference ps aux | grep rustiflow

# Check IPC health (if using ZMQ)
docker exec sec_inference bash -c "nc -zv 127.0.0.1 5555"

# Check Python logs
tail sec-testbed/data/inference_logs/python.log
```

**High CPU usage:**
- Reduce `INFERENCE_THREADS` in .env
- Switch to "basic" feature set (faster than "cic" or "rustiflow")
- Increase `INFERENCE_IDLE_TIMEOUT` to reduce flow expiration checks

### Advanced Usage

**Use a custom ML model:**
```bash
# Copy model to sec-testbed/data/models/
cp /path/to/model.pkl sec-testbed/data/models/

# Update .env
echo "INFERENCE_MODEL_PATH=/data/models/model.pkl" >> sec-testbed/.env

# Restart service
docker compose restart rustiflow-inference
```

**Analyze offline traffic:**
```bash
# Set IPC mode to CSV for offline-friendly output
INFERENCE_IPC_MODE=csv docker compose up -d rustiflow-inference

# Let it capture, then analyze with external tools
sqlite3 sec-testbed/data/inference_results/results.db "..."
```

**Debug with detailed logging:**
```bash
LOG_LEVEL=DEBUG docker compose up -d rustiflow-inference
docker logs -f sec_inference
```

### Architecture Deep Dive

See [`docs/superpowers/specs/2026-04-24-ids-inference-design.md`](../../docs/superpowers/specs/2026-04-24-ids-inference-design.md) for:
- Service component boundaries
- IPC protocol details
- Volume mount strategy
- Health check implementation
- Expected data schemas

---

## Documentation Reference

**Phase 1 documentation (see for detailed guidance):**

- **`BUILD.md`** - Comprehensive build instructions, prerequisites checklists, troubleshooting, performance tuning
- **`docs/ERROR_HANDLING.md`** - Unified error handling framework with examples in Rust, C, and Python
- **`RESEARCH_SYSTEM_SUMMARY.md`** - End-to-end data flow and component contracts
- **`MODULAR_INFERENCE_USAGE.md`** - Complete pipeline configuration reference
- **`QUICK_REFERENCE.md`** - Command and SQL query cheat sheet
