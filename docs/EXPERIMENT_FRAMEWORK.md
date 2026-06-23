# Experiment Framework Guide

This guide explains how to design, configure, and run reproducible experiments with RustiFlow's experimentation framework.

## Overview

The experiment framework enables:
- **Reproducible Research** - YAML-based experiment templates with full parameter tracking
- **Parameter Sweeps** - Automatic generation of experiment variants from ranges/lists
- **Result Tracking** - Timestamped results with metrics and metadata
- **Baseline Comparison** - Compare new runs against previous baselines
- **Multi-Dataset Evaluation** - Run experiments across different data sources

## Quick Start

### 1. Create an Experiment Template

Create a YAML file (e.g., `my-experiment.yaml`):

```yaml
name: my-ids-experiment
version: "1.0"
description: "Test IDS accuracy with different feature sets"

research_focus: ids-accuracy

data_sources:
  - name: test-data
    path: /data/cicids2017.pcap
    format: PCAP
    description: "CICIDS2017 dataset"

feature_set: cic

parameters:
  timeout:
    min: 300
    max: 1800
    step: 300
  
  features:
    - basic
    - cic
    - rustiflow

output:
  format: CSV
  path: ./results/experiment_results.csv
  compression: gzip

baseline:
  name: "Previous Run"
  result_file: ./baselines/previous.csv
  metric: "detection_rate"
```

### 2. Load and Run Experiment

In Rust:

```rust
use rustiflow::experiment::{ExperimentEngine, ExperimentConfig};
use std::path::PathBuf;

let mut engine = ExperimentEngine::new(PathBuf::from("./work"))?;
engine.load_experiment(Path::new("my-experiment.yaml"))?;

// Generate all parameter combinations
let run_ids = engine.create_runs(0)?;
println!("Created {} runs", run_ids.len());

// Process pending runs
for run_id in engine.get_pending_runs() {
    // Execute experiment...
    let mut metrics = HashMap::new();
    metrics.insert("throughput".to_string(), 12345.5);
    
    engine.store_results(&run_id, metrics, output_path)?;
}
```

### 3. Analyze Results

Results are stored as timestamped records with:
- Run ID and configuration
- All parameters used
- Collected metrics
- Execution metadata

## Experiment Configuration

### Research Focus Categories

- **ids-accuracy** - IDS detection rates and false positives
- **performance** - Throughput, latency, CPU usage
- **feature-extraction** - Feature extraction speed/accuracy
- **load-resilience** - Behavior under increasing load
- **dataset-comparison** - Performance across different datasets

### Data Sources

Each experiment needs one or more data sources:

```yaml
data_sources:
  - name: descriptive-name
    path: /absolute/path/to/data.pcap
    format: PCAP | CSV | Parquet
    description: "What this data represents"
```

**Formats:**
- **PCAP** - Packet capture files (network traffic)
- **CSV** - Comma-separated values
- **Parquet** - Apache Parquet columnar format

All paths must exist and be accessible before running the experiment.

### Parameters

Three types of parameter specifications:

#### Fixed Values
```yaml
parameters:
  feature_set: cic
  timeout: 300
```

#### Numeric Ranges
```yaml
parameters:
  flow_timeout:
    min: 60
    max: 3600
    step: 300
```

Generates: 60, 360, 660, ... 3600

#### Discrete Options
```yaml
parameters:
  feature_set:
    - basic
    - cic
    - cidds
    - rustiflow
```

### Parameter Combinations

All parameters create a Cartesian product:

```yaml
parameters:
  timeout: [300, 600]              # 2 values
  feature_set: [basic, cic]        # 2 values
  export_interval: [1, 5]          # 2 values
```

Generates: 2 × 2 × 2 = **8 total runs**

### Output Formats

Supported output formats for results:

- **CSV** - Comma-separated values (recommended for analysis in Python/pandas)
- **JSON** - JavaScript Object Notation (nested structure support)
- **Parquet** - Columnar format (efficient storage and querying)
- **SQLite** - Relational database (complex queries and aggregation)

Optional compression: `gzip`, `snappy`, or `null`

### Baselines

Compare against previous results:

```yaml
baseline:
  name: "Previous Run (2024-04-15)"
  result_file: ./baselines/previous_results.csv
  metric: "throughput_pps"
```

The framework will:
1. Load baseline results
2. Compare new run metrics to baseline
3. Flag improvements/regressions

## Experiment Execution

### Creating Runs

```rust
// Load experiment config from YAML
engine.load_experiment(Path::new("experiment.yaml"))?;

// Generate all parameter combinations as individual runs
let run_ids = engine.create_runs(0)?;
println!("Generated {} runs", run_ids.len());
```

Each run has:
- Unique ID (experiment-name-run-N-timestamp)
- Copy of all parameters
- Start time
- Status (Pending → Running → Completed)

### Running Individual Runs

```rust
// Get next pending run
if let Some(run) = engine.get_pending_runs().first() {
    // Update status to Running
    engine.update_run_status(&run.id, RunStatus::Running)?;
    
    // Execute the experiment with run.parameters
    let results = execute_experiment(&run.config, &run.parameters)?;
    
    // Store results
    engine.store_results(&run.id, results.metrics, results.output_file)?;
}
```

### Result Storage

```rust
let mut metrics = HashMap::new();
metrics.insert("throughput_pps".to_string(), 1234567.89);
metrics.insert("latency_ms".to_string(), 0.45);
metrics.insert("packet_drop".to_string(), 0.001);

engine.store_results(
    "experiment-run-0-1718800000",
    metrics,
    PathBuf::from("./results/run_0.csv"),
)?;
```

Results include:
- All metrics as key-value pairs
- All parameters used (from run.parameters)
- Execution timestamp
- Output file path

## Run Status Lifecycle

```
Pending → Running → Completed
                 → Failed
                 → Cancelled
```

Status transitions:
- **Pending** - Initial state, waiting for execution
- **Running** - Actively processing
- **Completed** - Finished successfully, results stored
- **Failed** - Execution error (check logs)
- **Cancelled** - Manually stopped

## Common Patterns

### Single-Parameter Sweep

```yaml
parameters:
  feature_set:
    - basic
    - cic
    - cidds
    - nfstream
    - rustiflow
```

Creates 5 runs testing each feature set.

### Multi-Dataset Evaluation

```yaml
data_sources:
  - name: cicids2017
    path: /data/CICIDS2017.pcap
    format: PCAP
  
  - name: cidds-internal
    path: /data/CIDDS-Internal.pcap
    format: PCAP
  
  - name: test-benign
    path: /data/benign.pcap
    format: PCAP
```

Experiment runs on all three datasets. Each run gets the complete data_sources list.

### Load Testing

```yaml
parameters:
  load_factor:
    min: 1
    max: 10
    step: 1
  
  packets_per_second:
    - "1000"
    - "10000"
    - "100000"
  
  circuit_breaker_enabled:
    - "true"
    - "false"
```

Creates 2 × 3 × 2 = 12 runs testing different load scenarios.

### Grid Search

```yaml
parameters:
  timeout:
    min: 60
    max: 300
    step: 60
  
  idle_timeout:
    min: 5
    max: 30
    step: 5
  
  thread_count:
    - "1"
    - "2"
    - "4"
    - "8"
```

Creates 5 × 6 × 4 = 120 runs for hyperparameter optimization.

## Best Practices

### 1. Naming Conventions

- Use descriptive experiment names: `ids-accuracy-cicids2017-sweep`
- Include dataset version: `v1.0`, `v2024-04-15`
- Use lowercase with hyphens

```yaml
name: ids-accuracy-cicids2017-feature-sweep-v1.0
```

### 2. Documentation

- Always include a description
- Reference the research question being investigated
- Link to related experiments

```yaml
description: |
  Evaluates IDS detection accuracy across feature sets
  on CICIDS2017 dataset. Tests hypothesis that more
  features improve detection without excessive overhead.
  Related: performance-benchmark, load-resilience-test
```

### 3. Data Source Management

- Use absolute paths
- Verify data exists before running
- Include file checksums for reproducibility
- Version your datasets

```yaml
data_sources:
  - name: cicids2017-v1
    path: /data/CICIDS2017-v1/traffic.pcap
    format: PCAP
    description: "CICIDS2017 original version (SHA256: abc123...)"
```

### 4. Parameter Ranges

- Use reasonable step sizes (avoid thousands of runs)
- Test extremes and midpoints
- Consider computational budget

```yaml
# BAD: 101 * 201 = 20,301 runs!
timeout:
  min: 60
  max: 6000
  step: 60

# GOOD: 5 * 4 = 20 runs
timeout:
  min: 60
  max: 600
  step: 150
```

### 5. Baseline Tracking

- Save baselines to version control
- Include baseline version in metadata
- Document why baselines change

```yaml
baseline:
  name: "Rust 1.75 baseline on EC2 c5.2xlarge"
  result_file: ./baselines/rust_1_75_baseline.csv
  metric: "throughput_pps"
```

## Troubleshooting

### Invalid Experiment Configuration

```
Error: Experiment must have at least one data source
```

Check your YAML has `data_sources:` with at least one entry.

### Data Source Not Found

```
Error: Data source not found: /data/missing.pcap
```

Verify paths exist and are accessible:
```bash
ls -la /data/missing.pcap
```

### Too Many Generated Runs

```
Generated 5000+ runs!
```

Your parameters create too many combinations. Reduce ranges:
```yaml
# From: 101 * 200 = 20,200 runs
# To:
timeout:
  min: 60
  max: 300
  step: 60      # 5 values instead of 101
```

### Feature Set Not Found

```
Error: Feature set 'invalid-set' not found
```

Valid feature sets: `basic`, `cic`, `cidds`, `nfstream`, `rustiflow`, `custom`

## Integration with IDS Research

For IDS-RustiFlow experiments:

```yaml
name: ids-rustiflow-accuracy
research_focus: ids-accuracy

feature_set: cic  # Start with CIC, sweep in parameters

parameters:
  feature_set:
    - cic        # 83 features for IDS
    - rustiflow  # 120 extended features
  
  flow_timeout: 300
  idle_timeout: 120
```

The framework automatically:
1. Generates runs for each feature set
2. Collects metrics from RustiFlow
3. Compares results with baselines
4. Tracks parameter combinations for reproducibility

## Related Documentation

- **RESILIENCE.md** - Circuit breaker patterns used during experiments
- **MONITORING.md** - Health checks and metrics collection
- **ERROR_HANDLING.md** - Error recovery during long experiments
- **VALIDATION.md** - Input validation for experiment parameters
