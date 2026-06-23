"""Tests for pipeline orchestrator."""

import pytest
import json
from pathlib import Path
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config import PipelineConfig, IngesterConfig, PreprocessorConfig
from modular_inference.config import ReasoningConfig, InferenceModelConfig, PostprocessorConfig, LoggerConfig
from modular_inference.config import (
    IngesterType, PreprocessorType, ReasoningType, InferenceModelType, PostprocessorType, LoggerType
)


def test_pipeline_initialization():
    """Test that pipeline can be initialized with valid config."""
    config = PipelineConfig(
        name="test_pipeline",
        ingester=IngesterConfig(type=IngesterType.FILE, file_path="/tmp/test.jsonl"),
        preprocessor=PreprocessorConfig(type=PreprocessorType.VALIDATOR, feature_schema="test"),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/model.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[LoggerConfig(type=LoggerType.JSON, output_path="/tmp/results.jsonl")],
    )
    
    pipeline = InferencePipeline(config)
    
    assert pipeline.config.name == "test_pipeline"
    assert pipeline.ingester is not None
    assert pipeline.preprocessor is not None
    assert pipeline.reasoning_module is not None
    assert pipeline.inference_model is not None
    assert pipeline.postprocessor is not None
    assert len(pipeline.loggers) > 0


def test_pipeline_run_with_empty_source():
    """Test that pipeline.run() handles empty ingester gracefully."""
    config = PipelineConfig(
        name="test_pipeline",
        ingester=IngesterConfig(type=IngesterType.FILE, file_path="/tmp/test.jsonl"),
        preprocessor=PreprocessorConfig(type=PreprocessorType.VALIDATOR, feature_schema="test"),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/model.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[LoggerConfig(type=LoggerType.JSON, output_path="/tmp/results.jsonl")],
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=1.0)
    
    assert stats['run_id'] is not None
    assert 'elapsed_seconds' in stats
    assert stats['total_errors'] == 0


def test_pipeline_run_with_file_ingester(tmp_path):
    """Test pipeline execution with file ingester."""
    # Create a test JSONL file with sample flows
    test_file = tmp_path / "flows.jsonl"
    flows = [
        {"flow_id": "1", "src_ip": "192.168.1.1", "dst_ip": "192.168.1.2"},
        {"flow_id": "2", "src_ip": "192.168.1.3", "dst_ip": "192.168.1.4"},
    ]
    with open(test_file, 'w') as f:
        for flow in flows:
            f.write(json.dumps(flow) + '\n')
    
    config = PipelineConfig(
        name="test_pipeline",
        ingester=IngesterConfig(type=IngesterType.FILE, file_path=str(test_file)),
        preprocessor=PreprocessorConfig(type=PreprocessorType.VALIDATOR, feature_schema="test"),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/model.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[],
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=1.0)
    
    # Should have processed the 2 flows
    assert stats['total_flows_processed'] >= 2
    assert stats['total_predictions'] >= 2


def test_pipeline_from_config_file(tmp_path):
    """Test loading pipeline from YAML config file."""
    config_content = """
name: test_pipeline
ingester:
  type: file
  file_path: /tmp/test.jsonl
  batch_size: 32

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
  type: passthrough

loggers: []
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    
    pipeline = InferencePipeline.from_config_file(str(config_file))
    
    assert pipeline.config.name == "test_pipeline"
    assert pipeline.ingester is not None


def test_pipeline_run_id_generation():
    """Test that run_id is generated if not provided."""
    config = PipelineConfig(
        name="test_pipeline",
        ingester=IngesterConfig(type=IngesterType.FILE, file_path="/tmp/test.jsonl"),
        preprocessor=PreprocessorConfig(type=PreprocessorType.VALIDATOR, feature_schema="test"),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/model.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[],
    )
    
    pipeline = InferencePipeline(config)
    
    # run_id should be set
    assert pipeline.run_id is not None
    
    # If provided, use it
    config2 = PipelineConfig(
        name="test_pipeline",
        run_id="custom_run_id",
        ingester=IngesterConfig(type=IngesterType.FILE, file_path="/tmp/test.jsonl"),
        preprocessor=PreprocessorConfig(type=PreprocessorType.VALIDATOR, feature_schema="test"),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/model.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[],
    )
    
    pipeline2 = InferencePipeline(config2)
    assert pipeline2.run_id == "custom_run_id"
