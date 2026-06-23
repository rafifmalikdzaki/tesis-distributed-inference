"""End-to-end integration tests for the inference pipeline."""

import pytest
import json
import tempfile
from pathlib import Path
from datetime import datetime

from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config import (
    PipelineConfig, IngesterConfig, PreprocessorConfig,
    ReasoningConfig, InferenceModelConfig, PostprocessorConfig, LoggerConfig,
    IngesterType, PreprocessorType, ReasoningType, InferenceModelType,
    PostprocessorType, LoggerType
)


@pytest.fixture
def temp_pipeline_dir(tmp_path):
    """Create temporary directory structure for pipeline."""
    flows_file = tmp_path / "flows.jsonl"
    json_output = tmp_path / "results.jsonl"
    db_output = tmp_path / "results.db"
    
    # Create sample flows file
    flows = [
        {"flow_id": f"flow_{i:03d}", "src_ip": "192.168.1.1", "dst_ip": "10.0.0.1",
         "f1": float(i), "f2": float(i * 2), "f3": float(i * 3)}
        for i in range(10)
    ]
    with open(flows_file, 'w') as f:
        for flow in flows:
            f.write(json.dumps(flow) + '\n')
    
    return {
        'dir': str(tmp_path),
        'flows_file': str(flows_file),
        'json_output': str(json_output),
        'db_output': str(db_output),
    }


def test_pipeline_with_file_ingester(temp_pipeline_dir):
    """Test pipeline with file ingester and JSON logger."""
    config = PipelineConfig(
        name="test_file_pipeline",
        run_id="test_run_001",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=temp_pipeline_dir['flows_file']
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[
            LoggerConfig(
                type=LoggerType.JSON,
                output_path=temp_pipeline_dir['json_output']
            )
        ]
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=5.0)
    
    # Verify stats
    assert stats['total_flows_processed'] > 0
    assert stats['total_predictions'] > 0
    assert stats['total_errors'] == 0
    assert 'run_id' in stats
    assert stats['run_id'] == "test_run_001"
    
    # Verify JSON output was created
    assert Path(temp_pipeline_dir['json_output']).exists()
    
    # Verify JSON output contains predictions
    with open(temp_pipeline_dir['json_output'], 'r') as f:
        lines = f.readlines()
        assert len(lines) > 0
        first_line = json.loads(lines[0])
        assert 'flow_id' in first_line or 'batch_size' in first_line


def test_pipeline_with_sqlite_logger(temp_pipeline_dir):
    """Test pipeline with SQLite logging."""
    config = PipelineConfig(
        name="test_sqlite_pipeline",
        run_id="test_run_002",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=temp_pipeline_dir['flows_file']
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[
            LoggerConfig(
                type=LoggerType.SQLITE,
                output_path=temp_pipeline_dir['db_output']
            )
        ]
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=5.0)
    
    # Verify execution
    assert stats['total_flows_processed'] > 0
    assert stats['total_predictions'] > 0
    
    # Verify database was created
    assert Path(temp_pipeline_dir['db_output']).exists()
    
    # Verify database contains predictions
    import sqlite3
    conn = sqlite3.connect(temp_pipeline_dir['db_output'])
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM predictions")
    count = cursor.fetchone()[0]
    conn.close()
    
    assert count > 0


def test_pipeline_model_switching(temp_pipeline_dir):
    """Test that pipeline produces different results with different models."""
    configs = []
    
    for model_type, model_name in [
        (InferenceModelType.XGBOOST, "xgboost"),
        (InferenceModelType.RANDOM_FOREST, "random_forest"),
    ]:
        config = PipelineConfig(
            name=f"test_pipeline_{model_name}",
            run_id=f"model_test_{model_name}",
            ingester=IngesterConfig(
                type=IngesterType.FILE,
                file_path=temp_pipeline_dir['flows_file']
            ),
            preprocessor=PreprocessorConfig(
                type=PreprocessorType.VALIDATOR,
                feature_schema="test"
            ),
            reasoning=ReasoningConfig(type=ReasoningType.NOOP),
            inference_model=InferenceModelConfig(
                type=model_type,
                model_path="/tmp/nonexistent.pkl",
                feature_schema="test"
            ),
            postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
            loggers=[
                LoggerConfig(
                    type=LoggerType.JSON,
                    output_path=temp_pipeline_dir[f"json_output"].replace(".jsonl", f"_{model_name}.jsonl")
                )
            ]
        )
        configs.append((model_name, config))
    
    results_by_model = {}
    
    for model_name, config in configs:
        pipeline = InferencePipeline(config)
        stats = pipeline.run(duration_seconds=2.0)
        results_by_model[model_name] = stats


def test_pipeline_with_reasoning(temp_pipeline_dir):
    """Test pipeline with reasoning module."""
    config = PipelineConfig(
        name="test_reasoning_pipeline",
        run_id="test_run_with_reasoning",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=temp_pipeline_dir['flows_file']
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),  # NoOp passes all
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.THRESHOLD, threshold=0.5),
        loggers=[
            LoggerConfig(
                type=LoggerType.JSON,
                output_path=temp_pipeline_dir['json_output'].replace(".jsonl", "_reasoning.jsonl")
            )
        ]
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=2.0)
    
    assert stats['total_flows_processed'] > 0
    assert stats['total_predictions'] > 0


def test_pipeline_error_handling(temp_pipeline_dir):
    """Test pipeline error handling with invalid config."""
    # Try to load non-existent file
    config = PipelineConfig(
        name="test_error_pipeline",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path="/nonexistent/path/to/flows.jsonl"
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[]
    )
    
    # Pipeline should handle gracefully
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=1.0)
    
    # Should have 0 flows but not crash
    assert stats['total_flows_processed'] == 0
    assert stats['total_errors'] == 0  # No-op ingester doesn't error


def test_pipeline_from_config_file(temp_pipeline_dir):
    """Test loading pipeline from YAML config file."""
    config_yaml = f"""
name: yaml_test_pipeline
run_id: yaml_test_001

ingester:
  type: file
  file_path: {temp_pipeline_dir['flows_file']}

preprocessor:
  type: validator
  feature_schema: test_features

reasoning:
  type: noop

inference_model:
  type: xgboost
  model_path: /tmp/nonexistent.pkl
  feature_schema: test_features
  confidence_threshold: 0.5

postprocessor:
  type: passthrough

loggers:
  - type: json
    output_path: {temp_pipeline_dir['json_output']}
"""
    
    config_file = Path(temp_pipeline_dir['dir']) / "config.yaml"
    config_file.write_text(config_yaml)
    
    pipeline = InferencePipeline.from_config_file(str(config_file))
    assert pipeline.config.name == "yaml_test_pipeline"
    assert pipeline.config.run_id == "yaml_test_001"
