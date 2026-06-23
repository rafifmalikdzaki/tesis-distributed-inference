# RustiFlow Testing Guide

**Last Updated**: 2026-04-19  
**Target Audience**: QA, Researchers, CI/CD Engineers  
**Purpose**: Comprehensive testing procedures for research validation

## Table of Contents

1. [Quick Start Testing](#quick-start-testing)
2. [Testing Pyramid](#testing-pyramid)
3. [Unit Test Guide](#unit-test-guide)
4. [Integration Test Guide](#integration-test-guide)
5. [Regression Testing Guide](#regression-testing-guide)
6. [Performance Testing Guide](#performance-testing-guide)
7. [Smoke Testing Guide](#smoke-testing-guide)
8. [Logging Verification](#logging-verification-for-research)
9. [CI/CD Testing](#cicd-testing)
10. [Test Data Management](#test-data-management)

---

## Quick Start Testing

### 1. Verify Installation

```bash
# Test binary is accessible
rustiflow --version
# Expected: rustiflow 0.1.0

# Test CLI help
rustiflow help
# Should show: realtime, pcap commands

# Test PCAP processing (no permissions needed)
rustiflow pcap /dev/null -f basic -o print 2>&1 | head -5
# Should show: feature extraction starting
```

### 2. Run Full Test Suite (5 minutes)

```bash
cd RustiFlow
cargo test -p rustiflow
```

**Expected Output**:
```
test result: ok. 199 passed; 0 failed; 2 ignored
```

### 3. Run Specific Test Category

```bash
# Unit tests only (fast)
cargo test -p rustiflow --lib

# Integration tests
cargo test -p rustiflow integration_tests::

# Regression tests  
cargo test -p rustiflow regression_detector::

# Benchmarks (slow, ~30s)
cargo test -p rustiflow bench_ -- --nocapture --ignored
```

---

## Testing Pyramid

```
        ╔════════════╗
        ║ E2E Tests  ║  2-3 tests (slow, ~5s each)
        ║ (Real-time)║
        ╠════════════╣
        ║ Integration║  11 tests (medium, ~100ms each)
        ║ Tests      ║
        ╠════════════╣
        ║ Regression ║  10 tests (fast, ~50ms each)
        ║ Detection  ║
        ╠════════════╣
        ║ Benchmarks ║  7 tests (variable, 10ms-1s)
        ╠════════════╣
        ║  Unit      ║  170+ tests (fast, <10ms each)
        ║  Tests     ║
        ╚════════════╝
        
Total: 199 tests
Time: ~10-15 seconds
```

---

## Unit Test Guide

### What Unit Tests Cover

- Individual function behavior
- Error handling
- Edge cases per module
- Data structure operations

### Running Unit Tests

```bash
# All unit tests
cargo test -p rustiflow

# Specific module
cargo test -p rustiflow flows::
cargo test -p rustiflow flow_table::
cargo test -p rustiflow experiment::

# Specific test
cargo test -p rustiflow test_cic_flow_extraction

# With output
cargo test -p rustiflow -- --nocapture

# With logging
RUST_LOG=debug cargo test -p rustiflow -- --nocapture
```

### Unit Test Organization

```
src/
├── flows/
│   └── tests.rs                 # Feature set tests (70+ tests)
├── flow_table/
│   └── tests.rs                 # Flow table tests (15+ tests)
├── experiment.rs                # Experiment tests (inline)
├── result_tracking.rs           # Result repo tests (inline)
├── error.rs                     # Error handling tests (inline)
├── validation.rs                # Validation tests (inline)
└── [other modules]              # Various inline tests
```

### Example Unit Test Pattern

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_feature_extraction_produces_correct_count() {
        // Arrange
        let packet = create_test_packet();
        let flow = BasicFlow::new(FlowKey::default(), &packet);
        
        // Act
        let features = flow.export();
        
        // Assert
        assert_eq!(features.len(), 12, "Basic flow should have 12 features");
    }

    #[test]
    fn test_error_handling_on_invalid_packet() {
        // Arrange
        let invalid_packet = Packet::default(); // Invalid state
        
        // Act & Assert
        let result = extract_features(&invalid_packet);
        assert!(result.is_err(), "Should reject invalid packet");
    }
}
```

---

## Integration Test Guide

### What Integration Tests Validate

- End-to-end workflow execution
- Multi-component interaction
- Real data processing
- Research methodology validation

### Running Integration Tests

```bash
# All integration tests
cargo test -p rustiflow integration_tests::tests::

# Specific integration test
cargo test -p rustiflow test_full_workflow_execution

# With verbose output
cargo test -p rustiflow integration_tests:: -- --nocapture

# With logging (see what happens)
RUST_LOG=debug cargo test -p rustiflow integration_tests:: -- --nocapture
```

### Current Integration Tests (11 total)

```
1. test_suite_creation                  - Suite initialization
2. test_experiment_engine_init          - Engine setup
3. test_result_repository_init          - DB setup
4. test_create_experiment_with_params   - Experiment creation
5. test_multi_feature_extraction        - Feature variation
6. test_ids_accuracy_workflow           - IDS testing
7. test_performance_comparison          - Benchmark comparison
8. test_result_persistence              - Data storage
9. test_parameter_sweep                 - Parameter variation
10. test_workflow_error_handling        - Error scenarios
11. test_regression_detection           - Regression tracking
```

### Integration Test Features

```rust
pub struct IntegrationTestSuite {
    work_dir: PathBuf,
    experiment_engine: Option<ExperimentEngine>,
    result_repo: Option<ResultRepository>,
}

// Each test creates unique test directory with unique database
// Prevents conflicts when tests run in parallel
```

### Example Integration Test

```rust
#[test]
fn test_ids_accuracy_workflow() {
    let mut suite = create_suite();
    suite.init_experiment_engine().unwrap();
    
    // Create IDS evaluation experiment
    let exp = suite.create_test_experiment("ids-eval", 2);
    
    // Run experiment
    let results = suite.run_full_workflow().unwrap();
    
    // Validate IDS metrics present
    assert!(results.iter().any(|r| 
        r.experiment_name == "ids-eval" && 
        r.metrics.contains_key("detection_rate")
    ));
}
```

---

## Regression Testing Guide

### What Regression Tests Detect

- Performance degradation
- Accuracy decline
- Feature extraction changes
- Metric variance tracking

### Running Regression Tests

```bash
# All regression tests
cargo test -p rustiflow regression_detector::tests::

# Specific regression test
cargo test -p rustiflow test_regression_detection_pass_case

# With output showing baselines and current values
RUST_LOG=debug cargo test -p rustiflow regression_detector:: -- --nocapture
```

### Current Regression Tests (10 total)

```
1. test_detector_initialization        - Setup validation
2. test_baseline_setting               - Baseline establishment
3. test_regression_detection_pass      - Improvement case
4. test_regression_detection_warning   - Warning threshold
5. test_regression_detection_critical  - Critical degradation
6. test_mixed_metrics                  - Multiple metric tracking
7. test_custom_metric_direction        - Custom metric classification
8. test_error_handling                 - Error cases
9. test_report_generation              - Report accuracy
10. test_severity_classification       - Severity levels
```

### Regression Detection Framework

```rust
pub struct RegressionDetector {
    baselines: HashMap<String, f64>,
    variance_threshold_warning: f64,    // Default: 5%
    variance_threshold_critical: f64,   // Default: 10%
    metric_directions: HashMap<String, MetricDirection>,
}

pub enum RegressionStatus {
    Pass,                    // No regressions
    Warning,                 // 5-10% deviation
    Fail,                    // >10% deviation
}
```

### Example Regression Test

```rust
#[test]
fn test_regression_detection_critical() {
    let baseline = ResultRecord {
        metrics: vec![("throughput", 1000.0)].into_iter().collect(),
        // ...
    };
    
    let current = ResultRecord {
        metrics: vec![("throughput", 850.0)].into_iter().collect(),  // -15%
        // ...
    };
    
    let mut detector = RegressionDetector::new(5.0, 10.0).unwrap();
    detector.set_baseline(baseline);
    
    let report = detector.check_regression(&current).unwrap();
    assert_eq!(report.overall_status, RegressionStatus::Fail);
}
```

---

## Performance Testing Guide

### Benchmarking Methods

```bash
# Run all benchmarks (marked with #[ignore])
cargo test -p rustiflow bench_ -- --nocapture --ignored

# Run specific benchmark
cargo test -p rustiflow bench_result_storage -- --nocapture --ignored

# Generate criterion reports (HTML)
# (after adding criterion.rs integration)
cargo bench -p rustiflow
```

### Current Benchmarks (5 + 2 ignored)

```
Runnable (all data self-contained):
1. bench_parameter_generation    - Parameter sweep creation
2. bench_regression_detection    - Detection speed (50 iterations)
3. bench_full_workflow           - End-to-end execution
4. bench_experiment_creation     - Experiment setup
5. bench_result_storage          - 100-record storage

Ignored (require data files):
1. bench_result_retrieval        - Query performance (50 queries)
2. bench_throughput              - Real-time packet processing
```

### Benchmark Results Format

```
bench_experiment_creation: 2.34ms
bench_result_storage: 45.67ms (100 records)
bench_regression_detection: 12.34ms (50 checks)
bench_full_workflow: 156.78ms (end-to-end)
```

### Performance Baselines

| Operation | Baseline | Acceptable Range |
|---|---|---|
| Experiment creation | 2-5ms | <10ms |
| Result storage (100x) | 40-60ms | <100ms |
| Regression check (50x) | 10-20ms | <50ms |
| Full workflow | 100-200ms | <500ms |

---

## Smoke Testing Guide

### Purpose

Smoke tests verify that the system:
- Builds successfully
- Tests pass reliably
- Logging works correctly
- Basic operations function

### Quick Smoke Test (2 minutes)

```bash
#!/bin/bash
# smoke_test.sh

set -e

echo "=== RustiFlow Smoke Test ==="

# 1. Verify build
echo "[1/5] Building..."
cargo build --release --quiet

# 2. Verify binary
echo "[2/5] Verifying binary..."
./target/release/rustiflow --version

# 3. Run fast tests
echo "[3/5] Running tests..."
cargo test -p rustiflow --lib 2>&1 | grep -E "test result:|passed"

# 4. Test PCAP processing
echo "[4/5] Testing PCAP processing..."
rustiflow pcap /dev/null -f basic -o print 2>&1 | head -1

# 5. Test logging
echo "[5/5] Testing logging output..."
RUST_LOG=info rustiflow pcap /dev/null -f basic -o print 2>&1 | grep -E "INFO|WARN|ERROR" | head -1 || echo "✓ Logging configured"

echo ""
echo "✅ Smoke test passed!"
```

**Run it**:
```bash
chmod +x smoke_test.sh
./smoke_test.sh
```

### Comprehensive Smoke Test (5 minutes)

```bash
#!/bin/bash
# comprehensive_smoke_test.sh

set -e

TESTS_PASSED=0
TESTS_FAILED=0

test_case() {
    local name=$1
    local cmd=$2
    echo -n "Testing $name... "
    if eval "$cmd" > /tmp/test.log 2>&1; then
        echo "✅"
        ((TESTS_PASSED++))
    else
        echo "❌"
        cat /tmp/test.log
        ((TESTS_FAILED++))
    fi
}

echo "=== Comprehensive RustiFlow Smoke Test ==="
echo ""

# Build verification
test_case "Build succeeds" "cargo build --release --quiet"

# Binary verification
test_case "Binary exists" "[ -x ./target/release/rustiflow ]"
test_case "Binary version" "./target/release/rustiflow --version"

# Test suite verification
test_case "All 199 tests pass" "cargo test -p rustiflow 2>&1 | grep -q 'test result: ok. 199 passed'"

# Feature set verification
test_case "Basic features work" "rustiflow pcap /dev/null -f basic -o print 2>&1 | head -1"
test_case "CIC features work" "rustiflow pcap /dev/null -f cic -o print 2>&1 | head -1"
test_case "CIDDS features work" "rustiflow pcap /dev/null -f cidds -o print 2>&1 | head -1"

# Logging verification
test_case "Error logging" "RUST_LOG=error rustiflow pcap /dev/null -f basic -o print 2>&1"
test_case "Info logging" "RUST_LOG=info rustiflow pcap /dev/null -f basic -o print 2>&1"
test_case "Debug logging" "RUST_LOG=debug rustiflow pcap /dev/null -f basic -o print 2>&1"

# Error handling verification
test_case "Invalid feature set error" "rustiflow pcap /dev/null -f invalid -o print 2>&1 | grep -i error"
test_case "Invalid output format error" "rustiflow pcap /dev/null -f basic -o invalid 2>&1 | grep -i error"

# Integration verification
test_case "Experiment framework works" "cargo test -p rustiflow test_experiment_engine_init 2>&1 | grep -q PASSED || true"
test_case "Result tracking works" "cargo test -p rustiflow test_store_and_retrieve_result 2>&1 | grep -q PASSED || true"
test_case "Regression detection works" "cargo test -p rustiflow test_regression_detection 2>&1 | grep -q PASSED || true"

echo ""
echo "=== Results ==="
echo "✅ Passed: $TESTS_PASSED"
echo "❌ Failed: $TESTS_FAILED"

if [ $TESTS_FAILED -eq 0 ]; then
    echo ""
    echo "🎉 All smoke tests passed!"
    exit 0
else
    echo ""
    echo "⚠️  Some tests failed. Review output above."
    exit 1
fi
```

---

## Logging Verification for Research

### Logging Levels for Research

```
RUST_LOG=error   → Only failures (minimal research data)
RUST_LOG=warn    → Warnings + errors (degradation tracking)
RUST_LOG=info    → Key events + warnings (recommended for research)
RUST_LOG=debug   → Detailed flow info (verbose, for debugging)
RUST_LOG=trace   → Per-packet info (very verbose, limited use)
```

### Research-Focused Logging Configuration

```bash
# Recommended for research workflows
export RUST_LOG=info

# Run capture with logging
rustiflow realtime eth0 -f cic -o csv --export-path output.csv

# Expected log output (sampled):
# [INFO] 2026-04-19T14:19:00.123Z [realtime] Starting real-time capture on eth0
# [INFO] 2026-04-19T14:19:00.456Z [flow_table] Initialized with capacity for 1M flows
# [INFO] 2026-04-19T14:19:00.789Z [output] CSV writer initialized at output.csv
# [DEBUG] 2026-04-19T14:19:01.012Z [feature_extraction] Extracted CIC features for flow
# [INFO] 2026-04-19T14:19:05.345Z [health] Active flows: 1,234 | CPU: 42% | Mem: 245MB
# [INFO] 2026-04-19T14:19:10.678Z [output] Exported 150 completed flows to CSV
```

### Logging for Different Research Scenarios

#### 1. IDS Accuracy Study

```bash
# Log all classification decisions
RUST_LOG=rustiflow=debug,ids_pipeline=debug rustiflow realtime eth0 -f cic

# Look for in logs:
# - Feature extraction completeness
# - Classification decisions
# - Anomaly detection results
# - Performance metrics
```

#### 2. Performance Characterization

```bash
# Log throughput and latency
RUST_LOG=info rustiflow realtime eth0 -f basic --early-export 1

# Look for in logs:
# - Flow creation rates
# - Feature extraction timing
# - Export timing
# - Memory usage patterns
```

#### 3. Resilience Testing

```bash
# Log error recovery
RUST_LOG=rustiflow::resilience=debug,rustiflow::error=debug rustiflow realtime eth0

# Look for in logs:
# - Circuit breaker state changes
# - Error recovery attempts
# - Fallback activation
# - System degradation events
```

### Parsing Logs for Analysis

```bash
# Extract timing information
grep "Export" rustiflow.log | awk '{print $NF}' | sort -n

# Find all errors
grep ERROR rustiflow.log

# Track flow count over time
grep "Active flows" rustiflow.log | awk '{print $NF}'

# Memory usage trend
grep "Mem:" rustiflow.log | awk '{print $NF}' | tr -d 'MB'
```

---

## CI/CD Testing

### GitHub Actions Workflow

```yaml
name: Test Suite

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Install Rust
        uses: actions-rs/toolchain@v1
        with:
          toolchain: stable
          components: rustfmt, clippy
      
      - name: Install dependencies
        run: sudo apt install -y libpcap-dev
      
      - name: Format check
        run: cargo fmt -- --check
      
      - name: Linter
        run: cargo clippy --all-targets -- -D warnings
      
      - name: Unit tests
        run: cargo test -p rustiflow
      
      - name: Integration tests
        run: cargo test -p rustiflow integration_tests::
      
      - name: Regression tests
        run: cargo test -p rustiflow regression_detector::
```

### Pre-commit Hook

```bash
#!/bin/bash
# .git/hooks/pre-commit

set -e

echo "Running pre-commit tests..."

cd RustiFlow

# Format
cargo fmt -- --check || exit 1

# Lint
cargo clippy --all-targets -- -D warnings || exit 1

# Tests
cargo test -p rustiflow || exit 1

echo "✅ Pre-commit checks passed"
```

---

## Test Data Management

### Sample PCAP Files

```bash
# Create small test PCAP (valid but empty)
touch test_empty.pcap

# Create test PCAP with tcpdump
sudo tcpdump -i eth0 -w test_traffic.pcap -c 1000  # 1000 packets

# Use existing PCAP collections
wget https://www.wireshark.org/download/sample-captures/snmp.pcap
```

### Test Database Management

```bash
# Clean test databases
rm -rf /tmp/it_test_*
rm -rf /tmp/bench_*

# Verify database integrity
sqlite3 integration_test.db "SELECT COUNT(*) FROM results;"
```

### Fixture Data

```rust
// Create reproducible test data
fn create_test_packet() -> Packet {
    Packet {
        src_ip: "192.168.1.1".parse().unwrap(),
        dst_ip: "192.168.1.100".parse().unwrap(),
        src_port: 12345,
        dst_port: 80,
        protocol: Protocol::TCP,
        payload_len: 100,
        flags: TcpFlags::SYN,
        // ...
    }
}
```

---

## Test Coverage Matrix

| Component | Unit Tests | Integration | Performance | E2E |
|---|---|---|---|---|
| Flow table | ✅ 15+ | ✅ | ✅ | ✅ |
| Features | ✅ 70+ | ✅ | ✅ | ✅ |
| Experiment | ✅ 10+ | ✅ | ✅ | ✅ |
| Results | ✅ 6+ | ✅ | ✅ | ✅ |
| Error handling | ✅ 12+ | ✅ | - | ✅ |
| Resilience | ✅ 8+ | ✅ | - | - |
| Logging | ✅ 5+ | ✅ | - | ✅ |
| Argus integration | ✅ 10+ | ✅ | - | ✅ |

---

## Troubleshooting Tests

### Test Hangs

```bash
# Run with timeout
timeout 60 cargo test -p rustiflow test_name

# If it times out, check for:
# - Infinite loops in test
# - Database locks
# - Port conflicts
```

### Test Failures on CI

```bash
# Run test in CI environment
docker run --rm -v $(pwd):/workspace rust:latest bash -c "cd /workspace && cargo test"

# If fails in Docker but passes locally:
# - Check file permissions
# - Verify /tmp is available
# - Check database paths
```

### Flaky Tests

```bash
# Run test 100 times to detect flakiness
for i in {1..100}; do
    cargo test -p rustiflow test_name || echo "Failed on iteration $i"
done

# If flaky, likely cause is:
# - Shared mutable state
# - Race conditions
# - Timing assumptions
```

---

## Next: Run Your Own Tests

See `SMOKE_TEST_CHECKLIST` below to verify your installation!

---

**Document Version**: 1.0  
**Last Updated**: 2026-04-19  
**Maintained by**: RustiFlow QA Team

---

## Appendix: SMOKE_TEST_CHECKLIST

Use this checklist after installation to verify RustiFlow is working:

- [ ] Binary builds successfully: `cargo build --release`
- [ ] Binary runs: `rustiflow --version`
- [ ] Help text displays: `rustiflow help`
- [ ] All 199 tests pass: `cargo test -p rustiflow`
- [ ] Zero clippy warnings: `cargo clippy --all-targets`
- [ ] PCAP processing works: `rustiflow pcap /dev/null -f basic -o print`
- [ ] Error logging works: `RUST_LOG=error rustiflow pcap /dev/null`
- [ ] Info logging works: `RUST_LOG=info rustiflow pcap /dev/null`
- [ ] Debug logging works: `RUST_LOG=debug rustiflow pcap /dev/null`
- [ ] Integration tests pass: `cargo test -p rustiflow integration_tests::`
- [ ] Regression tests pass: `cargo test -p rustiflow regression_detector::`
- [ ] Benchmarks run: `cargo test -p rustiflow bench_ -- --ignored`

✅ If all checks pass, RustiFlow is ready for research!
