# RustiFlow Developer Onboarding Guide

**Last Updated**: 2026-04-19  
**Target Audience**: New contributors and research collaborators  
**Estimated Reading Time**: 30-40 minutes

## Table of Contents

1. [Welcome](#welcome)
2. [Quick Start](#quick-start)
3. [Project Structure](#project-structure)
4. [Local Development Setup](#local-development-setup)
5. [Running Tests](#running-tests)
6. [Common Development Workflows](#common-development-workflows)
7. [Code Style Guide](#code-style-guide)
8. [Contribution Workflow](#contribution-workflow)
9. [Debugging Guide](#debugging-guide)
10. [FAQ & Troubleshooting](#faq--troubleshooting)

---

## Welcome

Thank you for joining the RustiFlow research team! This guide will help you get up and running with the codebase.

**What is RustiFlow?**

RustiFlow is a high-performance network traffic feature extraction engine built in Rust and eBPF. It's designed for:
- Real-time and offline packet analysis
- Machine learning-ready feature extraction
- IDS integration and research workflows
- Production monitoring and analysis

**Key Success Metrics**
- 100% test pass rate (currently 199 passing tests)
- Zero regressions from Phase 5
- Clean, modular architecture with trait-based abstractions
- RustiFlow = primary research platform
- IDS-RustiFlow integration = research thesis focus

---

## Quick Start

### 0. Prerequisites

Before you start, ensure you have:

```bash
# Rust toolchain (stable + nightly)
rustup install stable
rustup install nightly --component rust-src

# System dependencies
sudo apt install libpcap-dev  # Ubuntu/Debian

# eBPF linker
cargo install bpf-linker

# Git
git config user.name "Your Name"
git config user.email "your.email@example.com"
```

**Verify installation:**
```bash
rustc --version
cargo --version
which libpcap
```

### 1. Clone the Repository

```bash
cd ~/Research
git clone https://github.com/your-org/tesis-research.git
cd tesis-research/RustiFlow
```

### 2. Build the Project

```bash
# Build eBPF programs
cargo xtask ebpf-ipv4
cargo xtask ebpf-ipv6

# Build user-space application
cargo build --release

# Verify installation
./target/release/rustiflow --version
```

### 3. Run Basic Tests

```bash
# Run entire test suite
cargo test -p rustiflow

# Run with logging
RUST_LOG=info cargo test -p rustiflow -- --nocapture
```

### 4. Try Real-time Capture (optional)

```bash
# List available interfaces
ip link show

# Run with basic feature set (requires root)
sudo RUST_LOG=info ./target/release/rustiflow \
  -f basic \
  -o print \
  realtime eth0

# Ctrl+C to stop
```

---

## Project Structure

### Quick Map

```
RustiFlow/
├── rustiflow/                # Main application (focus here!)
│   ├── src/
│   │   ├── main.rs          # CLI entry & TUI
│   │   ├── flows/           # Feature extraction (FeatureSet trait)
│   │   ├── flow_table.rs    # Flow storage
│   │   ├── realtime.rs      # Real-time capture
│   │   ├── pcap.rs          # Offline PCAP
│   │   ├── output.rs        # Output formatters
│   │   ├── experiment.rs    # Experiment framework
│   │   ├── result_tracking.rs # Result repository
│   │   └── [error, logging, health, etc]
│   ├── ebpf-ipv4/           # IPv4 eBPF program
│   ├── ebpf-ipv6/           # IPv6 eBPF program
│   └── Cargo.toml
├── docs/                     # Documentation (you're reading this!)
└── [examples, scripts, etc]
```

### Key Modules Explained

| Module | Purpose | Key Files |
|--------|---------|-----------|
| **main** | CLI & TUI | `main.rs`, `args.rs`, `tui.rs` |
| **flows** | Feature extraction | `flows/mod.rs`, `flows/*_flow.rs`, `flows/features/` |
| **flow_table** | Flow storage | `flow_table.rs`, `flow_table/` |
| **realtime** | Real-time capture | `realtime.rs`, `ebpf-ipv4/`, `ebpf-ipv6/` |
| **pcap** | Offline processing | `pcap.rs` |
| **output** | Export formats | `output.rs` |
| **experiment** | Research framework | `experiment.rs`, `result_tracking.rs` |
| **monitoring** | Observability | `logging.rs`, `health.rs`, `resilience.rs` |
| **testing** | Quality gates | `integration_tests.rs`, `regression_detector.rs`, `benchmarks.rs` |

---

## Local Development Setup

### 1. Set Up Your Environment

```bash
# Clone and enter the directory
cd ~/Research/tesis-research/RustiFlow

# Create a development branch (optional)
git checkout -b feature/your-feature-name

# Verify Rust toolchain
rustc --version  # Should be stable
rustc +nightly --version  # Should be nightly
```

### 2. Configure Your Editor

#### VS Code

Create `.vscode/settings.json`:
```json
{
  "[rust]": {
    "editor.formatOnSave": true,
    "editor.defaultFormatter": "rust-lang.rust-analyzer"
  },
  "rust-analyzer.checkOnSave.command": "clippy",
  "RUST_BACKTRACE": "1"
}
```

Install extensions:
- **rust-analyzer**: Rust language support
- **Crates**: Dependency management
- **Even Better TOML**: TOML syntax

#### IntelliJ IDEA / CLion

- Enable built-in Rust plugin
- Configure toolchain: Settings → Languages & Frameworks → Rust
- Verify eBPF linker path in project settings

### 3. Pre-commit Hooks (Optional but Recommended)

```bash
# Create .git/hooks/pre-commit
#!/bin/bash
set -e

cd RustiFlow

# Format check
cargo fmt -- --check

# Linter
cargo clippy --all-targets -- -D warnings

# Tests
cargo test -p rustiflow

echo "✓ Pre-commit checks passed"
```

```bash
chmod +x .git/hooks/pre-commit
```

---

## Running Tests

### Understanding the Test Suite

**3 layers of testing:**

```
┌─────────────────────────────────────┐
│ Unit Tests (per-module)             │ ◄─ Fast (< 5s)
│ • Basic flow extraction             │
│ • Error handling                    │
│ • Feature calculation               │
└─────────────────────────────────────┘
         ▲
         │ (Compose into)
         │
┌─────────────────────────────────────┐
│ Integration Tests                   │ ◄─ Medium (5-30s)
│ • End-to-end workflows              │
│ • Multi-component interaction       │
│ • Experiment framework              │
└─────────────────────────────────────┘
         ▲
         │ (Build from)
         │
┌─────────────────────────────────────┐
│ Benchmarks (Performance)            │ ◄─ Slow (30s+)
│ • Throughput measurement            │
│ • Regression detection              │
│ • Latency profiling                 │
└─────────────────────────────────────┘
```

### Test Commands

```bash
# Run all tests (fast suite only)
cargo test -p rustiflow

# Run specific test
cargo test -p rustiflow test_create_basic_flow

# Run with output
cargo test -p rustiflow -- --nocapture

# Run with logging
RUST_LOG=debug cargo test -p rustiflow -- --nocapture

# Run benchmarks (slow)
cargo test -p rustiflow bench_ -- --nocapture --ignored

# Run single benchmark
cargo test -p rustiflow bench_experiment_creation -- --nocapture --ignored
```

### Test File Organization

```
src/
├── flows/
│   └── tests.rs              # Feature set tests
├── flow_table/
│   └── tests.rs              # Flow table tests
├── argus/
│   └── tests.rs              # Argus integration tests
├── integration_tests.rs       # End-to-end tests (11 tests)
├── regression_detector.rs     # Regression detection tests (10 tests)
├── benchmarks.rs             # Performance tests (5 tests)
└── tests/                    # Integration test suite
    └── [various test files]
```

### What to Expect

**Current Test Status**:
- ✅ 199 tests passing
- ✅ 100% pass rate (zero regressions)
- ✅ 2 ignored benchmarks (require `/tmp/data.pcap`)

**Running tests for the first time:**
```bash
$ cargo test -p rustiflow
   Compiling rustiflow v0.1.0
    Finished test [unoptimized + debuginfo] target(s) in 12.34s

running 199 tests

test result: ok. 199 passed; 0 failed; 2 ignored
```

---

## Common Development Workflows

### Workflow 1: Add a New Feature to an Existing Feature Set

**Goal**: Add a new metric to the CIC feature set

1. **Understand the current structure**:
```bash
# CIC has 83 features
grep -n "feature_names" rustiflow/src/flows/cic_flow.rs

# Look at existing features
cat rustiflow/src/flows/features/packet_stats.rs
```

2. **Create or modify a feature calculator**:
```bash
# Edit or create a feature module
vim rustiflow/src/flows/features/new_metric_stats.rs
```

3. **Update the CIC flow**:
```bash
vim rustiflow/src/flows/cic_flow.rs
# Add:
# - Import the new module
# - Call new_metric_stats() in the feature list
# - Update feature_names() vector
# - Update the export() method
```

4. **Write tests**:
```bash
# Add test to verify the metric is computed
vim rustiflow/src/flows/tests.rs
```

5. **Run tests**:
```bash
cargo test -p rustiflow test_cic
```

6. **Commit**:
```bash
git add rustiflow/src/flows/
git commit -m "Add new_metric to CIC features"
```

### Workflow 2: Add a New Output Format

**Goal**: Add JSON output support

1. **Implement OutputFormat trait**:
```bash
vim rustiflow/src/output.rs
```

Add:
```rust
pub struct JsonOutput { /* ... */ }

impl OutputFormat for JsonOutput {
    fn write_header(&mut self, features: &[String]) -> Result<()> { /* ... */ }
    fn write_flow(&mut self, flow_data: &[String]) -> Result<()> { /* ... */ }
    fn flush(&mut self) -> Result<()> { /* ... */ }
}
```

2. **Register in main.rs**:
```bash
vim rustiflow/src/main.rs
```

Add output builder:
```rust
"json" => Arc::new(JsonOutput::new(config)?),
```

3. **Add to CLI arguments**:
```bash
vim rustiflow/src/args.rs
# Update the possible values for --output flag
```

4. **Test**:
```bash
cargo test -p rustiflow test_json_output
```

### Workflow 3: Debug a Failed Test

**Example**: Integration test failing

```bash
# Run with maximum verbosity
RUST_LOG=debug cargo test -p rustiflow test_regression_detection -- --nocapture

# Output will show:
# [DEBUG] Created experiment with ID: 123
# [DEBUG] Stored 50 results
# [DEBUG] Computing regression: throughput baseline vs current
# [ERROR] Regression detection failed: ...
```

**Common issues**:
- **Database locks**: Tests share database; use unique names
- **File permissions**: Ensure `/tmp/` is writable
- **Missing data**: Some benchmarks require `/tmp/data.pcap`

**Fix strategy**:
1. Read error message carefully
2. Check test isolation (unique IDs per test)
3. Look at recent code changes
4. Simplify test to isolate issue
5. Add debug output with `eprintln!()` or `log::debug!()`

### Workflow 4: Benchmark a Performance Change

**Goal**: Verify that your feature addition doesn't degrade throughput

```bash
# Before your change
cargo test -p rustiflow bench_result_storage -- --nocapture --ignored
# Output: Result storage: 1000 operations in 234.5ms

# After your change
cargo test -p rustiflow bench_result_storage -- --nocapture --ignored
# Output: Result storage: 1000 operations in 240.2ms

# Performance delta: +5.7ms (acceptable if < 5%)
```

---

## Code Style Guide

### Formatting

**Use rustfmt** (automatic on save):
```bash
# Format your file
cargo fmt -- rustiflow/src/flows/new_flow.rs

# Check without changing
cargo fmt -- --check rustiflow/src/flows/new_flow.rs
```

**Configuration** (already set in `rustfmt.toml`):
- Line length: 100 characters
- Tab size: 4 spaces
- Edition: 2021

### Linting

**Use clippy** (catches common mistakes):
```bash
# Run clippy on entire project
cargo clippy --all-targets

# Fix automatically (when possible)
cargo clippy --fix

# Strict mode (deny warnings)
cargo clippy --all-targets -- -D warnings
```

### Naming Conventions

| Type | Convention | Example |
|------|-----------|---------|
| **Modules** | snake_case | `flow_table.rs`, `cic_flow.rs` |
| **Types** | PascalCase | `FlowKey`, `CICFlow` |
| **Functions** | snake_case | `extract_features()`, `create_flow()` |
| **Constants** | SCREAMING_SNAKE_CASE | `MAX_FLOWS`, `ACTIVE_TIMEOUT_SECS` |
| **Tests** | `test_*` | `test_cic_feature_count()` |

### Documentation Comments

```rust
/// Extracts features from a single packet.
///
/// This function updates the flow state with the new packet data
/// and computes relevant statistics.
///
/// # Arguments
/// * `flow` - The flow to update
/// * `packet` - The packet to extract features from
///
/// # Returns
/// Returns `Ok(())` on success, or a `FeatureExtractionError` if parsing fails.
///
/// # Example
/// ```
/// let packet = Packet::from_bytes(&data);
/// update_flow(&mut flow, &packet)?;
/// ```
pub fn update_flow(flow: &mut DynamicFlow, packet: &Packet) -> Result<()> {
    // Implementation
}
```

### Error Handling

**Use Result<T> instead of panicking**:
```rust
// ❌ DON'T
let port: u16 = port_str.parse().expect("Invalid port");

// ✅ DO
let port: u16 = port_str.parse()
    .map_err(|_| Error::ConfigError("Invalid port".to_string()))?;
```

**Use ? operator for propagation**:
```rust
// ❌ DON'T
match self.flow_table.get(&key) {
    Some(flow) => { /* ... */ },
    None => return Err(Error::FlowNotFound),
}

// ✅ DO
let flow = self.flow_table.get(&key)
    .ok_or(Error::FlowNotFound)?;
```

### Testing

**Each public function should have tests**:
```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_feature_extraction_basic() {
        // Arrange
        let packet = Packet::default();
        
        // Act
        let result = extract_features(&packet);
        
        // Assert
        assert!(result.is_ok());
        let features = result.unwrap();
        assert_eq!(features.len(), 83);  // CIC has 83 features
    }

    #[test]
    fn test_feature_extraction_error_handling() {
        // Arrange
        let invalid_packet = create_invalid_packet();
        
        // Act
        let result = extract_features(&invalid_packet);
        
        // Assert
        assert!(result.is_err());
    }
}
```

---

## Contribution Workflow

### Step 1: Create an Issue

Before starting work, create an issue describing:
- **What**: Feature/fix/improvement
- **Why**: Motivation and context
- **How**: Proposed approach (optional)

Example:
```markdown
## Add JSON output support

**Description**: Currently RustiFlow exports to CSV and console. Adding JSON support 
enables integration with modern data pipelines.

**Proposed approach**: 
1. Implement OutputFormat trait for JSON
2. Add --output=json flag
3. Test with experiment framework

**Acceptance criteria**:
- [ ] JSON output option available via CLI
- [ ] All 83 CIC features exported correctly
- [ ] Tests pass (199 passing, 0 regressions)
```

### Step 2: Create a Branch

```bash
git checkout -b feature/json-output
# or: git checkout -b fix/bug-name
# or: git checkout -b doc/update-readme
```

### Step 3: Make Changes

```bash
# Edit files
vim rustiflow/src/output.rs

# Verify formatting
cargo fmt

# Verify linting
cargo clippy --all-targets -- -D warnings

# Run tests
cargo test -p rustiflow
```

### Step 4: Commit with Good Messages

```bash
# Commit with descriptive message
git commit -m "Add JSON output support

- Implement OutputFormat trait for JSON serialization
- Add --output=json CLI flag
- Support all feature sets
- Include 5 new unit tests

Fixes #123"
```

**Commit message format**:
```
<Type>: <Short description (50 chars max)>

<Detailed explanation (70 chars per line)>
- Bullet points for key changes
- Reference issue numbers with #123

<Technical notes (optional)>
- Trade-offs considered
- Performance implications
```

### Step 5: Push and Create PR

```bash
git push origin feature/json-output
# Then create PR on GitHub
```

**PR Template** (auto-filled):
```markdown
## Description
Brief description of changes

## Changes
- [ ] Added JSON output format
- [ ] Updated CLI argument handling
- [ ] Added comprehensive tests

## Testing
- [ ] Unit tests pass (199/199)
- [ ] Integration tests pass
- [ ] Manual testing: tried JSON export with CIC features

## Checklist
- [ ] Code follows style guide (cargo fmt)
- [ ] No new warnings (cargo clippy)
- [ ] Tests updated/added
- [ ] Documentation updated
- [ ] No breaking changes
```

### Step 6: Respond to Review

- Address feedback with code changes
- Add comments explaining decisions
- Push additional commits
- Request re-review when ready

### Step 7: Merge

When approved:
```bash
# PR gets squashed and merged to main
# Your feature branch is deleted
# CI/CD pipeline runs automatically
```

---

## Debugging Guide

### Enable Logging

```bash
# Different log levels
RUST_LOG=debug cargo test -p rustiflow -- --nocapture
RUST_LOG=info cargo build
RUST_LOG=trace cargo xtask run -- realtime eth0
```

**Log levels** (increasing verbosity):
- `error`: Critical failures only
- `warn`: Warnings + errors
- `info`: Significant events + warnings + errors
- `debug`: Detailed flow info + everything above
- `trace`: Per-packet info (very verbose)

### Use println! for Quick Debugging

```rust
// Temporary debugging (remove before commit)
println!("DEBUG: packet = {:?}", packet);
eprintln!("ERROR: flow_key = {}", flow_key);

// Better: use log macros
log::debug!("packet = {:?}", packet);
```

### Run Single Test with Debugger (GDB)

```bash
# Compile test in debug mode
cargo test -p rustiflow test_cic_extraction -- --nocapture --exact

# Run with gdb
rust-gdb -- ./target/debug/deps/rustiflow-HASH test_cic_extraction
```

GDB commands:
```
(gdb) break main           # Set breakpoint
(gdb) run                  # Start execution
(gdb) next                 # Step to next line
(gdb) print variable       # Print variable
(gdb) continue             # Continue execution
(gdb) quit                 # Exit debugger
```

### Inspect Data Structures

```rust
// Use Debug output
let flow_key = FlowKey::from_packet(&packet);
eprintln!("FlowKey: {:#?}", flow_key);

// Pretty print with serde
let json = serde_json::to_string_pretty(&flow_key)?;
println!("{}", json);
```

### Performance Profiling

```bash
# Build with profiling info
cargo build --release

# Run with perf (Linux only)
perf record -g ./target/release/rustiflow realtime eth0
perf report

# Generate flame graph
cargo install flamegraph
cargo flamegraph --bin rustiflow
# Opens flamegraph.svg
```

---

## FAQ & Troubleshooting

### Q: "error: could not compile `rustiflow`"

**Causes**:
1. **Missing dependencies**: `sudo apt install libpcap-dev`
2. **Wrong Rust version**: `rustup update stable`
3. **Missing eBPF linker**: `cargo install bpf-linker`

**Solution**:
```bash
# Verify prerequisites
libpcap-config --version
rustc --version
which bpf-linker

# Clean and rebuild
cargo clean
cargo build
```

### Q: "error: UNIQUE constraint failed: results.experiment_name"

**Cause**: Database conflict when running multiple tests

**Solution**: Tests already use unique identifiers. If this occurs:
```bash
# Delete old test database
rm -f /tmp/test_*.db

# Run test again
cargo test -p rustiflow test_name
```

### Q: "permission denied" when running real-time capture

**Cause**: eBPF requires root privileges

**Solution**:
```bash
# Run with sudo
sudo ./target/release/rustiflow realtime eth0

# Or: run entire terminal as root
sudo -s
./target/release/rustiflow realtime eth0
```

### Q: Tests pass locally but fail in CI

**Common causes**:
1. **Race conditions**: Tests modify shared state
2. **File paths**: Hardcoded paths don't exist in CI
3. **Timeouts**: Tests too slow for CI environment

**Debug**:
```bash
# Run tests in parallel (like CI does)
cargo test -p rustiflow -- --test-threads=1

# Run with CI-like environment
docker run --rm -v $(pwd):/workspace rust:latest bash -c "cd /workspace && cargo test"
```

### Q: How do I profile memory usage?

**Using valgrind** (Linux):
```bash
# Install valgrind
sudo apt install valgrind

# Run with memory profiler
valgrind --leak-check=full ./target/release/rustiflow pcap /path/to/file.pcap
```

**Using heaptrack** (better UI):
```bash
sudo apt install heaptrack

heaptrack ./target/release/rustiflow pcap /path/to/file.pcap
heaptrack_gui heaptrack.rustiflow.*.gz
```

### Q: How do I add a dependency?

```bash
# Add to Cargo.toml
vim RustiFlow/Cargo.toml

# Or use cargo
cd RustiFlow
cargo add serde_json

# Then test
cargo test
```

### Q: How do I run benchmarks?

```bash
# Run ignored benchmarks
cargo test -p rustiflow bench_ -- --nocapture --ignored

# Run single benchmark
cargo test -p rustiflow bench_experiment_creation -- --nocapture --ignored

# Generates detailed reports in target/criterion/
```

---

## Next Steps

Now that you're set up:

1. **Read the Architecture Guide** (`docs/ARCHITECTURE.md`) to understand component interactions
2. **Run the test suite** to verify your setup: `cargo test -p rustiflow`
3. **Try adding a small feature** (e.g., new output format) to get familiar with the workflow
4. **Check out open issues** for tasks that need help
5. **Join discussions** on the research focus: IDS-RustiFlow integration

---

## Getting Help

- **Architecture questions**: Read `docs/ARCHITECTURE.md` and `RustiFlow/CLAUDE.md`
- **Build errors**: Check `docs/ERROR_HANDLING.md` and `BUILD.md`
- **Code review**: See contribution workflow section above
- **Performance issues**: Refer to performance characteristics in architecture guide
- **Integration questions**: See IDS integration section in architecture guide

---

## Resources

- **Main documentation**: `docs/ARCHITECTURE.md`
- **Build guide**: `BUILD.md`
- **Error handling**: `docs/ERROR_HANDLING.md`
- **Research context**: `CLAUDE.md`, `AGENTS.md`
- **Implementation plans**: Check git history for Phase 1-5 work

---

**Welcome to RustiFlow! We're excited to have you contribute.** 🎉

---

**Document Version**: 1.0  
**Last Updated**: 2026-04-19  
**Maintained by**: RustiFlow Research Team
