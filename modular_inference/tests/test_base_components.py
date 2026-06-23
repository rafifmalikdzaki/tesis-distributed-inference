"""Tests for base component implementations."""

import pytest
from modular_inference.ingesters import NoOpIngester
from modular_inference.preprocessors import NoOpPreprocessor
from modular_inference.reasoning import NoOpReasoningModule
from modular_inference.inference_models import DummyInferenceModel
from modular_inference.postprocessors import PassThruPostprocessor
from modular_inference.loggers import PrintLogger
from modular_inference.metrics.schema import ReasoningAction


def test_noop_ingester():
    """Test no-op ingester."""
    ingester = NoOpIngester()
    ingester.connect()
    batch = ingester.get_batch()
    assert batch == []
    ingester.close()


def test_noop_preprocessor():
    """Test no-op preprocessor."""
    preprocessor = NoOpPreprocessor()
    flows = [{"feature1": 1.0}, {"feature1": 2.0}]
    preprocessor.fit(flows)
    result = preprocessor.transform(flows)
    assert result == flows
    assert preprocessor.validate(flows[0])


def test_noop_reasoning():
    """Test no-op reasoning module."""
    reasoning = NoOpReasoningModule()
    flow = {"feature1": 1.0}
    result = reasoning.reason(flow)
    assert result.action == ReasoningAction.PASS_TO_INFERENCE
    assert result.confidence == 1.0


def test_dummy_inference_model():
    """Test dummy inference model."""
    model = DummyInferenceModel()
    model.load_model("/tmp/dummy.pkl")
    flows = [{"f1": 1.0}, {"f1": 2.0}]
    batch = model.predict(flows)
    assert batch.batch_size == 2
    assert len(batch.predicted_labels) == 2
    assert batch.model_used == "dummy"


def test_passthru_postprocessor():
    """Test pass-through postprocessor."""
    processor = PassThruPostprocessor()

    from modular_inference.metrics.schema import PredictionBatch
    batch = PredictionBatch(
        flow_ids=["flow1", "flow2"],
        raw_scores={"test": [0.5, 0.5]},
        predicted_labels=["benign", "malicious"],
        confidence_scores=[0.9, 0.8],
        inference_times_ms=[1.0, 1.5],
        model_used="test_model"
    )

    results = processor.process(batch)
    assert len(results) == 2
    assert results[0].flow_id == "flow1"
    assert results[1].predicted_label == "malicious"


def test_print_logger(capsys):
    """Test print logger."""
    from modular_inference.metrics.schema import ClassificationResult, ExecutionMetrics
    from datetime import datetime

    logger = PrintLogger()
    result = ClassificationResult(
        flow_id="test_flow",
        predicted_label="benign",
        confidence=0.95,
        model_used="test",
        reasoning_output=None,
        metrics=ExecutionMetrics(
            ingestion_ms=1.0,
            preprocessing_ms=2.0,
            reasoning_ms=0.5,
            inference_ms=3.0,
            postprocessing_ms=0.5,
            total_latency_ms=7.0,
            timestamp=datetime.utcnow()
        ),
        raw_features={},
        timestamp=datetime.utcnow()
    )

    logger.log_prediction(result)
    captured = capsys.readouterr()
    assert "test_flow" in captured.out
    assert "benign" in captured.out
    logger.close()
