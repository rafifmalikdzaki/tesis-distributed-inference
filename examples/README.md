# Example Pipeline Configurations

This directory contains example YAML configurations for different RustiFlow IDS pipeline setups.

## Quick Start

Each configuration can be loaded and run like:

```bash
python -m modular_inference.core.pipeline --config examples/config_xgboost_only.yaml
```

## Configurations

### 1. XGBoost Only (`config_xgboost_only.yaml`)
- **Purpose**: Baseline ML-only inference
- **Use case**: Simple classification using XGBoost
- **Reasoning**: None (NOOP)
- **Postprocessing**: None (passthrough)
- **Output**: JSON + SQLite
- **Feature Schema**: CIC-83 (83 features)

### 2. RandomForest (`config_random_forest.yaml`)
- **Purpose**: Model comparison and alternative
- **Use case**: Compare RF vs XGBoost performance
- **Reasoning**: None (NOOP)
- **Postprocessing**: None (passthrough)
- **Output**: JSON + SQLite
- **Feature Schema**: CIC-83 (83 features)

### 3. Hybrid CBR + XGBoost (`config_cbr_xgboost_hybrid.yaml`)
- **Purpose**: Pre-filter known attacks, then ML for unknowns
- **Use case**: Combine case-based reasoning (CBR) with ML for better accuracy
- **Reasoning**: CBR (case-based reasoning)
- **Postprocessing**: Threshold filter (confidence > 0.8)
- **Output**: JSON + SQLite
- **Feature Schema**: CIC-83 (83 features)

### 4. Rules-Based Only (`config_rules_based.yaml`)
- **Purpose**: Baseline rules-only detection without ML
- **Use case**: Interpretability and comparison with ML methods
- **Reasoning**: Rules (port/IP/velocity heuristics)
- **Postprocessing**: Threshold filter (confidence > 0.5)
- **Output**: JSON + SQLite
- **Feature Schema**: Basic-5 for reasoning, CIC-83 for inference

## Configuration Structure

Each configuration has these top-level sections:

```yaml
name: "<pipeline_name>"
description: "<optional_description>"
run_id: "<unique_run_identifier>"

ingester:
  type: "file" | "zmq"
  # ... ingester-specific options

preprocessor:
  type: "validator" | "normalizer"
  feature_schema: "basic_5" | "cic_83" | "cidds_10" | "nfstream_69" | "rustiflow_120"
  # ... preprocessor-specific options

reasoning:
  type: "noop" | "cbr" | "rules"
  feature_schema: "basic_5" | "cic_83" | ...
  # ... reasoning-specific options

inference_model:
  type: "xgboost" | "random_forest"
  model_path: "<path_to_model>"
  feature_schema: "cic_83" | "rustiflow_120" | ...
  # ... model-specific options

postprocessor:
  type: "passthrough" | "threshold" | "ensemble"
  threshold: 0.5  # for threshold type
  # ... postprocessor-specific options

loggers:
  - type: "json" | "sqlite" | "prometheus"
    output_path: "<path_to_output>"
    # ... logger-specific options
```

## Modifying Configurations

To create your own configuration:

1. Start with an existing config as template
2. Change `name` and `run_id` to unique values
3. Update `ingester.file_path` to your data location
4. Select `reasoning` type (noop, cbr, rules)
5. Select `inference_model` type (xgboost, random_forest)
6. Ensure `feature_schema` is consistent across components
7. Update output paths in `loggers`
8. Run with: `python -m modular_inference.core.pipeline --config your_config.yaml`

## Feature Schemas

Feature schemas must match across preprocessor, reasoning, and inference_model:

- **basic_5** - Minimal features (5 features) - good for rules-based reasoning
- **cic_83** - CIC IDS dataset features (83 features) - recommended for ML
- **cidds_10** - CIDDS features (10 features) - lightweight alternative
- **nfstream_69** - NFStream-compatible features (69 features)
- **rustiflow_120** - Extended RustiFlow features (120 features) - comprehensive

## Running Experiments

### Compare Models

```bash
# Run XGBoost
python -m modular_inference.core.pipeline --config examples/config_xgboost_only.yaml

# Run RandomForest
python -m modular_inference.core.pipeline --config examples/config_random_forest.yaml

# Compare results
python -m modular_inference.metrics.analyzer output/results.db output/analysis/
```

### Compare Reasoning Approaches

```bash
# Run ML-only
python -m modular_inference.core.pipeline --config examples/config_xgboost_only.yaml

# Run Hybrid (CBR + ML)
python -m modular_inference.core.pipeline --config examples/config_cbr_xgboost_hybrid.yaml

# Run Rules-only
python -m modular_inference.core.pipeline --config examples/config_rules_based.yaml
```

## Troubleshooting

**Error: File not found (ingester.file_path)**
- Check that data file exists
- Use absolute paths if relative paths fail
- Ensure the data is in JSONL format for file ingester

**Error: Model file not found (inference_model.model_path)**
- Models default to dummy implementations if files are missing
- Place trained models in `models/` directory
- Ensure models match the feature schema

**Error: Unknown feature schema**
- Verify feature schema naming (use underscore format like `cic_83`)
- Ensure feature schemas are consistent across all components

**Error: Unknown type**
- Verify spelling of type fields (lowercase)
- Check that component type is supported
- Valid types: ingester (file, zmq), reasoning (noop, cbr, rules), inference_model (xgboost, random_forest), postprocessor (passthrough, threshold, ensemble), logger (json, sqlite, prometheus)

