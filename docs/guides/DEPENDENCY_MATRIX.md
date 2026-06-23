# Dependency Matrix - Thesis Research Monorepo

This document provides a comprehensive view of component dependencies, build order requirements, and inter-component relationships in the tesis-research monorepo.

## Component Overview

| Component | Type | Language | Location | Status |
|-----------|------|----------|----------|--------|
| **RustiFlow** | Network Flow Analysis | Rust/eBPF | `RustiFlow/` | ✅ Active |
| **Security Testbed** | Testing/Experimentation | Docker/Python | `sec-testbed/` | ✅ Active |
| **CBR Research** | ML/Analytics | Python | `CBR_Research/` | ✅ Active |

---

## Dependency Graph

```
┌─────────────────────────────────────────────────────────┐
│                   RustiFlow (Rust/eBPF)                 │
│                                                          │
│  ├─ System: libpcap, clang, LLVM, Linux 5.8+          │
│  ├─ Rust: stable + nightly toolchain                   │
│  ├─ Tools: cargo, rustfmt, clippy, bpf-linker         │
│  └─ No internal monorepo dependencies                  │
└─────────────────────────────────────────────────────────┘
                            │
                            │ (optional: can feed data)
                            ▼
┌─────────────────────────────────────────────────────────┐
│          Security Testbed (Docker/Python)               │
│                                                          │
│  ├─ System: Docker, Docker Compose, tcpreplay          │
│  ├─ Python: 3.10+, pandas, numpy, scikit-learn         │
│  ├─ Optional: RustiFlow (for IDS pipeline)             │
│  └─ IPC: ZeroMQ, Unix sockets                          │
└─────────────────────────────────────────────────────────┘
                            │
                            │ (data source)
                            ▼
┌─────────────────────────────────────────────────────────┐
│         CBR Research (Python/ML)                        │
│                                                          │
│  ├─ Python: 3.10+, torch, scikit-learn, nfstream      │
│  ├─ Tools: Poetry, pytest                              │
│  └─ No internal monorepo dependencies                  │
└─────────────────────────────────────────────────────────┘
```

---

## Component Dependencies

### 1. RustiFlow

**Direct Dependencies:**
- External only (no monorepo dependencies)

**System Dependencies:**
| Dependency | Version | Platform | Purpose |
|------------|---------|----------|---------|
| Rust | 1.70+ | Linux/macOS | Language compiler |
| libpcap | 1.10.4+ | Linux/macOS | Packet capture |
| clang | 6.0+ | Linux/macOS | eBPF compilation |
| LLVM | 6.0+ | Linux/macOS | IR for eBPF |
| Linux kernel | 5.8+ | Linux | eBPF support |
| bpf-linker | latest | Linux/macOS | eBPF linking |

**Build Order:** ✅ Can build standalone (first)

**Optional Integrations:**
- Security Testbed: RustiFlow binary can be used in monitor container
- CBR Research: Flow data can feed ML models

---

### 2. Security Testbed

**Direct Dependencies:**

| Component | Type | Optional | Purpose |
|-----------|------|----------|---------|
| RustiFlow | Binary | ✅ Yes | IDS pipeline in monitor container |
| Argus | Binary/Container | ✅ Yes | Flow monitoring (can substitute RustiFlow) |

**System Dependencies:**
| Dependency | Version | Purpose |
|------------|---------|---------|
| Docker | 20.10+ | Containerization |
| Docker Compose | 2.0+ | Orchestration |
| Python | 3.10+ | Monitor/analysis scripts |
| tcpreplay | 4.3+ | Traffic replay |

**Python Dependencies:**
```
pandas>=2.0.0          # Data manipulation
numpy>=1.24.0          # Numerical computation
scapy>=2.5.0           # Packet manipulation
dpkt>=1.9.8            # Packet parsing
pyshark>=0.6.0         # Wireshark integration
prometheus_client      # Metrics collection
pyzmq>=25.0.0          # IPC (ZeroMQ)
scikit-learn>=1.3.0    # ML models
```

**Build Order:** ✅ Can build standalone, or with RustiFlow

**Data Flow:**
```
Docker Compose Start
  ├─ Monitor container
  │  ├─ Starts RustiFlow (if available)
  │  └─ Starts Python IDS pipeline
  │     └─ Subscribes to RustiFlow via ZMQ
  ├─ Attacker container
  │  └─ Generates network traffic
  └─ Other services (capture, analysis)
```

---

### 3. CBR Research

**Direct Dependencies:**
- External only (no monorepo dependencies)

**Python Dependencies:**
```
torch>=2.2.1              # Deep learning
torchvision>=0.17.1       # Vision models
torchaudio>=2.2.1         # Audio processing
numpy>=1.26.4             # Numerics
scipy>=1.12.0             # Scientific computing
scikit-learn>=1.4.1       # ML utilities
pandas>=2.0.0             # Data frames
matplotlib>=3.8.3         # Visualization
nfstream>=6.5.3           # Network flow features
dvc>=3.55.2               # Data version control
```

**Build Order:** ✅ Can build standalone

**Optional Data Source:**
- RustiFlow output (network flows)
- Security Testbed traffic captures
- External datasets (CICIDS, NSL-KDD, etc.)

---

## Build Order & Dependency Resolution

### Standalone Build (No Inter-Component Dependencies)
```bash
# Any order works - components are independent
make build-rustiflow      # ✅ No dependencies
make build-python-check   # ✅ No dependencies  
```

### Full Monorepo Build
```bash
# Recommended order for full integration:
1. make build-rustiflow       # Core network analysis
2. make build-python-check    # Environment check
3. make test-rustiflow        # Validate RustiFlow
4. make test-python           # Validate Python environment
```

### With Security Testbed Integration
```bash
# Build RustiFlow first (optional, but recommended)
make build-rustiflow

# Then testbed can use it (check /home/dzakirm/Research/tesis-research/sec-testbed for monitor container)
cd sec-testbed
docker compose build

# Start with RustiFlow available to IDS pipeline
docker compose up -d
```

---

## Circular Dependencies

✅ **No circular dependencies detected**

- RustiFlow: Fully independent
- Security Testbed: Can consume RustiFlow output (one-way)
- CBR Research: Can consume from both, but not required
- All dependencies are acyclic

---

## Optional Cross-Component Patterns

### Pattern 1: RustiFlow → Security Testbed
```
RustiFlow (realtime packet analysis)
    ↓
ZeroMQ socket (tcp://localhost:5555)
    ↓
Security Testbed (monitor container)
    ↓
Python IDS pipeline
```

**How to Enable:**
```bash
# Terminal 1: Run RustiFlow with ZMQ output
sudo rustiflow realtime eth0 cic --output zmq --export-path tcp://127.0.0.1:5555

# Terminal 2: Start testbed (will connect to RustiFlow)
cd sec-testbed
make start
```

### Pattern 2: Security Testbed → CBR Research
```
Security Testbed (traffic generation, flow records)
    ↓
CSV/JSON export
    ↓
CBR Research (ML model training/inference)
```

**How to Enable:**
```bash
# In Security Testbed:
make generate-dataset
# Outputs to data/experiments/

# In CBR Research:
poetry run python -m cbr_research.preprocessing.data_processor --input ../sec-testbed/data/
```

### Pattern 3: RustiFlow → CBR Research
```
RustiFlow (feature extraction)
    ↓
CSV output
    ↓
CBR Research (ML model)
```

**How to Enable:**
```bash
# Extract features to CSV
rustiflow pcap traffic.pcap cic -o csv --export-path features.csv

# Use in CBR Research
poetry run python -m cbr_research.model.inference --features features.csv
```

---

## Compatibility Matrix

| From | To | Direct | IPC | Via File | Notes |
|------|----|---------|----|----------|-------|
| RustiFlow | Sec Testbed | ✅ Binary | ✅ ZMQ | ✅ CSV | Monitor container can call RustiFlow binary |
| Sec Testbed | CBR Research | ❌ | ❌ | ✅ JSON | Data export via `make generate-dataset` |
| CBR Research | RustiFlow | ❌ | ❌ | ❌ | One-way integration (research → analysis) |
| Sec Testbed | RustiFlow | ✅ Binary | ✅ IPC | ✅ PCAP | Testbed can capture data for RustiFlow |

---

## Version Compatibility

### Rust Ecosystem
```
RustiFlow:
  ├─ MSRV (Minimum Supported Rust Version): 1.70
  ├─ Tested: 1.75+
  ├─ Nightly required for: eBPF compilation
  └─ bpf-linker: latest recommended
```

### Python Ecosystem
```
Security Testbed:
  ├─ Python: 3.10+
  ├─ Key deps: pandas 2.0+, scikit-learn 1.3+
  └─ Docker Python: 3.10 in container

CBR Research:
  ├─ Python: 3.10+
  ├─ Key deps: torch 2.2+, nfstream 6.5+
  └─ Poetry: 1.5+ recommended
```

### System Requirements
```
Kernel:           5.8+ (for eBPF)
Docker:           20.10+ (for Testbed)
Build tools:      GCC/Clang 6.0+ (for eBPF)
Packet capture:   libpcap 1.10.4+
```

---

## Build Configuration

### Parallel Building
✅ All components can be built in parallel (no blocking dependencies)

```bash
# Parallel build (all at once)
make build

# Sequential build (if issues occur)
make build-rustiflow && \
make test-rustiflow && \
make test-python
```

### Incremental Builds
- **RustiFlow**: Cargo handles incremental compilation
- **Python components**: No build step (interpreted)
- **Docker**: Compose uses layer caching

### CI/CD Caching
GitHub Actions workflow (`ci.yml`) includes:
- Rust dependency caching (Swatinem/rust-cache)
- Docker layer caching (built-in)
- Artifact storage (test results, 30 days)

---

## Failure Handling

### RustiFlow Build Fails
- ✅ CI continues (non-blocking for other jobs)
- ❌ `make build` stops (it's the first target)
- **Fix**: Check `BUILD.md` troubleshooting section

### Python Tests Fail
- ✅ CI continues (non-blocking)
- ⚠️ `make test-python` reports issues but doesn't stop
- **Fix**: Check individual component requirements

### Security Testbed Validation Fails
- ✅ CI continues (non-blocking)
- ⚠️ Docker validation is informational only
- **Fix**: Verify Docker installation

### Documentation Missing
- ❌ CI fails if key files missing (BLOCKING)
- **Fix**: See `.github/workflows/ci.yml` checks job

---

## Extension Points

### Adding New Components

**Checklist:**
- [ ] Create component directory: `ComponentName/`
- [ ] Add build target to `Makefile`
- [ ] Add CI job to `.github/workflows/ci.yml`
- [ ] Document in `BUILD.md`
- [ ] Update this file (`DEPENDENCY_MATRIX.md`)
- [ ] Add test target if applicable

**Template Makefile Entry:**
```makefile
build-newcomponent: ## Build NewComponent
	@echo "🔨 Building NewComponent..."
	@cd NewComponentDir && make build 2>&1 || { echo "❌ Build failed"; exit 1; }
	@echo "✅ NewComponent built"

test-newcomponent: ## Test NewComponent
	@echo "🧪 Testing NewComponent..."
	@cd NewComponentDir && make test 2>&1 || { echo "❌ Tests failed"; exit 1; }
	@echo "✅ NewComponent tests passed"
```

### Adding New Dependencies

**For RustiFlow (Rust):**
1. Add to `Cargo.toml`
2. Document in `BUILD.md` prerequisites
3. Update this file

**For Python Components:**
1. Add to `requirements.txt` or `pyproject.toml`
2. Update `BUILD.md`
3. Update this file

---

## Documentation References

- **BUILD.md** - Detailed build instructions per component
- **CLAUDE.md** - Architecture and component overview
- **RustiFlow/CLAUDE.md** - RustiFlow-specific architecture
- **sec-testbed/README.md** - Testbed documentation
- **CBR_Research/** - ML research documentation

---

## Maintenance & Updates

### Dependency Updates
- Rust crates: `cargo update` in RustiFlow/
- Python deps: `poetry update` in CBR_Research/
- Docker images: Recreate with `docker compose build --no-cache`

### Breaking Changes
- Document in CHANGELOG.md
- Update BUILD.md and this file
- Update CI/CD workflow if needed

### CI/CD Updates
- Modify `.github/workflows/ci.yml`
- Test locally with `act` (GitHub Actions local runner)
- Verify all jobs pass before merging

---

## Related Documents

- See **BUILD.md** for step-by-step build instructions
- See **.github/workflows/ci.yml** for CI/CD configuration
- See **Makefile** for build target implementation
- See **CLAUDE.md** for architectural decisions
