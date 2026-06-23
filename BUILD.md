# BUILD.md - Build Instructions for tesis-research

This document provides comprehensive build instructions, prerequisites, and troubleshooting for all components in the tesis-research monorepo.

**Phase 1 Edition**: Updated with unified CI/CD patterns and error handling framework.

## Quick Start

- **RustiFlow (Recommended)**: Jump to [RustiFlow Build](#rustflow-build) section
- **Argus System**: See [Argus Server & Clients](#argus-server--clients) section
- **XDP/eBPF Components**: See [XDP/eBPF Programs](#xdpebpf-programs) section

```bash
# One-command full build and test (if Makefile available)
make check

# Or individually:
make build    # Build all components
make test     # Run all tests
make lint     # Lint all code
make clean    # Clean build artifacts
```

## Components Overview

### 1. RustiFlow (Rust/eBPF) - Recommended

**Location:** `RustiFlow/`

**Description:** Modern Rust-based network traffic feature extraction using eBPF (Aya library) for high-performance packet processing.

**Prerequisites:**
- Rust toolchain (stable + nightly with rust-src component)
- libpcap-dev
- clang/LLVM
- Linux kernel 5.8+ (for eBPF)
- bpf-linker (`cargo install bpf-linker`)

**Installation (macOS/Linux):**
```bash
# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
rustup install nightly
rustup component add rust-src --toolchain nightly

# Install system dependencies (Ubuntu/Debian)
sudo apt-get update
sudo apt-get install -y libpcap-dev clang llvm

# Install bpf-linker
cargo install bpf-linker
```

**Build:**
```bash
cd RustiFlow

# Build release binary
cargo build --release

# Or build eBPF programs only
cargo xtask ebpf-ipv4
cargo xtask ebpf-ipv6

# Build user space application
cargo build --release
```

**Run:**
```bash
# Real-time capture with CIC feature set
sudo ./target/release/rustiflow realtime eth0 cic --active-timeout 3600 --idle-timeout 120

# Process PCAP file
./target/release/rustiflow pcap /path/to/file.pcap basic -o csv --export-path output.csv

# Interactive TUI
./target/release/rustiflow

# With logging
RUST_LOG=info cargo xtask run -- realtime eth0 cic
RUST_LOG=debug cargo xtask run -- pcap /path/to/file.pcap basic
```

**Testing:**
```bash
cd RustiFlow

# Run all unit tests
cargo test --lib

# Run specific test
cargo test --lib test_flow_table

# Run tests with output
cargo test --lib -- --nocapture

# Run with logging
RUST_LOG=debug cargo test --lib -- --nocapture
```

**Troubleshooting:**

| Issue | Solution |
|-------|----------|
| `error: cannot find -lbpf` | Install `libbpf-dev`: `sudo apt-get install libbpf-dev` |
| `error: unexpected token: '::'` | Update Rust: `rustup update` |
| `eBPF program compilation failed` | Verify kernel supports eBPF: `uname -r` (need 5.8+) |
| `Permission denied when running` | Use sudo: `sudo ./target/release/rustiflow realtime eth0 cic` |
| `packet capture not working` | Check interface exists: `ip link show eth0` |

**Build Output:**
- `target/release/rustiflow` - Main binary
- eBPF programs in `target/bpfel-unknown-none/release/`

---

### 2. Security Testbed (Docker/Python)

**Location:** `sec-testbed/`

**Description:** Comprehensive security testing environment with Docker containerization, traffic generation, attack scenarios, and IDS pipeline integration.

**Prerequisites:**
- Docker & Docker Compose 2.0+
- Python 3.10+
- tcpreplay (for traffic replay)
- Optional: NFD/MLflow (for experiment tracking)

**Installation:**
```bash
# Ubuntu/Debian
sudo apt-get update
sudo apt-get install -y docker.io docker-compose python3 tcpreplay

# Add user to docker group (avoid using sudo)
sudo usermod -aG docker $USER
newgrp docker

# Verify installation
docker --version
docker compose version
```

**Build & Setup:**
```bash
cd sec-testbed

# Initialize environment
make init

# Build all Docker containers
docker compose build

# Or use Make target
make start  # Starts standard configuration
```

**Run:**
```bash
# Start testbed
make start

# Stop testbed
make stop

# View logs
make logs

# Run attack
make attack-interactive
make attack-automated

# Run IDS experiments
make experiment EXPERIMENT_NAME=test IDS_FEATURE_SET=cic

# View status
make ids-status
```

**Testing:**
```bash
# Validate compose file
docker compose config

# Health checks
docker compose ps
docker compose exec monitor pgrep rustiflow

# Run quick test
make experiment-quick
```

**Troubleshooting:**

| Issue | Solution |
|-------|----------|
| `docker: permission denied` | Add user to docker group: `sudo usermod -aG docker $USER` |
| `Port already in use` | Change port in .env: `MONITOR_PORT=8081` |
| `Out of disk space` | Clean up: `make clean` or `docker system prune` |
| `IDS not starting` | Check logs: `make logs \| grep monitor` |
| `RustiFlow crashing` | Verify kernel eBPF support, check dmesg |

**Build Output:**
- Docker images: `sec-testbed-*`
- Data directories: `data/{captures,analysis,ids_results,experiments}`
- Logs: `data/monitor_logs/`

---

### 3. CBR Research (Python/ML)

**Location:** `CBR_Research/`

**Description:** Machine learning and network monitoring research code for continuous behavior reasoning.

**Prerequisites:**
- Python 3.10+
- Poetry (package manager)
- Optional: CUDA (for GPU acceleration)

**Installation:**
```bash
# Install Poetry
curl -sSL https://install.python-poetry.org | python3 -

# Install dependencies
cd CBR_Research
poetry install

# Activate virtual environment
poetry shell
```

**Build:**
```bash
cd CBR_Research

# Install dependencies
poetry install

# Optional: Install with optional extras
poetry install --extras "notebook"
```

**Run:**
```bash
poetry run python -m cbr_research.notebook.test_serving
poetry run pytest
```

**Testing:**
```bash
# Run tests (if configured)
cd CBR_Research
poetry run pytest cbr_research/test_*.py

# Or with pytest directly (if installed)
python3 -m pytest cbr_research/test_*.py -v
```

**Troubleshooting:**

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError: torch` | Install dependencies: `poetry install` |
| `Python version mismatch` | Use correct version: `poetry env use python3.10` |
| `Poetry not found` | Install: `curl -sSL https://install.python-poetry.org \| python3 -` |

**Build Output:**
- Virtual environment in `.venv/`
- Build artifacts in `build/`

---

## Unified Build Targets

### Build
```bash
# Build all components
make build

# Build individual component
make build-rustiflow
make build-python-check
```

### Test
```bash
# Run all tests
make test

# Run individual component tests
make test-rustiflow
make test-python
```

### Lint
```bash
# Lint all code
make lint

# Lint individual component
make lint-rustiflow
make lint-python
```

### Clean
```bash
# Remove build artifacts
make clean

# Deep clean (remove dependencies too)
make distclean
```

### Development
```bash
# Run full CI-like check (lint, build, test)
make check

# Format all code
make fmt
make fmt-rust
make fmt-python

# Display component info
make info

# View documentation
make docs
```

---

## Dependency Matrix

See `DEPENDENCY_MATRIX.md` for detailed component interdependencies and build order.

### Build Order (if building manually)
1. **RustiFlow** (Rust/eBPF) - No external monorepo dependencies
2. **Security Testbed** (Docker) - Can use RustiFlow if available
3. **CBR Research** (Python) - Standalone, no monorepo dependencies

---

## Continuous Integration

GitHub Actions workflow (`.github/workflows/ci.yml`) runs on:
- `push` to `main` or `develop` branches
- `pull_request` to `main` or `develop` branches

**Jobs:**
- **RustiFlow**: Build + test + clippy linting
- **Python Lint**: Syntax checks for Python components
- **Security Testbed**: Validation of Docker and Python scripts
- **Documentation Checks**: Verify key files exist and build targets available
- **Summary**: Final reporting of test results

**Artifacts:**
- Test results and logs uploaded for 30 days
- Build cache maintained for faster subsequent runs

---

## Environment-Specific Notes

### macOS
- Install Rust: `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`
- Install system deps: `brew install libpcap llvm`
- Docker Desktop: Requires native network access for eBPF (may not work with all eBPF features)

### Ubuntu/Debian
```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential \
  libpcap-dev \
  python3-dev \
  cargo \
  rustc \
  clang \
  llvm \
  docker.io \
  docker-compose
```

### CentOS/RHEL
```bash
sudo yum groupinstall -y "Development Tools"
sudo yum install -y \
  libpcap-devel \
  python3-devel \
  cargo \
  rustc \
  clang \
  llvm \
  docker \
  docker-compose
```

---

## Performance Notes

### RustiFlow Build Times
- Initial build: ~5-10 minutes (includes eBPF compilation)
- Incremental build: ~30 seconds
- Test suite: ~2-3 minutes

### Security Testbed Build Times
- Docker image build: ~10-15 minutes (first time)
- Subsequent builds: ~2-3 minutes (with cache)
- Container startup: ~30 seconds

### CI/CD Pipeline Times
- Full pipeline: ~15-20 minutes
- With caching: ~8-10 minutes
- RustiFlow alone: ~8-10 minutes

---

## Common Issues & Solutions

### General

**Issue:** Make target doesn't exist
```bash
# Solution: Show available targets
make help
```

**Issue:** Permission denied on build
```bash
# Solution: Check file permissions
ls -la Makefile
chmod +x Makefile  # if needed
```

### Rust/RustiFlow

**Issue:** `error: linker 'cc' not found`
```bash
# Ubuntu/Debian solution
sudo apt-get install -y build-essential

# macOS solution
xcode-select --install
```

**Issue:** eBPF compilation fails
```bash
# Verify kernel support
uname -r  # Need 5.8+

# Check BTF support
cat /boot/config-$(uname -r) | grep CONFIG_DEBUG_INFO_BTF

# If needed, see RustiFlow/fix_btf_error.sh
```

### Docker

**Issue:** `Cannot connect to Docker daemon`
```bash
# Start Docker service
sudo systemctl start docker

# Or ensure user is in docker group
sudo usermod -aG docker $USER
newgrp docker
```

**Issue:** `Disk space issues during build`
```bash
# Clean up Docker
docker system prune -a --volumes

# Check disk space
df -h
```

### Python

**Issue:** `ModuleNotFoundError`
```bash
# Reinstall dependencies
cd CBR_Research && poetry install
```

---

## Contributing

When adding new components or build targets:

1. **Update Makefile** - Add new targets following the existing pattern
2. **Update BUILD.md** - Document prerequisites and build steps
3. **Update .github/workflows/ci.yml** - Add CI job if needed
4. **Update DEPENDENCY_MATRIX.md** - Document any new dependencies
5. **Test locally** - Run `make check` before submitting PR

---

## Next Steps

- See [DEPENDENCY_MATRIX.md](DEPENDENCY_MATRIX.md) for component interdependencies
- See [CLAUDE.md](CLAUDE.md) for architectural overview
- See component-specific documentation in each directory

For questions or issues, refer to the [Troubleshooting](#troubleshooting) section or check component READMEs.
