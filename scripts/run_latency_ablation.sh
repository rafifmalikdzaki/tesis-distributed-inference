#!/bin/bash
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
"$REPO_ROOT/scripts/run_ablation_study.sh" "$REPO_ROOT/ablation_configs/latency.env" "$@"
