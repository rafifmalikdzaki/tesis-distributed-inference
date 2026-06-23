"""Pytest configuration and fixtures."""

import os
import pytest
import tempfile
import json
from pathlib import Path
from datetime import datetime

# Tests load models from non-existent paths and rely on the dummy-model
# fallback. Opt in once for the whole test session.
os.environ.setdefault("MODULAR_INFERENCE_ALLOW_DUMMY", "1")

@pytest.fixture
def temp_model_path(tmp_path):
    """Provide a temporary directory for test models."""
    return str(tmp_path / "models")

@pytest.fixture
def sample_flows():
    """Provide sample flow records for testing."""
    return [
        {
            "flow_id": "flow_001",
            "src_ip": "192.168.1.1",
            "dst_ip": "10.0.0.1",
            "src_port": 12345,
            "dst_port": 80,
            "protocol": "TCP",
            "duration": 3.5,
            "bytes_sent": 5120,
            "bytes_received": 10240,
            "packets_sent": 10,
            "packets_received": 20,
            "feature_1": 0.5,
            "feature_2": 0.8,
        },
        {
            "flow_id": "flow_002",
            "src_ip": "192.168.1.2",
            "dst_ip": "10.0.0.2",
            "src_port": 54321,
            "dst_port": 443,
            "protocol": "TCP",
            "duration": 2.1,
            "bytes_sent": 2048,
            "bytes_received": 4096,
            "packets_sent": 5,
            "packets_received": 10,
            "feature_1": 0.3,
            "feature_2": 0.6,
        },
    ]

@pytest.fixture
def temp_config_file(tmp_path):
    """Provide a temporary YAML config file for testing."""
    config_content = """name: test_pipeline
description: Test pipeline configuration
run_id: test_run_001

ingester:
  type: file
  file_path: /tmp/test_flows.jsonl
  batch_size: 32
  timeout_seconds: 1.0

preprocessor:
  type: validator
  feature_schema: test_features

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/test_model.pkl
  feature_schema: test_features
  confidence_threshold: 0.5

postprocessor:
  type: passthrough

loggers:
  - type: json
    output_path: /tmp/test_results.jsonl
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    return str(config_file)

@pytest.fixture
def temp_flows_jsonl(tmp_path, sample_flows):
    """Provide a temporary JSONL file with sample flows."""
    jsonl_file = tmp_path / "flows.jsonl"
    with open(jsonl_file, 'w') as f:
        for flow in sample_flows:
            f.write(json.dumps(flow) + '\n')
    return str(jsonl_file)

@pytest.fixture
def temp_output_dir(tmp_path):
    """Provide a temporary output directory."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    return str(output_dir)
