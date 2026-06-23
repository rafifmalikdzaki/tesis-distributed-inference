# Result Tracking & Analysis Guide

This guide covers the result tracking framework for storing, querying, and analyzing experiment results.

## Overview

The result tracking framework provides:
- **SQLite-based Storage** - Efficient, queryable result persistence
- **Metric Statistics** - Mean, std dev, percentiles for aggregate analysis
- **Result Comparison** - Baseline vs current result analysis
- **Trend Analysis** - Track metric changes over time
- **Multi-experiment Queries** - Aggregate results across experiments

## Quick Start

### 1. Create a Result Repository

```rust
use rustiflow::result_tracking::ResultRepository;
use std::path::PathBuf;

let mut repo = ResultRepository::new_sqlite(
    PathBuf::from("./results/experiments.db")
)?;
```

The repository automatically creates:
- `results` table for storing experiment results
- `baselines` table for managing comparison baselines
- Appropriate indexes for fast querying

### 2. Store a Result

```rust
use rustiflow::result_tracking::ResultRecord;
use std::collections::HashMap;
use std::time::SystemTime;

let mut metrics = HashMap::new();
metrics.insert("throughput_pps".to_string(), 1234567.89);
metrics.insert("latency_ms".to_string(), 0.45);
metrics.insert("detection_rate".to_string(), 0.98);

let mut parameters = HashMap::new();
parameters.insert("feature_set".to_string(), "cic".to_string());
parameters.insert("timeout".to_string(), "300".to_string());

let record = ResultRecord {
    id: "ids-accuracy-cic-run-0".to_string(),
    experiment_name: "ids-accuracy-benchmark".to_string(),
    run_id: "run-0".to_string(),
    timestamp: SystemTime::now(),
    metrics,
    parameters,
    status: "completed".to_string(),
};

repo.store_result(&record)?;
```

### 3. Query Results

```rust
// Get a specific result
let result = repo.get_result("ids-accuracy-cic-run-0")?;

// Get all results for an experiment
let results = repo.get_experiment_results("ids-accuracy-benchmark")?;

// Get the latest result
let latest = repo.get_latest_result("ids-accuracy-benchmark")?;
```

### 4. Analyze Metrics

```rust
// Get statistics for a metric
let stats = repo.get_metric_statistics("ids-accuracy-benchmark", "throughput_pps")?;
println!("Mean: {} pps", stats.mean);
println!("Std Dev: {}", stats.std_dev);
println!("P95: {} pps", stats.p95);
println!("P99: {} pps", stats.p99);
```

### 5. Compare Results

```rust
let comparison = repo.compare_results(
    "ids-accuracy-cic-run-0",      // baseline result ID
    "ids-accuracy-cic-run-1",      // current result ID
    &["throughput_pps", "latency_ms"]
)?;

println!("Improvements: {}", comparison.improvement_count);
println!("Regressions: {}", comparison.regression_count);

for (metric_name, delta) in &comparison.metric_deltas {
    println!("{}: {:.2}% change", metric_name, delta.percent_change);
}
```

### 6. Analyze Trends

```rust
let trend = repo.analyze_trend("ids-accuracy-benchmark", "throughput_pps")?;

println!("Trend: {:?}", trend.trend);          // Increasing/Decreasing/Stable
println!("Mean: {} pps", trend.mean);
println!("Recent Change: {:.2}%", trend.recent_change);
println!("Samples: {}", trend.samples.len());
```

## Storage Backend

### SQLite (Recommended)

```rust
let repo = ResultRepository::new_sqlite(
    PathBuf::from("./results/experiments.db")
)?;
```

**Advantages:**
- Full SQL query support for complex analysis
- ACID transactions
- Efficient indexing
- Good for large result sets (1000s of runs)
- Easy to export/analyze with external tools

**Schema:**

```sql
-- Results table
CREATE TABLE results (
    id TEXT PRIMARY KEY,
    experiment_name TEXT NOT NULL,
    run_id TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    metrics_json TEXT NOT NULL,
    parameters_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(experiment_name, run_id)
);

-- Baselines table
CREATE TABLE baselines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    experiment_name TEXT NOT NULL,
    result_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (result_id) REFERENCES results(id)
);
```

## Result Record Structure

```rust
pub struct ResultRecord {
    pub id: String,                              // Unique result identifier
    pub experiment_name: String,                 // Which experiment generated this
    pub run_id: String,                          // Specific run within experiment
    pub timestamp: SystemTime,                   // When result was collected
    pub metrics: HashMap<String, f64>,           // Key metrics (throughput, latency, etc.)
    pub parameters: HashMap<String, String>,    // Parameters used for this run
    pub status: String,                          // "completed", "failed", etc.
}
```

### Example Result

```json
{
  "id": "ids-acc-cic-run-0-1718800000",
  "experiment_name": "ids-accuracy-benchmark",
  "run_id": "run-0",
  "timestamp": 1718800000,
  "metrics": {
    "throughput_pps": 1234567.89,
    "latency_ms": 0.45,
    "detection_rate": 0.98,
    "false_positive_rate": 0.02
  },
  "parameters": {
    "feature_set": "cic",
    "timeout": "300",
    "idle_timeout": "120"
  },
  "status": "completed"
}
```

## Querying Results

### Get Single Result

```rust
let result = repo.get_result("ids-accuracy-cic-run-0")?;
if let Some(r) = result {
    println!("Throughput: {}", r.metrics.get("throughput_pps").unwrap_or(&0.0));
}
```

### Get All Results for Experiment

```rust
let results = repo.get_experiment_results("ids-accuracy-benchmark")?;
for result in results {
    println!("Run: {}", result.run_id);
    println!("  Throughput: {} pps", result.metrics.get("throughput_pps").unwrap_or(&0.0));
}
```

### Get Latest Result

```rust
let latest = repo.get_latest_result("ids-accuracy-benchmark")?;
```

## Metric Statistics

Calculate aggregate statistics across all results:

```rust
let stats = repo.get_metric_statistics("ids-accuracy-benchmark", "throughput_pps")?;

pub struct MetricStatistics {
    pub count: usize,      // Number of samples
    pub mean: f64,         // Average value
    pub std_dev: f64,      // Standard deviation
    pub min: f64,          // Minimum value
    pub max: f64,          // Maximum value
    pub p50: f64,          // 50th percentile (median)
    pub p95: f64,          // 95th percentile
    pub p99: f64,          // 99th percentile
}
```

**Use for:**
- Understanding metric distribution
- Identifying outliers
- Assessing consistency/variance
- Reporting aggregate performance

## Result Comparison

Compare a baseline result against a current result:

```rust
let comparison = repo.compare_results(
    "baseline_result_id",
    "current_result_id",
    &["throughput_pps", "latency_ms", "detection_rate"]
)?;
```

### Comparison Output

```rust
pub struct ResultComparison {
    pub baseline_name: String,           // Baseline run name
    pub current_name: String,            // Current run name
    pub metric_deltas: HashMap<String, MetricDelta>,
    pub regression_count: usize,         // Number of regressions
    pub improvement_count: usize,        // Number of improvements
}

pub struct MetricDelta {
    pub metric_name: String,
    pub baseline_value: f64,
    pub current_value: f64,
    pub absolute_change: f64,            // Absolute difference
    pub percent_change: f64,             // Percentage change
    pub status: ComparisonStatus,        // Improvement/Regression/Unchanged
}
```

**Metric Interpretation:**
- **Throughput/Rate metrics**: Higher is better → improvement if current > baseline
- **Latency/Error metrics**: Lower is better → improvement if current < baseline

### Example Comparison Report

```rust
let comparison = repo.compare_results(...)?;

println!("Baseline: {}", comparison.baseline_name);
println!("Current: {}", comparison.current_name);
println!("Improvements: {}", comparison.improvement_count);
println!("Regressions: {}", comparison.regression_count);

for (metric, delta) in &comparison.metric_deltas {
    match delta.status {
        ComparisonStatus::Improvement => println!("✓ {} improved by {:.2}%", metric, delta.percent_change),
        ComparisonStatus::Regression => println!("✗ {} regressed by {:.2}%", metric, delta.percent_change),
        ComparisonStatus::Unchanged => println!("= {} unchanged", metric),
    }
}
```

## Trend Analysis

Track how a metric changes over time across multiple runs:

```rust
let trend = repo.analyze_trend("ids-accuracy-benchmark", "throughput_pps")?;

pub struct TrendAnalysis {
    pub metric_name: String,
    pub samples: Vec<(SystemTime, f64)>,  // Ordered by time
    pub mean: f64,                        // Overall mean
    pub std_dev: f64,                     // Overall std dev
    pub trend: Trend,                     // Increasing/Decreasing/Stable
    pub recent_change: f64,               // % change in last sample
}

pub enum Trend {
    Increasing,    // Metric improving
    Decreasing,    // Metric degrading
    Stable,        // Little change (<5% per sample)
}
```

### Example Trend Report

```rust
let trend = repo.analyze_trend("ids-accuracy-benchmark", "throughput_pps")?;

match trend.trend {
    Trend::Increasing => println!("Throughput is increasing over time"),
    Trend::Decreasing => println!("Throughput is decreasing - investigate"),
    Trend::Stable => println!("Throughput is stable"),
}

println!("Mean: {:.0} pps", trend.mean);
println!("Std Dev: {:.0}", trend.std_dev);
println!("Recent change: {:.2}%", trend.recent_change);
```

## Best Practices

### 1. Naming Conventions

Use consistent, descriptive result IDs:

```rust
// Format: {experiment}-{variant}-run-{number}-{timestamp}
let result_id = format!(
    "ids-accuracy-{}-run-{}-{}",
    params.feature_set,
    run_number,
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs()
);
```

### 2. Metric Conventions

Document metric units in the metric name:

```rust
metrics.insert("throughput_pps".to_string(), 1234567.89);      // Packets/sec
metrics.insert("latency_ms".to_string(), 0.45);               // Milliseconds
metrics.insert("cpu_percent".to_string(), 45.5);              // Percentage
metrics.insert("memory_mb".to_string(), 256.0);               // Megabytes
metrics.insert("detection_rate".to_string(), 0.98);           // 0.0-1.0
```

### 3. Parameter Tracking

Always store parameters used in a run:

```rust
let mut parameters = HashMap::new();
parameters.insert("feature_set".to_string(), config.feature_set.clone());
parameters.insert("timeout_seconds".to_string(), config.timeout.to_string());
parameters.insert("rust_version".to_string(), "1.75".to_string());
parameters.insert("test_date".to_string(), "2024-04-19".to_string());
```

### 4. Status Codes

Use consistent status values:

```rust
pub enum ResultStatus {
    "pending",      // Not yet executed
    "running",      // Currently executing
    "completed",    // Successfully finished
    "failed",       // Error during execution
    "partial",      // Some metrics collected, some failed
}
```

### 5. Regular Baselines

Save important results as baselines:

```rust
// After running critical experiment
repo.store_result(&result)?;

// Mark as baseline for future comparisons
repo.create_baseline(
    "latest-stable",
    &result.id,
    "ids-accuracy-benchmark",
    "throughput_pps"
)?;
```

## Analysis Workflows

### Workflow 1: Single Experiment Analysis

```rust
let results = repo.get_experiment_results("ids-accuracy-benchmark")?;

for metric in ["throughput_pps", "latency_ms", "detection_rate"] {
    let stats = repo.get_metric_statistics("ids-accuracy-benchmark", metric)?;
    println!("{}: mean={:.0}, p95={:.0}, p99={:.0}",
        metric, stats.mean, stats.p95, stats.p99);
}
```

### Workflow 2: Performance Regression Detection

```rust
let current = repo.get_latest_result("performance-benchmark")?;
let baseline = repo.get_result("perf-baseline-1.75")?;

if let (Some(current), Some(baseline)) = (current, baseline) {
    let comparison = repo.compare_results(
        &baseline.id,
        &current.id,
        &["throughput_pps", "latency_ms"]
    )?;
    
    if comparison.regression_count > 0 {
        eprintln!("REGRESSION DETECTED!");
        for (metric, delta) in &comparison.metric_deltas {
            if delta.status == ComparisonStatus::Regression {
                eprintln!("  {}: {:.2}% worse", metric, delta.percent_change.abs());
            }
        }
    }
}
```

### Workflow 3: Trend Monitoring

```rust
// Daily check for degradation
let trend = repo.analyze_trend("ids-accuracy-benchmark", "throughput_pps")?;

if trend.trend == Trend::Decreasing {
    println!("WARNING: Throughput is degrading over time");
    println!("Recent change: {:.2}%", trend.recent_change);
    println!("Avg: {:.0} pps", trend.mean);
}
```

### Workflow 4: Multi-Run Comparison

```rust
let results = repo.get_experiment_results("feature-comparison")?;

let mut by_feature = HashMap::new();
for result in results {
    let feature_set = result.parameters.get("feature_set").unwrap_or(&"unknown".to_string());
    by_feature.entry(feature_set.clone())
        .or_insert_with(Vec::new)
        .push(result);
}

for (feature, runs) in by_feature {
    let mut throughputs = Vec::new();
    for run in runs {
        if let Some(tput) = run.metrics.get("throughput_pps") {
            throughputs.push(*tput);
        }
    }
    
    let avg = throughputs.iter().sum::<f64>() / throughputs.len() as f64;
    println!("{}: {:.0} pps avg", feature, avg);
}
```

## Integration with Experiment Framework

Results bridge experiments and analysis:

```rust
// Run experiment → get metrics
let metrics = execute_experiment(&run.config, &run.parameters)?;

// Store as result record
let record = ResultRecord {
    id: format!("{}-{}", run.config.name, run.id),
    experiment_name: run.config.name.clone(),
    run_id: run.id.clone(),
    timestamp: SystemTime::now(),
    metrics,
    parameters: run.parameters.clone(),
    status: "completed".to_string(),
};

repo.store_result(&record)?;

// Analyze results
let stats = repo.get_metric_statistics(&run.config.name, "throughput_pps")?;
println!("Performance: {} pps (mean)", stats.mean as u64);
```

## Related Documentation

- **EXPERIMENT_FRAMEWORK.md** - Experiment definition and execution
- **MONITORING.md** - Real-time health monitoring
- **ERROR_HANDLING.md** - Error recovery patterns
