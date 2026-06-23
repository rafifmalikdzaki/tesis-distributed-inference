"""Tests for configuration loading."""

import pytest
import yaml
from pathlib import Path
from modular_inference.config import load_pipeline_config
from modular_inference.utils.errors import ConfigError


def test_load_valid_config(tmp_path):
    """Test loading a valid configuration."""
    config_content = """
name: test_pipeline
description: Test pipeline
run_id: test_run_1

ingester:
  type: file
  file_path: /tmp/flows.jsonl
  batch_size: 32
  timeout_seconds: 1.0

preprocessor:
  type: validator
  feature_schema: cic_83

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/model.pkl
  feature_schema: cic_83
  confidence_threshold: 0.5

postprocessor:
  type: threshold
  threshold: 0.5

loggers:
  - type: json
    output_path: /tmp/results.jsonl
  - type: sqlite
    output_path: /tmp/results.db
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    config = load_pipeline_config(str(config_file))
    
    assert config.name == "test_pipeline"
    assert config.ingester.type.value == "file"
    assert config.inference_model.type.value == "xgboost"
    assert len(config.loggers) == 2


def test_load_missing_file():
    """Test error handling for missing config file."""
    with pytest.raises(ConfigError):
        load_pipeline_config("/nonexistent/path/config.yaml")


def test_load_invalid_yaml(tmp_path):
    """Test error handling for invalid YAML."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("invalid: yaml: content: [")
    
    with pytest.raises(ConfigError):
        load_pipeline_config(str(config_file))


def test_load_missing_required_field(tmp_path):
    """Test error handling for missing required fields."""
    config_content = """
name: test_pipeline
ingester:
  type: file
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    with pytest.raises(ConfigError):
        load_pipeline_config(str(config_file))


def test_load_zmq_ingester(tmp_path):
    """Test loading configuration with ZMQ ingester."""
    config_content = """
name: zmq_pipeline
ingester:
  type: zmq
  zmq_endpoint: tcp://127.0.0.1:5555
  batch_size: 64
  timeout_seconds: 2.0

preprocessor:
  type: validator
  feature_schema: basic_12

reasoning:
  type: noop

inference_model:
  type: random_forest
  model_path: /tmp/rf_model.pkl
  feature_schema: basic_12

postprocessor:
  type: passthrough

loggers: []
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    config = load_pipeline_config(str(config_file))
    
    assert config.ingester.type.value == "zmq"
    assert config.ingester.zmq_endpoint == "tcp://127.0.0.1:5555"
    assert config.ingester.batch_size == 64
    assert config.inference_model.type.value == "random_forest"


def test_load_with_cbr_reasoning(tmp_path):
    """Test loading configuration with CBR reasoning."""
    config_content = """
name: cbr_pipeline
ingester:
  type: file
  file_path: /tmp/flows.jsonl

preprocessor:
  type: validator
  feature_schema: cic_83

reasoning:
  type: cbr
  cbr_config:
    case_base_path: /tmp/cases.db
    similarity_threshold: 0.8

inference_model:
  type: neural_network
  model_path: /tmp/nn_model.h5
  feature_schema: cic_83

postprocessor:
  type: threshold
  threshold: 0.5

loggers:
  - type: prometheus
    prometheus_endpoint: http://localhost:9090
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    config = load_pipeline_config(str(config_file))
    
    assert config.reasoning.type.value == "cbr"
    assert config.reasoning.cbr_config is not None
    assert config.reasoning.cbr_config['similarity_threshold'] == 0.8


def test_load_with_fit_on_startup(tmp_path):
    """Test loading configuration with fit_on_startup option."""
    config_content = """
name: fit_pipeline
ingester:
  type: file
  file_path: /tmp/flows.jsonl

preprocessor:
  type: zscore_normalizer
  feature_schema: rustiflow_120
  fit_on_startup: true
  training_data_path: /tmp/training.jsonl

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/model.pkl
  feature_schema: rustiflow_120

postprocessor:
  type: ensemble

loggers: []
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    config = load_pipeline_config(str(config_file))
    
    assert config.preprocessor.fit_on_startup is True
    assert config.preprocessor.training_data_path == "/tmp/training.jsonl"


def test_invalid_enum_value(tmp_path):
    """Test error handling for invalid enum value."""
    config_content = """
name: test_pipeline
ingester:
  type: invalid_type
  
preprocessor:
  type: validator
  feature_schema: cic_83

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/model.pkl
  feature_schema: cic_83

postprocessor:
  type: threshold

loggers: []
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    with pytest.raises(ConfigError):
        load_pipeline_config(str(config_file))


def test_optional_fields_defaults(tmp_path):
    """Test that optional fields have correct defaults."""
    config_content = """
name: minimal_pipeline
ingester:
  type: file
  file_path: /tmp/flows.jsonl

preprocessor:
  type: validator
  feature_schema: cic_83

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/model.pkl
  feature_schema: cic_83

postprocessor:
  type: threshold

loggers: []
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    config = load_pipeline_config(str(config_file))
    
    # Check defaults
    assert config.run_id is None
    assert config.description is None
    assert config.ingester.batch_size == 32
    assert config.ingester.timeout_seconds == 1.0
    assert config.inference_model.confidence_threshold == 0.5
    assert config.preprocessor.fit_on_startup is False
