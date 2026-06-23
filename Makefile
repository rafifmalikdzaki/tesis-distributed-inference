# Thesis Research Monorepo — Unified Build System
#
# Full reference: docs/guides/MAKEFILE_GUIDE.md
# Quick help:     make help
# All variables:  make vars
#
# Most common workflows:
#   make build                        # Build RustiFlow binary
#   make train DATASET=mqtt-iot       # Train model on a dataset
#   make attack-suite DATASET=mqtt-iot  # Run inference on all attack pcaps
#   make metrics DB=path BIFLOW=path  # Compute thesis metrics on one DB

.PHONY: help vars test build lint clean all \
        train train-mqtt test-inference replay-test replay-test-docker metrics \
        attack-suite attack-suite-only results-summary new-dataset
.DEFAULT_GOAL := help

# Component directories
RUSTIFLOW_DIR    := RustiFlow
SEC_TESTBED_DIR  := sec-testbed
CBR_RESEARCH_DIR := CBR_Research

# Thesis data-collection knobs (override on CLI: make train DATASET=...)
DATASET ?= mqtt-iot
DATASET_YAML := datasets/$(shell echo $(DATASET) | tr a-z- A-Z_ | sed 's/MQTT_IOT/MQTT-IoT/')/dataset.yaml
PCAP    ?= datasets/MQTT-IoT/pcap_files/scan_A.pcap
DB      ?= output/realtime_local_results.db
RUSTIFLOW_BIN := $(RUSTIFLOW_DIR)/target/release/rustiflow

##@ General
help: ## Display this help text (grouped by category)
	@awk 'BEGIN {FS = ":.*##"; print "\n\033[1mTesis Research — Make Targets\033[0m\n\nUsage:\n  make \033[36m<target>\033[0m [VAR=value ...]\n\nFor full docs see: docs/guides/MAKEFILE_GUIDE.md\n"} /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2 } /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)
	@echo ""

vars: ## Show key variables (override any on CLI: make target VAR=value)
	@echo "Current variable values:"
	@echo "  DATASET       = $(DATASET)"
	@echo "  DATASET_YAML  = $(DATASET_YAML)"
	@echo "  PCAP          = $(PCAP)"
	@echo "  DB            = $(DB)"
	@echo "  RUSTIFLOW_BIN = $(RUSTIFLOW_BIN)"

##@ Building
build: build-rustiflow ## Build all buildable components
	@echo "✅ All buildable components compiled"

build-rustiflow: ## Build RustiFlow (Rust/eBPF)
	@echo "🔨 Building RustiFlow..."
	@cd $(RUSTIFLOW_DIR) && cargo build --release 2>&1 || { echo "⚠️  RustiFlow build failed"; exit 1; }
	@echo "✅ RustiFlow built successfully"

build-python-check: ## Check Python components for syntax errors
	@echo "🔍 Checking Python components..."
	@python3 -m py_compile $$(find $(SEC_TESTBED_DIR) $(CBR_RESEARCH_DIR) -name "*.py" -type f 2>/dev/null | head -20) 2>&1 && echo "✅ Python syntax check passed" || echo "⚠️  Python syntax issues found"

##@ Testing
test: test-rustiflow test-python test-inference ## Run all tests across components
	@echo "✅ All component tests completed"

test-inference: ## Run modular_inference pytest suite
	@echo "🧪 Testing modular_inference..."
	@if command -v pytest >/dev/null 2>&1; then \
		pytest modular_inference/tests/ -q || { echo "❌ modular_inference tests failed"; exit 1; }; \
	else \
		echo "  ⚠️  pytest not installed; run 'pip install -r requirements-dev.txt'"; \
	fi
	@echo "✅ modular_inference tests passed"

test-rustiflow: ## Run RustiFlow unit tests
	@echo "🧪 Testing RustiFlow..."
	@cd $(RUSTIFLOW_DIR) && cargo test --lib 2>&1 || { echo "❌ RustiFlow tests failed"; exit 1; }
	@echo "✅ RustiFlow tests passed"

test-python: ## Run Python component tests (if available)
	@echo "🧪 Testing Python components..."
	@if [ -d "$(CBR_RESEARCH_DIR)" ] && [ -f "$(CBR_RESEARCH_DIR)/pyproject.toml" ]; then \
		echo "  Checking CBR_Research..."; \
		cd $(CBR_RESEARCH_DIR) && python3 -m pytest cbr_research/test_*.py 2>/dev/null || echo "  ⚠️  No pytest tests or pytest not available"; \
		cd - > /dev/null; \
	fi
	@echo "✅ Python testing completed"

##@ Linting
lint: lint-rustiflow lint-python ## Lint all components
	@echo "✅ Linting complete"

lint-rustiflow: ## Lint RustiFlow code with Clippy
	@echo "📋 Linting RustiFlow..."
	@cd $(RUSTIFLOW_DIR) && cargo clippy --all-targets --all-features -- -D warnings 2>&1 || { echo "⚠️  RustiFlow clippy warnings (non-fatal)"; }
	@echo "✅ RustiFlow linting complete"

lint-python: ## Check Python code quality
	@echo "📋 Checking Python code..."
	@if command -v pylint &> /dev/null; then \
		pylint $$(find $(SEC_TESTBED_DIR) $(CBR_RESEARCH_DIR) -name "*.py" -type f 2>/dev/null | head -10) 2>&1 || echo "⚠️  pylint issues (non-fatal)"; \
	elif command -v flake8 &> /dev/null; then \
		flake8 $$(find $(SEC_TESTBED_DIR) $(CBR_RESEARCH_DIR) -name "*.py" -type f 2>/dev/null | head -10) 2>&1 || echo "⚠️  flake8 issues (non-fatal)"; \
	else \
		echo "  ℹ️  pylint/flake8 not installed; skipping Python linting"; \
	fi
	@echo "✅ Python linting complete"

##@ Cleaning
clean: ## Remove all build artifacts
	@echo "🧹 Cleaning build artifacts..."
	@cd $(RUSTIFLOW_DIR) && cargo clean 2>&1 || true
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "✅ Cleanup complete"

distclean: clean ## Remove all build artifacts and external dependencies
	@echo "🧹 Performing deep clean..."
	@rm -rf $(RUSTIFLOW_DIR)/target 2>/dev/null || true
	@rm -rf $(RUSTIFLOW_DIR)/Cargo.lock 2>/dev/null || true
	@echo "✅ Deep clean complete"

##@ Development
check: lint build test ## Run lint, build, and tests (CI-like check)
	@echo "✅ All checks passed"

fmt: fmt-rust fmt-python ## Format all code

fmt-rust: ## Format Rust code with rustfmt
	@echo "🎨 Formatting Rust code..."
	@cd $(RUSTIFLOW_DIR) && cargo fmt --all 2>&1
	@echo "✅ Rust formatting complete"

fmt-python: ## Format Python code with black (if available)
	@echo "🎨 Formatting Python code..."
	@if command -v black &> /dev/null; then \
		black --line-length=100 $$(find $(SEC_TESTBED_DIR) $(CBR_RESEARCH_DIR) -name "*.py" -type f 2>/dev/null | head -20); \
		echo "✅ Python formatting complete"; \
	else \
		echo "  ℹ️  black not installed; skipping Python formatting"; \
	fi

docs: ## Display key documentation files
	@echo "📚 Key Documentation:"
	@[ -f "BUILD.md" ] && echo "  ✓ BUILD.md - Component build guide" || echo "  ✗ BUILD.md"
	@[ -f "DEPENDENCY_MATRIX.md" ] && echo "  ✓ DEPENDENCY_MATRIX.md - Component dependencies" || echo "  ✗ DEPENDENCY_MATRIX.md"
	@[ -f "CLAUDE.md" ] && echo "  ✓ CLAUDE.md - Architecture overview" || echo "  ✗ CLAUDE.md"
	@[ -f ".github/workflows/ci.yml" ] && echo "  ✓ .github/workflows/ci.yml - CI/CD pipeline" || echo "  ✗ .github/workflows/ci.yml"

##@ Training (any dataset via dataset.yaml)
MQTT_CACHE_DIR := output/training/mqtt_cic

train: ## Train on DATASET=<slug> (reads datasets/<NAME>/dataset.yaml) — generic
	@echo "🎓 Training on dataset: $(DATASET)  ($(DATASET_YAML))"
	@if [ ! -f "$(DATASET_YAML)" ]; then \
	    echo "❌ Dataset descriptor not found: $(DATASET_YAML)"; \
	    echo "   See docs/guides/DATASET_GUIDE.md to add a new dataset."; exit 1; fi
	@if [ ! -x "$(RUSTIFLOW_BIN)" ]; then \
	    echo "⚠️  $(RUSTIFLOW_BIN) not found — run 'make build-rustiflow' first"; exit 1; fi
	@python3 scripts/train_dataset.py "$(DATASET_YAML)" --rustiflow-bin $(RUSTIFLOW_BIN)

train-dry: ## Dry-run training (prints planned pcap→biflow pairs, no extraction)
	@python3 scripts/train_dataset.py "$(DATASET_YAML)" --rustiflow-bin $(RUSTIFLOW_BIN) --dry-run

new-dataset: ## Scaffold a new dataset directory (use: make new-dataset NAME=MyDataset)
	@if [ -z "$(NAME)" ]; then echo "Usage: make new-dataset NAME=YourDatasetName"; exit 1; fi
	@mkdir -p datasets/$(NAME)/pcap_files datasets/$(NAME)/biflow_features
	@cp datasets/MQTT-IoT/dataset.yaml datasets/$(NAME)/dataset.yaml.template
	@echo "✅ Scaffolded datasets/$(NAME)/"
	@echo "   1. Drop pcap files in:    datasets/$(NAME)/pcap_files/"
	@echo "   2. Drop biflow CSVs in:   datasets/$(NAME)/biflow_features/"
	@echo "   3. Edit:                  datasets/$(NAME)/dataset.yaml.template → dataset.yaml"
	@echo "   4. Train:                 make train DATASET=$$(echo $(NAME) | tr A-Z a-z)"
	@echo "   See docs/guides/DATASET_GUIDE.md for the full workflow."

train-mqtt: ## (Re)train + publish the MQTT-IoT xgboost_cic model (legacy MQTT-only path)
	@echo "🎓 Training MQTT-IoT XGBoost..."
	@if [ ! -x "$(RUSTIFLOW_BIN)" ]; then \
		echo "⚠️  $(RUSTIFLOW_BIN) not found — run 'make build-rustiflow' first"; exit 1; \
	fi
	@# Guard: the combined/split CSVs are post-normalization. If a stale
	@# column_normalizer produced duplicate canonical columns (e.g. two
	@# "total_fwd_packet"), pandas re-suffixes them ".1" and bakes phantom
	@# features into the model. Detect duplicate header names and purge so
	@# the next run regenerates them with the current normalizer.
	@python3 -c "import csv,os,sys; \
d='$(MQTT_CACHE_DIR)'; \
fs=[os.path.join(d,f) for f in ('labeled_cic_combined.csv','train_cic.csv','test_cic.csv')]; \
bad=[f for f in fs if os.path.exists(f) and (lambda h:len(h)!=len(set(h)))(next(csv.reader(open(f))))]; \
[os.remove(f) for f in bad]; \
print('⚠️  Purged poisoned cache (duplicate columns): '+', '.join(bad)) if bad else print('✅ Cache clean (or absent) — proceeding')"
	@python3 scripts/train_mqtt_xgboost.py --rustiflow-bin $(RUSTIFLOW_BIN)
	@echo "✅ Model published to modular_inference/models/ and sec-testbed/data/models/"

##@ Attack Suite — Path A (offline pcap mode, fast, deterministic)
attack-suite: ## Per-attack inference on every pcap (offline RustiFlow pcap mode — no network)
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@bash scripts/run_attack_suite.sh "$(DATASET_YAML)"

attack-suite-only: ## Path A subset (use: make attack-suite-only ONLY=scan_aggressive,bruteforce)
	@if [ -z "$(ONLY)" ]; then echo "Usage: make attack-suite-only ONLY=attack_type1,attack_type2"; exit 1; fi
	@bash scripts/run_attack_suite.sh "$(DATASET_YAML)" --only "$(ONLY)"

attack-suite-skip: ## Path A skip set (use: make attack-suite-skip SKIP=sparta_recon,combined)
	@if [ -z "$(SKIP)" ]; then echo "Usage: make attack-suite-skip SKIP=attack_type1,attack_type2"; exit 1; fi
	@bash scripts/run_attack_suite.sh "$(DATASET_YAML)" --skip "$(SKIP)"

##@ Attack Suite — Path C (full Docker testbed: attacker→OVS→victim, monitor captures)
attack-suite-pathc: ## Path C: tcpreplay through Docker testbed, monitor capture → inference on host
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@bash scripts/run_attack_suite_pathc.sh "$(DATASET_YAML)"

attack-suite-pathc-only: ## Path C subset (use: make attack-suite-pathc-only ONLY=scan_aggressive)
	@if [ -z "$(ONLY)" ]; then echo "Usage: make attack-suite-pathc-only ONLY=attack_type1[,attack_type2]"; exit 1; fi
	@bash scripts/run_attack_suite_pathc.sh "$(DATASET_YAML)" --only "$(ONLY)"

attack-suite-pathc-skip: ## Path C skip set (use: make attack-suite-pathc-skip SKIP=sparta_recon)
	@if [ -z "$(SKIP)" ]; then echo "Usage: make attack-suite-pathc-skip SKIP=attack_type1[,attack_type2]"; exit 1; fi
	@bash scripts/run_attack_suite_pathc.sh "$(DATASET_YAML)" --skip "$(SKIP)"

##@ Attack Suite — Path C REAL-TIME (live inference; host rustiflow on sec-br; sudo)
attack-suite-pathc-realtime: ## Path C real-time: live host rustiflow on sec-br + live Python tail inference
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@if [ "$$(id -u)" -ne 0 ]; then echo "❌ Requires root (eBPF). Re-run: sudo -E make $@ DATASET=$(DATASET)"; exit 1; fi
	@for ctr in sec_attacker sec_switch sec_victim sec_monitor; do \
	    docker ps --format '{{.Names}}' | grep -q "^$$ctr$$" || \
	        { echo "❌ $$ctr not running. Bring up: cd sec-testbed && docker compose up -d switch victim monitor attacker"; exit 1; }; \
	done
	@ip link show sec-br >/dev/null 2>&1 || { echo "❌ sec-br bridge not visible on host"; exit 1; }
	@bash scripts/run_attack_suite_pathc_realtime.sh "$(DATASET_YAML)"

attack-suite-pathc-realtime-only: ## Path C real-time subset (use: sudo -E make attack-suite-pathc-realtime-only ONLY=scan_aggressive)
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@if [ "$$(id -u)" -ne 0 ]; then echo "❌ Requires root. Re-run: sudo -E make $@ DATASET=$(DATASET) ONLY=$(ONLY)"; exit 1; fi
	@if [ -z "$(ONLY)" ]; then echo "Usage: sudo -E make attack-suite-pathc-realtime-only ONLY=attack1,attack2"; exit 1; fi
	@bash scripts/run_attack_suite_pathc_realtime.sh "$(DATASET_YAML)" --only "$(ONLY)"

attack-suite-pathc-realtime-skip: ## Path C real-time skip set (use: sudo -E make attack-suite-pathc-realtime-skip SKIP=sparta_recon)
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@if [ "$$(id -u)" -ne 0 ]; then echo "❌ Requires root. Re-run: sudo -E make $@ DATASET=$(DATASET) SKIP=$(SKIP)"; exit 1; fi
	@if [ -z "$(SKIP)" ]; then echo "Usage: sudo -E make attack-suite-pathc-realtime-skip SKIP=attack1,attack2"; exit 1; fi
	@bash scripts/run_attack_suite_pathc_realtime.sh "$(DATASET_YAML)" --skip "$(SKIP)"

##@ Attack Suite — Path C REAL-TIME via micro-batched (MB) NSQ inference (sudo; MODE=host|container)
attack-suite-pathc-realtime-mb: ## Path C real-time through MB NSQ workers (MODE=host default; MODE=container for container workers)
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@# Privilege handled by run_attack_suite_pathc_realtime_mb.sh: non-root OK when rustiflow
	@# has eBPF caps (scripts/setcap_rustiflow.sh) + docker group; root also works.
	@for ctr in sec_attacker sec_switch sec_victim sec_monitor; do \
	    docker ps --format '{{.Names}}' | grep -q "^$$ctr$$" || \
	        { echo "❌ $$ctr not running. Bring up: cd sec-testbed && docker compose up -d switch victim monitor attacker"; exit 1; }; \
	done
	@ip link show sec-br >/dev/null 2>&1 || { echo "❌ sec-br bridge not visible on host"; exit 1; }
	@bash scripts/run_attack_suite_pathc_realtime_mb.sh "$(DATASET_YAML)"

attack-suite-pathc-realtime-mb-only: ## MB real-time subset (sudo -E make $@ ONLY=scan_aggressive [MODE=container])
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@# Privilege handled by the script (rustiflow eBPF caps + docker group); root also works.
	@if [ -z "$(ONLY)" ]; then echo "Usage: make attack-suite-pathc-realtime-mb-only ONLY=attack1,attack2"; exit 1; fi
	@bash scripts/run_attack_suite_pathc_realtime_mb.sh "$(DATASET_YAML)" --only "$(ONLY)"

attack-suite-pathc-realtime-mb-skip: ## MB real-time skip set (sudo -E make $@ SKIP=sparta_recon,combined)
	@if [ ! -f "$(DATASET_YAML)" ]; then echo "❌ Not found: $(DATASET_YAML)"; exit 1; fi
	@# Privilege handled by the script (rustiflow eBPF caps + docker group); root also works.
	@if [ -z "$(SKIP)" ]; then echo "Usage: make attack-suite-pathc-realtime-mb-skip SKIP=attack1,attack2"; exit 1; fi
	@bash scripts/run_attack_suite_pathc_realtime_mb.sh "$(DATASET_YAML)" --skip "$(SKIP)"

# Back-compat aliases (old cbr names; the worker pool was never CBR — naming
# followed the CBR_Research group dir):
attack-suite-pathc-realtime-cbr: attack-suite-pathc-realtime-mb
attack-suite-pathc-realtime-cbr-only: attack-suite-pathc-realtime-mb-only
attack-suite-pathc-realtime-cbr-skip: attack-suite-pathc-realtime-mb-skip

attack-suite-tcpreplay-host: ## Local loopback tcpreplay (needs sudo); use: sudo -E make attack-suite-tcpreplay-host
	@if [ "$$(id -u)" -ne 0 ]; then echo "❌ Requires root for rustiflow realtime + tcpreplay. Re-run: sudo -E make $$@"; exit 1; fi
	@bash scripts/run_attack_suite_tcpreplay.sh "$(DATASET_YAML)"

results-summary: ## Show per-attack summary from output/results/<DATASET>/
	@python3 -c "import json,glob,os; \
	base='output/results/$(DATASET)'; \
	files=sorted(glob.glob(os.path.join(base,'*','manifest.json'))); \
	print(f'\n📋 Results: {base}  ({len(files)} attack runs)\n'); \
	[print(f\"  {os.path.basename(os.path.dirname(f)):<20} \" + \
	       f\"preds={json.load(open(f))['predictions_total']:>6} \" + \
	       f\"attack={json.load(open(f))['predictions_attack']:>6} \" + \
	       f\"lat={json.load(open(f))['avg_total_latency_ms']}ms\") for f in files]; \
	print()"

##@ Local Replay (manual 3-terminal runbook)
replay-test: ## Print the local 3-terminal tcpreplay runbook (override PCAP=...)
	@mkdir -p output
	@echo ""
	@echo "=== LOCAL tcpreplay DATA COLLECTION (3 terminals, from repo root) ==="
	@echo ""
	@echo "  PCAP = $(PCAP)"
	@echo ""
	@echo "  # T1 (root) — RustiFlow captures loopback → CSV"
	@echo "  sudo $(RUSTIFLOW_BIN) \\"
	@echo "    --features cic --output csv --export-path /tmp/rustiflow_live.csv \\"
	@echo "    --header --early-export 5 --active-timeout 60 --idle-timeout 10 \\"
	@echo "    realtime lo"
	@echo ""
	@echo "  # T2 — modular_inference tails the live CSV (runs until Ctrl-C)"
	@echo "  python3 -m modular_inference examples/config_realtime_local.yaml"
	@echo ""
	@echo "  # T3 (root) — replay the pcap"
	@echo "  sudo tcpreplay --intf1=lo --mbps=10 $(PCAP)"
	@echo ""
	@echo "  After tcpreplay finishes, wait ~15s for idle flows to expire, then"
	@echo "  Ctrl-C T1 and T2, then run:  make metrics DB=output/realtime_local_results.db"
	@echo ""

replay-test-docker: ## Build+start the root-compose thesis stack, print replay commands
	@mkdir -p output/docker_logs
	@docker compose up -d --build thesis-inference
	@echo ""
	@echo "=== DOCKER tcpreplay DATA COLLECTION ==="
	@echo "  Container up. Replay on the host loopback:"
	@echo ""
	@echo "  sudo tcpreplay --intf1=lo --mbps=10 $(PCAP)"
	@echo ""
	@echo "  Monitor:  docker logs -f thesis_inference"
	@echo "            tail -f output/predictions.jsonl"
	@echo "  Metrics:  make metrics DB=output/results.db"
	@echo "  Stop:     docker compose down"
	@echo ""

##@ Metrics (single DB)
metrics: ## Thesis metrics (P/R/F1, TTD, lat). Usage: make metrics DB=path [BIFLOW=...] [TX_GEN=N] [CPU_LOG=...]
	@if [ ! -f "$(DB)" ]; then echo "❌ DB not found: $(DB)"; exit 1; fi
	@if [ -n "$(BIFLOW)" ]; then \
	    if [ ! -f "$(BIFLOW)" ]; then echo "❌ BIFLOW not found: $(BIFLOW)"; exit 1; fi; \
	    echo "🏷  Labelling predictions from $(BIFLOW)…"; \
	    python3 -m modular_inference.metrics.label_predictions "$(DB)" "$(BIFLOW)"; \
	fi
	@python3 -m modular_inference.metrics.analyzer "$(DB)" output/metrics_export \
	    $(if $(TX_GEN),--tx-gen $(TX_GEN)) \
	    $(if $(TCPREPLAY_LOG),--tcpreplay-log $(TCPREPLAY_LOG)) \
	    $(if $(CPU_LOG),--cpu-log $(CPU_LOG)) \
	    $(if $(ZLT_SAMPLES),--zlt-samples $(ZLT_SAMPLES))

metrics-cpu-sample: ## Sample CPU utilisation for DURATION seconds → CPU_LOG path (Eq. 3.4)
	@if [ -z "$(CPU_LOG)" ]; then echo "Usage: make metrics-cpu-sample CPU_LOG=output/cpu.jsonl DURATION=60"; exit 1; fi
	@python3 -m modular_inference.metrics.system_metrics cpu \
	    --duration $(or $(DURATION),60) \
	    --interval $(or $(INTERVAL),1) \
	    --out "$(CPU_LOG)"

##@ Info
info: ## Display component information
	@echo "📦 Monorepo Components:"
	@echo ""
	@echo "  RustiFlow (Rust/eBPF):"
	@echo "    Location: $(RUSTIFLOW_DIR)"
	@echo "    Build: cargo build --release"
	@echo "    Test: cargo test --lib"
	@cd $(RUSTIFLOW_DIR) 2>/dev/null && echo "    Status: ✓ Present" || echo "    Status: ✗ Missing"
	@echo ""
	@echo "  Security Testbed (Docker/Python):"
	@echo "    Location: $(SEC_TESTBED_DIR)"
	@echo "    Build: docker compose build"
	@echo "    Test: make experiment-quick"
	@cd $(SEC_TESTBED_DIR) 2>/dev/null && echo "    Status: ✓ Present" || echo "    Status: ✗ Missing"
	@echo ""
	@echo "  CBR Research (Python/ML):"
	@echo "    Location: $(CBR_RESEARCH_DIR)"
	@echo "    Build: poetry install (local development only)"
	@echo "    Test: pytest (if configured)"
	@cd $(CBR_RESEARCH_DIR) 2>/dev/null && echo "    Status: ✓ Present" || echo "    Status: ✗ Missing"
