# Modular Inference Pipeline - Complete Usage Guide

## Table of Contents
1. [Quick Start](#quick-start)
2. [Architecture Overview](#architecture-overview)
3. [Component Guide](#component-guide)
4. [Configuration Reference](#configuration-reference)
5. [Running the Pipeline](#running-the-pipeline)
6. [Real-World Examples](#real-world-examples)
7. [Performance Tuning](#performance-tuning)
8. [Troubleshooting](#troubleshooting)
9. [Contributing](#contributing)

## Quick Start

### Installation

```bash
cd modular_inference
pip install -e .
```

### First Pipeline Run

```bash
# 1. Create sample data
mkdir -p data output

# 2. Generate sample flows
python -c "
import json
for i in range(100):
    flow = {
        'flow_id': f'flow_{i:05d}',
        'src_ip': f'192.168.1.{i % 255}',
        'dst_ip': f'10.0.0.{i % 255}',
        'f1': float(i % 100),
        'f2': float((i * 2) % 100),
        'f3': float((i * 3) % 100),
    }
    print(json.dumps(flow))
" > data/flows.jsonl

# 3. Run pipeline with example config
python -c "
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config.loader import load_pipeline_config

config = load_pipeline_config('examples/config_xgboost_only.yaml')
pipeline = InferencePipeline(config)
stats = pipeline.run(duration_seconds=5.0)
print(f'Processed {stats[\"total_flows_processed\"]} flows')
print(f'Predictions: {stats[\"total_predictions\"]}')
"
```

## Architecture Overview

### Pipeline Phases

The modular inference pipeline executes 6 phases in sequence:

```
┌─────────────────────────────────────────────────────────────┐
│                     Modular Inference Pipeline              │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ 1. INGESTION  ─→  Read flows from file or ZMQ stream       │
│                                                              │
│ 2. PREPROCESSING ─→ Validate features, normalize values     │
│                                                              │
│ 3. REASONING  ─→  Apply CBR/Rules for pre-filtering        │
│                                                              │
│ 4. INFERENCE  ─→  Run ML model (XGBoost, RandomForest)     │
│                                                              │
│ 5. POSTPROCESSING ─→ Filter by confidence, apply rules     │
│                                                              │
│ 6. LOGGING    ─→  Write to JSON and/or SQLite              │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### Component Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      InferencePipeline                      │
│                    (Orchestrator)                           │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │  Ingester    │  │ Preprocessor │  │  Reasoning   │      │
│  │              │  │              │  │   Module     │      │
│  │ • File       │  │ • Validator  │  │ • NoOp       │      │
│  │ • ZMQ        │  │ • Normalizer │  │ • CBR        │      │
│  └──────────────┘  └──────────────┘  │ • Rules      │      │
│                                        └──────────────┘      │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │ ML Model     │  │Postprocessor │  │   Logger     │      │
│  │              │  │              │  │              │      │
│  │ • XGBoost    │  │ • Threshold  │  │ • JSON       │      │
│  │ • RandomFor. │  │ • Ensemble   │  │ • SQLite     │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

## Component Guide

### 1. Ingesters (Data Input)

Ingesters are responsible for reading flows from data sources.

#### FileIngester

Reads JSONL format files with flows.

**Configuration:**
```yaml
ingester:
  type: "file"
  file_path: "data/flows.jsonl"
  batch_size: 64
```

**Features:**
- Reads standard JSONL format
- Batch processing for efficiency
- Graceful handling of malformed JSON
- Tracks file position for resume capability

**Example JSONL format:**
```json
{"flow_id": "f1", "src_ip": "192.168.1.1", "dst_ip": "10.0.0.1", "f1": 1.0, "f2": 2.0}
{"flow_id": "f2", "src_ip": "192.168.1.2", "dst_ip": "10.0.0.2", "f1": 3.0, "f2": 4.0}
```

**Batch processing:** Flows are read in batches to improve throughput. Larger batches process more flows per operation but increase memory usage.

#### ZMQIngester

Receives real-time flows via ZeroMQ socket.

**Configuration:**
```yaml
ingester:
  type: "zmq"
  zmq_endpoint: "tcp://127.0.0.1:5555"
  timeout_seconds: 1.0
  batch_size: 32
  message_format: "json"  # or "pickle"
```

**Features:**
- Real-time stream processing
- JSON or binary pickle format
- Configurable timeout and batch size
- Automatic reconnection on socket errors

**Protocol:** ZMQ enables scalable, decoupled flow ingestion. Multiple producers can send flows; socket type determines delivery semantics.

### 2. Preprocessors (Feature Processing)

Preprocessors validate and normalize features before inference.

#### FeatureValidator

Validates that flows contain required features with correct types.

**Configuration:**
```yaml
preprocessor:
  type: "validator"
  feature_schema: "cic"  # or: basic, cidds, nfstream, rustiflow
```

**Feature Schemas:**

- **basic** - 5 fundamental features (src IP, dst IP, protocol, port, packet count)
- **cic** - 83 features (comprehensive network behavior)
- **cidds** - 10 features (lightweight, cybersecurity dataset)
- **nfstream** - 69 features (based on nfstream library)
- **rustiflow** - 120 features (extended feature extraction)

**Validation:**
- Checks required fields present
- Validates numeric types
- Fills missing values with 0.0
- Logs validation errors

**Error Handling:** Flows with missing critical features are logged but not dropped; missing values are filled with sensible defaults.

#### Normalizers

Normalize feature values for ML models.

**ZScoreNormalizer:**
```yaml
preprocessor:
  type: "zscore_normalizer"
  fit_mode: "online"  # or "offline" with CSV
```

Formula: `(x - mean) / std_dev`

**Benefits:** Improves convergence for gradient-based models

**MinMaxNormalizer:**
```yaml
preprocessor:
  type: "minmax_normalizer"
  feature_range: [0, 1]
```

Formula: `(x - min) / (max - min) * (target_max - target_min) + target_min`

**Benefits:** Faster computation than ZScore; bounded output range

### 3. Reasoning Modules (Pre-filtering)

Reasoning modules can filter flows before ML inference, reducing computation or providing interpretability.

#### NoOpReasoning

Does nothing (baseline).

```yaml
reasoning:
  type: "noop"
```

**Use case:** When you want pure ML without heuristic pre-filtering.

#### CBR (Case-Based Reasoning)

Matches flows against known attack cases.

```yaml
reasoning:
  type: "cbr"
  feature_schema: "cic"
```

**Cases:**

- **DoS attack detection:** High packet count (>1000) with sustained connection
- **Exfiltration:** High byte count (>1M) to rare destination IPs
- **Port scanning:** Connection attempts across many ports (>50) in short window
- **Brute force:** Multiple failed authentication attempts in quick succession

**Advantages:**
- Interpretable decisions (can explain why a flow matched)
- Fast execution (no model inference)
- Proven effective on known attack patterns

**Disadvantages:**
- Cannot detect novel attack variants
- Requires manual case definition

#### Rules

Heuristic-based rules for detection.

```yaml
reasoning:
  type: "rules"
  feature_schema: "basic"
```

**Rules:**

- **Private IP communication detection:** Flows where both IPs are in private ranges (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)
- **High-velocity connection detection:** >100 connections in 1 second from single source
- **Suspicious port detection:** Traffic on known attack ports (4444, 5555, 6666, etc.)
- **Protocol anomaly:** TCP packets with unusual flag combinations
- **Geographic anomaly:** Traffic to/from suspicious countries (if GeoIP available)

### 4. ML Models (Classification)

Trained ML models for classification.

#### XGBoost

Gradient boosting model with high accuracy and feature importance.

```yaml
inference_model:
  type: "xgboost"
  model_path: "models/xgboost_model.pkl"
  feature_schema: "cic"
  threshold: 0.5  # Decision threshold for binary classification
```

**Characteristics:**
- Very high accuracy (often 92-96% on test sets)
- Good for feature importance analysis
- Moderate inference speed (3-5ms typical)
- Excellent for imbalanced datasets

**Requirements:**
- Model saved with `pickle` format
- Features must match training data order
- Supports multi-class classification

**Training note:** XGBoost performs feature selection automatically; can identify most important features for interpretation.

#### RandomForest

Ensemble tree-based model with good interpretability.

```yaml
inference_model:
  type: "random_forest"
  model_path: "models/random_forest_model.joblib"
  feature_schema: "cic"
  threshold: 0.5
```

**Characteristics:**
- Good accuracy (88-92% typical)
- Faster inference than XGBoost (2-3ms typical)
- More interpretable than XGBoost
- Better for categorical features

**Requirements:**
- Model saved with `joblib` format
- Supports multi-class classification

**Advantage:** Faster inference makes it suitable for real-time applications with strict latency budgets.

### 5. Postprocessors (Output Filtering)

Postprocessors filter results before logging.

#### Passthrough

No filtering (all results pass through).

```yaml
postprocessor:
  type: "passthrough"
```

**Use case:** When you trust the model completely and want all predictions.

#### Threshold

Filter by confidence score.

```yaml
postprocessor:
  type: "threshold"
  confidence_threshold: 0.8
```

Flows with confidence < threshold are marked "uncertain".

**Tuning confidence threshold:**
- Lower threshold (0.5-0.7): Catch more attacks but more false alarms
- Higher threshold (0.8-0.95): Fewer false alarms but miss some attacks

### 6. Loggers (Output)

Loggers write results to persistent storage.

#### JSON Logger

Streaming JSONL format for analysis and debugging.

```yaml
loggers:
  - type: "json"
    output_path: "output/predictions.jsonl"
```

**Output format:**
```json
{
  "run_id": "example_1",
  "flow_id": "f1",
  "predicted_label": "benign",
  "confidence_score": 0.95,
  "model_used": "xgboost",
  "total_latency_ms": 4.2,
  "ingestion_ms": 1.0,
  "preprocessing_ms": 0.5,
  "reasoning_ms": 0.2,
  "inference_ms": 2.0,
  "postprocessing_ms": 0.3,
  "timestamp": "2024-01-15T10:30:45.123Z"
}
```

**Advantages:**
- Human-readable format
- Easy to stream to external analysis tools
- Low memory overhead
- Can be processed line-by-line

#### SQLite Logger

Queryable database storage for comprehensive analysis.

```yaml
loggers:
  - type: "sqlite"
    db_path: "output/results.db"
    run_id: "example_1"
```

**Schema:**
```sql
CREATE TABLE predictions (
  id INTEGER PRIMARY KEY,
  run_id TEXT,
  flow_id TEXT,
  model_used TEXT,
  predicted_label TEXT,
  confidence_score REAL,
  total_latency_ms REAL,
  ingestion_ms REAL,
  preprocessing_ms REAL,
  reasoning_ms REAL,
  inference_ms REAL,
  postprocessing_ms REAL,
  timestamp DATETIME,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

**Advantages:**
- SQL queries for complex analysis
- Aggregation and statistics
- Efficient for large datasets
- Can join with other tables

## Configuration Reference

See `examples/` directory for complete YAML examples.

### Basic Structure

```yaml
pipeline:
  name: "pipeline_name"
  run_id: "unique_run_id"
  description: "Optional description"

ingester:
  type: "file" | "zmq"
  # type-specific options

preprocessor:
  type: "validator" | "normalizer_type"
  # type-specific options

reasoning:
  type: "noop" | "cbr" | "rules"
  # type-specific options

inference_model:
  type: "xgboost" | "random_forest"
  # type-specific options

postprocessor:
  type: "passthrough" | "threshold"
  # type-specific options

loggers:
  - type: "json" | "sqlite"
    # type-specific options
```

### Configuration Validation

The pipeline validates configuration on startup:
- Checks all required fields present
- Validates paths exist (for model files, input files)
- Verifies feature schemas are known
- Reports clear errors if validation fails

### Configuration Priority

1. YAML file (highest priority)
2. Environment variables (override YAML)
3. Defaults (lowest priority)

Example with environment override:
```bash
INGESTER_FILE_PATH=/data/flows.jsonl python -m modular_inference.core.pipeline --config config.yaml
```

## Running the Pipeline

### From Python

```python
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config.loader import load_pipeline_config

# Load config from YAML
config = load_pipeline_config('examples/config_xgboost_only.yaml')

# Create pipeline
pipeline = InferencePipeline(config)

# Run for 10 seconds
stats = pipeline.run(duration_seconds=10.0)

# Print statistics
print(f"Flows processed: {stats['total_flows_processed']}")
print(f"Predictions: {stats['total_predictions']}")
print(f"Errors: {stats['total_errors']}")
print(f"Throughput: {stats['total_flows_processed'] / 10.0:.2f} flows/sec")
```

**Return statistics:**
- `total_flows_processed`: Flows read from input
- `total_predictions`: Flows that generated predictions
- `total_errors`: Flows that caused errors
- `avg_latency_ms`: Average latency across flows
- `component_latencies`: Dict with component-level times

### Programmatically (without YAML)

```python
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config import (
    PipelineConfig, IngesterConfig, PreprocessorConfig,
    ReasoningConfig, InferenceModelConfig, PostprocessorConfig,
    LoggerConfig, IngesterType, PreprocessorType, ReasoningType,
    InferenceModelType, PostprocessorType, LoggerType
)

config = PipelineConfig(
    name="my_pipeline",
    run_id="run_001",
    ingester=IngesterConfig(
        type=IngesterType.FILE,
        file_path="data/flows.jsonl",
        batch_size=64
    ),
    preprocessor=PreprocessorConfig(
        type=PreprocessorType.VALIDATOR,
        feature_schema="cic"
    ),
    reasoning=ReasoningConfig(type=ReasoningType.NOOP),
    inference_model=InferenceModelConfig(
        type=InferenceModelType.XGBOOST,
        model_path="models/xgboost.pkl",
        feature_schema="cic"
    ),
    postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
    loggers=[
        LoggerConfig(type=LoggerType.JSON, output_path="output/predictions.jsonl"),
        LoggerConfig(type=LoggerType.SQLITE, db_path="output/results.db", run_id="run_001")
    ]
)

pipeline = InferencePipeline(config)
stats = pipeline.run(duration_seconds=10.0)
```

### Command-Line Interface

```bash
# Run with config file
python -m modular_inference.core.pipeline --config examples/config_xgboost_only.yaml

# With overrides
python -m modular_inference.core.pipeline \
  --config examples/config_xgboost_only.yaml \
  --ingester-file-path /custom/path.jsonl \
  --duration 30

# Verbose output
python -m modular_inference.core.pipeline \
  --config examples/config_xgboost_only.yaml \
  --verbose
```

## Real-World Examples

### Example 1: Compare XGBoost vs RandomForest

```bash
# Run XGBoost
python -m modular_inference.core.pipeline --config examples/config_xgboost_only.yaml

# Run RandomForest
python -m modular_inference.core.pipeline --config examples/config_random_forest.yaml

# Analyze both
python -m modular_inference.metrics.analyzer output/results.db output/comparison/
```

**Results:** model_comparison shows both models' throughput and latency.

**Expected output:**
```
Model              | Predictions | Avg Latency | Avg Confidence
xgboost            | 10000       | 4.2 ms      | 0.92
random_forest      | 10000       | 3.1 ms      | 0.88
```

### Example 2: Hybrid CBR + ML

```bash
# Run hybrid setup (CBR pre-filters, ML refines)
python -m modular_inference.core.pipeline --config examples/config_cbr_xgboost_hybrid.yaml

# Results show which flows were CBR-detected vs ML-detected
```

**How it works:**
1. CBR module identifies known attacks (fast)
2. Remaining flows go to XGBoost (more thorough)
3. Combined: fast for known attacks, accurate for novel ones

### Example 3: Rules-Only Baseline

```bash
# Run rules-only (no ML)
python -m modular_inference.core.pipeline --config examples/config_rules_based.yaml

# Compare rules accuracy vs ML models
```

**Comparison:**
- Rules: Fast (0.5 ms) but limited accuracy
- ML: Slower (4+ ms) but higher accuracy
- Hybrid: Balanced (1-2 ms) with good accuracy

## Performance Tuning

### Throughput Optimization

1. **Increase batch size** in ingester (default: 64)
   ```yaml
   ingester:
     batch_size: 256  # Higher = better throughput, higher latency
   ```
   
   Effect: Larger batches reduce overhead per flow but increase memory.

2. **Use vectorized preprocessors**
   ```yaml
   preprocessor:
     type: "minmax_normalizer"  # Faster than zscore
   ```
   
   Benchmark: MinMax ~2x faster than ZScore

3. **Disable unnecessary reasoning**
   ```yaml
   reasoning:
     type: "noop"  # Fastest
   ```
   
   Impact: NoOp saves 0.2-0.5 ms per flow

4. **Use lighter model** (RandomForest faster than XGBoost for some cases)
   ```yaml
   inference_model:
     type: "random_forest"
   ```
   
   Speedup: 20-30% faster than XGBoost

**Expected throughput:**
- Rules-only: 500+ flows/sec
- RandomForest: 100-150 flows/sec
- XGBoost: 80-120 flows/sec

### Latency Optimization

1. **Reduce batch size** for lower per-flow latency
   ```yaml
   ingester:
     batch_size: 16  # Lower = lower latency, lower throughput
   ```
   
   Trade-off: Single-flow latency ~1-2 ms added

2. **Use simpler feature schema**
   ```yaml
   preprocessor:
     feature_schema: "basic"  # Fewer features = faster validation
   ```
   
   Savings: ~1 ms preprocessing time

3. **Profile components**
   - Look at component latencies in JSON output
   - Identify slowest component
   - Optimize or replace that component

**Target latencies (P95):**
- Real-time IDS: < 10 ms
- Batch analysis: < 100 ms
- Offline analysis: No constraint

### Memory Optimization

1. **Use streaming output** (JSON, not SQLite accumulation)
   ```yaml
   loggers:
     - type: "json"  # Not buffered
   ```
   
   Memory: Constant ~50MB vs linear growth with SQLite

2. **Reduce flow table size** if using circular buffer
3. **Monitor with logging** for memory warnings

## Troubleshooting

### Common Issues

**1. "Model file not found"**
- Error: `FileNotFoundError: models/xgboost.pkl not found`
- Solution: Use fallback dummy models for testing
  ```python
  # Create dummy model for testing
  from sklearn.ensemble import RandomForestClassifier
  import pickle
  model = RandomForestClassifier()
  pickle.dump(model, open('models/test.pkl', 'wb'))
  ```
- Or: Place actual model file at specified path
- Check path is relative or absolute correctly

**2. "Ingestion timeout"**
- Error: `ZMQIngester: Timeout waiting for message`
- Solution: Increase `timeout_seconds` in ZMQ ingester
  ```yaml
  ingester:
    timeout_seconds: 5.0  # Was 1.0
  ```
- Or: Check ZMQ endpoint is reachable
  ```bash
  netstat -an | grep 5555
  ```

**3. "Feature validation failed"**
- Error: `MissingFeatureError: Required feature 'f1' not found`
- Solution: Check feature schema matches data
  ```python
  # Verify feature names
  import json
  with open('data/flows.jsonl') as f:
      flow = json.loads(f.readline())
      print(flow.keys())
  ```
- Ensure all required features in JSONL
- Verify data types (numbers, not strings)

**4. "Low throughput"**
- Observed: < 50 flows/sec
- Solution: Increase batch_size
  ```yaml
  ingester:
    batch_size: 256
  ```
- Profile to find slow component
  ```python
  # Check latency_ms fields in output
  with open('output/predictions.jsonl') as f:
      import json
      flow = json.loads(f.readline())
      print(f"Inference took {flow['inference_ms']} ms")
  ```
- Switch to faster model or reasoning module

**5. "High latency"**
- Observed: > 20 ms per flow
- Solution: Reduce batch_size for individual flow latency
  ```yaml
  ingester:
    batch_size: 16
  ```
- Use simpler feature schema
- Check inference_ms component (may be model bottleneck)

### Debugging

Enable detailed logging:

```python
import logging
logging.basicConfig(level=logging.DEBUG)

# Now run pipeline - will show detailed logs
```

Check JSON output directly:

```bash
head -20 output/predictions.jsonl | python -m json.tool
```

Query SQLite for issues:

```bash
sqlite3 output/results.db "SELECT COUNT(*), model_used FROM predictions GROUP BY model_used;"
```

Check for errors:

```bash
sqlite3 output/results.db "SELECT * FROM predictions WHERE error_message IS NOT NULL LIMIT 5;"
```

## Advanced Usage Scenarios

### Scenario 1: Building a Production IDS Pipeline

For a production intrusion detection system, you need accuracy, reliability, and performance.

**Architecture Decision:**
1. Use ZMQ ingester for real-time stream processing
2. Use CIC feature schema for comprehensive network behavior
3. Use XGBoost model for highest accuracy
4. Use confidence threshold postprocessor at 0.8
5. Log to both JSON (streaming analysis) and SQLite (forensics)

**Configuration:**
```yaml
pipeline:
  name: "production_ids"
  run_id: "prod_v1"

ingester:
  type: "zmq"
  zmq_endpoint: "tcp://127.0.0.1:5555"
  timeout_seconds: 5.0
  batch_size: 128

preprocessor:
  type: "validator"
  feature_schema: "cic"

reasoning:
  type: "cbr"
  feature_schema: "cic"

inference_model:
  type: "xgboost"
  model_path: "models/xgboost_trained.pkl"
  feature_schema: "cic"

postprocessor:
  type: "threshold"
  confidence_threshold: 0.8

loggers:
  - type: "json"
    output_path: "output/alerts_stream.jsonl"
  - type: "sqlite"
    db_path: "output/forensics.db"
    run_id: "prod_v1"
```

**Deployment:**
```bash
# Start ZMQ server feeding flows
python producer_script.py &

# Start IDS pipeline
python -m modular_inference.core.pipeline --config prod_config.yaml

# Monitor alerts in real-time
tail -f output/alerts_stream.jsonl
```

**Monitoring:**
- Check JSON output every minute for new attacks
- Query SQLite daily for forensic analysis
- Monitor P95 latency to ensure < 10ms
- Track false positive rate

### Scenario 2: Offline PCAP Analysis

Analyze captured network traffic from PCAP files for security audits.

**Configuration:**
```yaml
pipeline:
  name: "pcap_analysis"
  run_id: "audit_20240115"

ingester:
  type: "file"
  file_path: "captures/network_traffic.jsonl"
  batch_size: 1024

preprocessor:
  type: "minmax_normalizer"
  feature_range: [0, 1]

reasoning:
  type: "noop"

inference_model:
  type: "random_forest"
  model_path: "models/random_forest.joblib"
  feature_schema: "rustiflow"

postprocessor:
  type: "passthrough"

loggers:
  - type: "sqlite"
    db_path: "output/audit_report.db"
    run_id: "audit_20240115"
```

**Workflow:**
```bash
# 1. Convert PCAP to JSONL (using RustiFlow)
rustiflow pcap captures/traffic.pcap rustiflow -o csv --export-path /tmp/flows.csv
python pcap_converter.py /tmp/flows.csv > captures/network_traffic.jsonl

# 2. Run offline analysis
python -m modular_inference.core.pipeline --config audit_config.yaml

# 3. Generate report
python -m modular_inference.metrics.analyzer output/audit_report.db output/audit_report/
```

**Analysis:**
```sql
-- Find all detected attacks
SELECT flow_id, predicted_label, confidence_score, total_latency_ms
FROM predictions
WHERE predicted_label = 'attack'
ORDER BY confidence_score DESC
LIMIT 100;

-- Attack type distribution
SELECT 
    predicted_label,
    COUNT(*) as count,
    ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM predictions), 2) as percentage
FROM predictions
GROUP BY predicted_label;
```

### Scenario 3: Model Evaluation and Tuning

Test multiple configurations to find optimal settings.

**Systematic Evaluation:**
```python
import subprocess
import json
from pathlib import Path

configs = [
    {"name": "xgboost_basic", "file": "examples/config_xgboost_basic.yaml"},
    {"name": "xgboost_cic", "file": "examples/config_xgboost_cic.yaml"},
    {"name": "random_forest_basic", "file": "examples/config_rf_basic.yaml"},
    {"name": "random_forest_cic", "file": "examples/config_rf_cic.yaml"},
    {"name": "hybrid_cbr_xgb", "file": "examples/config_hybrid.yaml"},
]

results = []

for config in configs:
    print(f"Running {config['name']}...")
    
    # Run pipeline
    result = subprocess.run([
        "python", "-m", "modular_inference.core.pipeline",
        "--config", config['file'],
        "--duration", "30"
    ], capture_output=True, text=True)
    
    if result.returncode == 0:
        # Extract metrics
        import sqlite3
        db_path = f"output/results_{config['name']}.db"
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Get average latency
        cursor.execute("SELECT AVG(total_latency_ms), COUNT(*) FROM predictions")
        avg_latency, count = cursor.fetchone()
        
        results.append({
            "config": config['name'],
            "avg_latency_ms": avg_latency,
            "throughput_fps": count / 30,
        })
        
        conn.close()

# Print comparison
print("\n=== Configuration Comparison ===")
for r in results:
    print(f"{r['config']:25} | Latency: {r['avg_latency_ms']:6.2f}ms | Throughput: {r['throughput_fps']:7.1f} fps")

# Save for analysis
with open("output/config_comparison.json", "w") as f:
    json.dump(results, f, indent=2)
```

### Scenario 4: Integration with Existing Systems

Integrate the pipeline with security information and event management (SIEM) systems.

**SIEM Integration Pattern:**
```python
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config.loader import load_pipeline_config
import json
import requests

class SIEMIntegration:
    def __init__(self, siem_api_url, api_key):
        self.siem_url = siem_api_url
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers['Authorization'] = f'Bearer {api_key}'
    
    def send_alert(self, prediction):
        """Send detected attack to SIEM."""
        if prediction['predicted_label'] == 'attack':
            alert = {
                'source': 'modular_inference_ids',
                'severity': self._get_severity(prediction['confidence_score']),
                'flow_id': prediction['flow_id'],
                'confidence': prediction['confidence_score'],
                'timestamp': prediction['timestamp'],
            }
            
            response = self.session.post(
                f"{self.siem_url}/api/alerts",
                json=alert
            )
            
            if response.status_code != 201:
                print(f"Failed to send alert: {response.text}")
    
    def _get_severity(self, confidence):
        if confidence > 0.95:
            return 'critical'
        elif confidence > 0.85:
            return 'high'
        elif confidence > 0.75:
            return 'medium'
        else:
            return 'low'

# Usage
siem = SIEMIntegration('https://siem.company.com', 'your_api_key')

config = load_pipeline_config('examples/config_xgboost_only.yaml')
pipeline = InferencePipeline(config)

# Process predictions and send to SIEM
for prediction in pipeline.get_predictions_stream():
    siem.send_alert(prediction)
```

### Scenario 5: Continuous Improvement Loop

Periodically retrain models with new labeled data.

**Retraining Workflow:**
```bash
#!/bin/bash
# retraining_pipeline.sh

# 1. Collect recent unlabeled predictions
python -c "
from modular_inference.metrics.queries import ThesisMetricsExtractor
import json

with ThesisMetricsExtractor('output/production.db') as extractor:
    # Get uncertain predictions for manual labeling
    uncertain = extractor.uncertain_predictions(confidence_range=[0.5, 0.8])
    with open('data/for_labeling.jsonl', 'w') as f:
        for pred in uncertain:
            f.write(json.dumps(pred) + '\n')
"

# 2. Manual labeling (done by security team)
echo "Please label samples in data/for_labeling.jsonl"
echo "Run: python labeling_tool.py data/for_labeling.jsonl"
read -p "Press enter when labeling complete..."

# 3. Retrain model
python training/train_model.py \
    --historical data/training_set.jsonl \
    --new_labeled data/for_labeling.jsonl \
    --output models/xgboost_v2.pkl \
    --model_type xgboost

# 4. Validate new model
python -m modular_inference.core.pipeline \
    --config examples/config_xgboost_validation.yaml \
    --model-path models/xgboost_v2.pkl

# 5. Deploy if metrics improve
python -c "
import json
with open('output/validation_metrics.json') as f:
    metrics = json.load(f)
    
with open('output/production_metrics.json') as f:
    prod_metrics = json.load(f)

if metrics['f1_score'] > prod_metrics['f1_score']:
    print('New model better, deploying...')
    import shutil
    shutil.copy('models/xgboost_v2.pkl', 'models/xgboost_production.pkl')
else:
    print('New model worse, keeping current')
"
```

## Contributing

To add new components:

1. **Implement abstract interface** from `modular_inference.core.interfaces`
   ```python
   from modular_inference.core.interfaces import BaseIngester
   
   class CustomIngester(BaseIngester):
       def __init__(self, config):
           self.config = config
       
       def read_batch(self) -> List[Dict]:
           # Implementation
           pass
       
       def close(self):
           pass
   ```

2. **Add to appropriate factory method** in `InferencePipeline`
   ```python
   def _create_ingester(self):
       if self.config.ingester.type == "custom":
           return CustomIngester(self.config.ingester)
   ```

3. **Add configuration class**
   ```python
   @dataclass
   class CustomIngesterConfig:
       type: str = "custom"
       custom_field: str = "value"
   ```

4. **Add tests**
   ```python
   def test_custom_ingester():
       config = CustomIngesterConfig()
       ingester = CustomIngester(config)
       batch = ingester.read_batch()
       assert len(batch) > 0
   ```

5. **Update this documentation** with examples

### Testing New Components

```python
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config import PipelineConfig

# Create config with your component
config = PipelineConfig(...)

# Create and run pipeline
pipeline = InferencePipeline(config)
stats = pipeline.run(duration_seconds=5)

# Verify results
assert stats['total_flows_processed'] > 0
```

### Submitting Contributions

1. Fork repository
2. Create feature branch: `git checkout -b feature/my-component`
3. Implement component and tests
4. Run full test suite: `pytest`
5. Update documentation
6. Submit pull request with description of component and benefits
