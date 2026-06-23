# Documentation Index and Overlap Matrix

## Purpose

Inventory repository documentation, identify overlap, and clarify canonical doc ownership.

## When to Read

Read when you need the full docs map, ownership boundaries, or archived docs status.

## Related Docs

- Repository map: [../../README.md](../../README.md)
- System usage (sec-testbed Path C): [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md)
- Quick reference: [QUICK_REFERENCE.md](QUICK_REFERENCE.md)

## Scope Covered

### Navigation Policy

- Canonical doc entries listed below are the primary entry points.
- Root guides: `/docs/guides/**.md`
- Core operational docs: `/docs/**.md`
- Sec-testbed docs: `/sec-testbed/docs/**.md`
- RustiFlow docs: `/RustiFlow/docs/**.md`

## Categorized Inventory

### 1) User guides (`/docs/guides/*.md`)

| Path | Primary focus |
|---|---|
| [QUICK_REFERENCE.md](QUICK_REFERENCE.md) | Command/query cheat sheet |
| [MAKEFILE_GUIDE.md](MAKEFILE_GUIDE.md) | **Full Makefile reference** — all targets, variables, workflows |
| [DATASET_GUIDE.md](DATASET_GUIDE.md) | **Adding a new dataset** — dataset.yaml schema + workflow |
| [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md) | High-level system summary |
| [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) | **End-to-end system usage** (sec-testbed Path C, metrics, logs) |
| [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md) | Thesis metrics and SQL analysis |
| [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md) | Modular inference usage/API examples |
| [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md) | Modular inference code walkthrough |
| [THE_ULTIMATE_TESTING_GUIDE.md](THE_ULTIMATE_TESTING_GUIDE.md) | **One-stop testing guide** (zero → live inference → thesis metrics) |
| [DEPENDENCY_MATRIX.md](DEPENDENCY_MATRIX.md) | Cross-component dependency mapping |
| [AGENTS.md](AGENTS.md) | Agent workflow instructions |
| [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | This documentation inventory and overlap matrix |

### 2) Root-level essentials (`/*.md`)

| Path | Primary focus |
|---|---|
| [../../README.md](../../README.md) | Repository landing page and canonical navigation map |
| [../../BUILD.md](../../BUILD.md) | Build/test prerequisites and commands |
| [../../CLAUDE.md](../../CLAUDE.md) | Repository architecture/developer guidance |

### 3) Core operational/engineering docs (`/docs`)

| Path | Primary focus |
|---|---|
| [../ONBOARDING.md](../ONBOARDING.md) | Contributor onboarding and local setup |
| [../ARCHITECTURE.md](../ARCHITECTURE.md) | RustiFlow architecture (core internals) |
| [../ERROR_HANDLING.md](../ERROR_HANDLING.md) | Cross-language error-handling framework |
| [../VALIDATION.md](../VALIDATION.md) | Input validation strategy |
| [../TESTING_GUIDE.md](../TESTING_GUIDE.md) | Testing workflow and expectations |
| [../TROUBLESHOOTING.md](../TROUBLESHOOTING.md) | Runtime troubleshooting and ops checks |
| [../MONITORING.md](../MONITORING.md) | Monitoring/health checks |
| [../RESILIENCE.md](../RESILIENCE.md) | Graceful degradation/resilience patterns |
| [../EXPERIMENT_FRAMEWORK.md](../EXPERIMENT_FRAMEWORK.md) | Experiment framework usage |
| [../RESULT_TRACKING.md](../RESULT_TRACKING.md) | Result management and analysis |
| [../TCPREPLAY_DATA_COLLECTION.md](../TCPREPLAY_DATA_COLLECTION.md) | tcpreplay data-collection runbook (3 paths) |
| [../ENVIRONMENT_AUTOMATION.md](../ENVIRONMENT_AUTOMATION.md) | Environment automation tooling/process |
| [../superpowers/specs/2026-04-19-modular-inference-design.md](../superpowers/specs/2026-04-19-modular-inference-design.md) | Modular inference design spec |
| [../superpowers/plans/2026-04-19-modular-inference-implementation.md](../superpowers/plans/2026-04-19-modular-inference-implementation.md) | Modular inference implementation plan |

### 4) sec-testbed domain docs (`/sec-testbed/docs`)

| Path | Primary focus |
|---|---|
| [../../sec-testbed/docs/ARCHITECTURE.md](../../sec-testbed/docs/ARCHITECTURE.md) | Testbed architecture and traffic mirroring model |
| [../../sec-testbed/docs/USAGE_AND_OCCASIONS.md](../../sec-testbed/docs/USAGE_AND_OCCASIONS.md) | Modes/profiles and runtime usage |
| [../../sec-testbed/docs/ATTACKS_AND_SCENARIOS.md](../../sec-testbed/docs/ATTACKS_AND_SCENARIOS.md) | Attack scenarios and simulation tracks |
| [../../sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md](../../sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md) | Dataset generation and experiment orchestration |
| [../../sec-testbed/docs/TELEMETRY_AND_METRICS.md](../../sec-testbed/docs/TELEMETRY_AND_METRICS.md) | Metrics model and observability queries |
| [../../sec-testbed/CBR_SYSTEM_GUIDE.md](../../sec-testbed/CBR_SYSTEM_GUIDE.md) | CBR system guide for sec-testbed |

### 5) RustiFlow component docs (`/RustiFlow/docs`)

| Path | Primary focus |
|---|---|
| [../../RustiFlow/docs/engineering-notes.md](../../RustiFlow/docs/engineering-notes.md) | Engineering constraints/notes (incl. error-handling) |
| [../../RustiFlow/docs/realtime-throughput-matrix.md](../../RustiFlow/docs/realtime-throughput-matrix.md) | Throughput test matrix for local harness |

## Overlap Matrix (Topic Coverage)

| Topic | Root (`/*.md`) | `/docs` | `/sec-testbed/docs` | `/RustiFlow/docs` | Overlap level |
|---|---|---|---|---|---|
| Architecture | [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md) | [docs/ARCHITECTURE.md](../ARCHITECTURE.md) | [sec-testbed/docs/ARCHITECTURE.md](../../sec-testbed/docs/ARCHITECTURE.md) | [RustiFlow/docs/engineering-notes.md](../../RustiFlow/docs/engineering-notes.md) | High |
| Error handling/reliability | [CLAUDE.md](CLAUDE.md), [BUILD.md](../../BUILD.md) | [docs/ERROR_HANDLING.md](../ERROR_HANDLING.md), [docs/RESILIENCE.md](../RESILIENCE.md), [docs/VALIDATION.md](../VALIDATION.md) | — | [RustiFlow/docs/engineering-notes.md](../../RustiFlow/docs/engineering-notes.md) | High |
| Setup/onboarding/build | [BUILD.md](../../BUILD.md), [QUICK_REFERENCE.md](QUICK_REFERENCE.md) | [docs/ONBOARDING.md](../ONBOARDING.md), [docs/ENVIRONMENT_AUTOMATION.md](docs/ENVIRONMENT_AUTOMATION.md), [docs/TROUBLESHOOTING.md](../TROUBLESHOOTING.md) | [sec-testbed/docs/USAGE_AND_OCCASIONS.md](sec-testbed/docs/USAGE_AND_OCCASIONS.md) | — | High |
| Experiments/results/metrics | [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md), [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) | [docs/EXPERIMENT_FRAMEWORK.md](../EXPERIMENT_FRAMEWORK.md), [docs/RESULT_TRACKING.md](../RESULT_TRACKING.md), [docs/MONITORING.md](docs/MONITORING.md) | [sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md](sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md), [sec-testbed/docs/TELEMETRY_AND_METRICS.md](sec-testbed/docs/TELEMETRY_AND_METRICS.md) | [RustiFlow/docs/realtime-throughput-matrix.md](RustiFlow/docs/realtime-throughput-matrix.md) | High |
| Modular inference internals | [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md), [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md) | [../superpowers/specs/2026-04-19-modular-inference-design.md](docs/superpowers/specs/2026-04-19-modular-inference-design.md), [../superpowers/plans/2026-04-19-modular-inference-implementation.md](docs/superpowers/plans/2026-04-19-modular-inference-implementation.md) | — | — | Medium |

## Canonical Ownership Map (Single Source per Topic)

| Topic | Canonical doc | Secondary references |
|---|---|---|
| Repository navigation and command reference | [QUICK_REFERENCE.md](QUICK_REFERENCE.md) | [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) |
| Build/test and prerequisites | [BUILD.md](../../BUILD.md) | [docs/ONBOARDING.md](../ONBOARDING.md), [docs/TROUBLESHOOTING.md](../TROUBLESHOOTING.md) |
| Architecture (repo-wide) | [RESEARCH_SYSTEM_SUMMARY.md](RESEARCH_SYSTEM_SUMMARY.md) | [docs/ARCHITECTURE.md](../ARCHITECTURE.md), [CLAUDE.md](CLAUDE.md) |
| Architecture (RustiFlow internals) | [docs/ARCHITECTURE.md](../ARCHITECTURE.md) | [CLAUDE.md](CLAUDE.md), [RustiFlow/docs/engineering-notes.md](../../RustiFlow/docs/engineering-notes.md) |
| Architecture (sec-testbed) | [sec-testbed/docs/ARCHITECTURE.md](../../sec-testbed/docs/ARCHITECTURE.md) | [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) |
| Error handling and resilience | [docs/ERROR_HANDLING.md](../ERROR_HANDLING.md) | [docs/RESILIENCE.md](../RESILIENCE.md), [docs/VALIDATION.md](../VALIDATION.md) |
| Experiments framework and orchestration | [docs/EXPERIMENT_FRAMEWORK.md](../EXPERIMENT_FRAMEWORK.md) | [sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md](sec-testbed/docs/EXPERIMENTS_AND_DATASETS.md) |
| Thesis metrics catalog and analysis queries | [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md) | [docs/RESULT_TRACKING.md](../RESULT_TRACKING.md), [sec-testbed/docs/TELEMETRY_AND_METRICS.md](sec-testbed/docs/TELEMETRY_AND_METRICS.md) |
| Thesis metrics execution runbook | [docs/TCPREPLAY_DATA_COLLECTION.md](../TCPREPLAY_DATA_COLLECTION.md) | [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md), [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) |
| End-to-end system usage (inference stack + metrics) | [SYSTEM_USAGE_GUIDE.md](SYSTEM_USAGE_GUIDE.md) | [sec-testbed/docs/ARCHITECTURE.md](../../sec-testbed/docs/ARCHITECTURE.md), [THESIS_METRICS_GUIDE.md](THESIS_METRICS_GUIDE.md) |
| End-to-end test scenarios | [THE_ULTIMATE_TESTING_GUIDE.md](THE_ULTIMATE_TESTING_GUIDE.md) | [docs/TESTING_GUIDE.md](../TESTING_GUIDE.md), [docs/TROUBLESHOOTING.md](../TROUBLESHOOTING.md) |
| Modular inference user guide | [MODULAR_INFERENCE_USAGE.md](MODULAR_INFERENCE_USAGE.md) | [MODULAR_INFERENCE_WALKTHROUGH.md](MODULAR_INFERENCE_WALKTHROUGH.md), [../superpowers/specs/2026-04-19-modular-inference-design.md](docs/superpowers/specs/2026-04-19-modular-inference-design.md), [../superpowers/plans/2026-04-19-modular-inference-implementation.md](docs/superpowers/plans/2026-04-19-modular-inference-implementation.md) |
