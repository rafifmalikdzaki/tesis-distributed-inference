"""Tests for inference models."""

import pytest
import numpy as np
from modular_inference.inference_models import XGBoostModel, RandomForestModel
from modular_inference.metrics.schema import FeatureSchema


@pytest.fixture
def sample_schema():
    """Sample feature schema."""
    return FeatureSchema(
        feature_names=["f1", "f2", "f3"],
        feature_types={"f1": "float", "f2": "float", "f3": "float"},
        required_features=["f1", "f2", "f3"],
        feature_set_name="test"
    )


def test_xgboost_model_init(sample_schema):
    """Test XGBoost model initialization."""
    model = XGBoostModel(sample_schema)
    assert model.feature_schema == sample_schema


def test_xgboost_model_predict(sample_schema):
    """Test XGBoost prediction."""
    model = XGBoostModel(sample_schema)
    model.load_model("/nonexistent.pkl")
    
    flows = [
        {"f1": 1.0, "f2": 2.0, "f3": 3.0},
        {"f1": 4.0, "f2": 5.0, "f3": 6.0},
    ]
    
    batch = model.predict(flows)
    
    assert batch.batch_size == 2
    assert len(batch.predicted_labels) == 2
    assert len(batch.confidence_scores) == 2
    assert all(t > 0 for t in batch.inference_times_ms)
    assert batch.model_used == "xgboost"


def test_xgboost_model_missing_features(sample_schema):
    """Test XGBoost with missing features in flow."""
    model = XGBoostModel(sample_schema)
    model.load_model("/nonexistent.pkl")
    
    flows = [
        {"f1": 1.0},  # Missing f2, f3
    ]
    
    batch = model.predict(flows)
    
    assert batch.batch_size == 1
    assert len(batch.predicted_labels) == 1


def test_xgboost_get_feature_requirements(sample_schema):
    """Test feature requirements."""
    model = XGBoostModel(sample_schema)
    requirements = model.get_feature_requirements()
    
    assert requirements.feature_set_name == "test"
    assert requirements.feature_names == ["f1", "f2", "f3"]


def test_xgboost_get_metadata(sample_schema):
    """Test metadata reporting."""
    model = XGBoostModel(sample_schema)
    model.load_model("/nonexistent.pkl")
    meta = model.get_metadata()
    
    assert meta["model_type"] == "xgboost"
    assert meta["feature_count"] == 3
    assert meta["version"] == "1.0"


def test_random_forest_model_init(sample_schema):
    """Test RF model initialization."""
    model = RandomForestModel(sample_schema)
    assert model.feature_schema == sample_schema


def test_random_forest_model_predict(sample_schema):
    """Test RF prediction."""
    model = RandomForestModel(sample_schema)
    model.load_model("/nonexistent.joblib")
    
    flows = [
        {"f1": 1.0, "f2": 2.0, "f3": 3.0},
        {"f1": 4.0, "f2": 5.0, "f3": 6.0},
    ]
    
    batch = model.predict(flows)
    
    assert batch.batch_size == 2
    assert len(batch.predicted_labels) == 2
    assert batch.model_used == "random_forest"


def test_random_forest_model_missing_features(sample_schema):
    """Test RF with missing features."""
    model = RandomForestModel(sample_schema)
    model.load_model("/nonexistent.joblib")
    
    flows = [
        {"f1": 1.0},  # Missing f2, f3
    ]
    
    batch = model.predict(flows)
    
    assert batch.batch_size == 1
    assert len(batch.predicted_labels) == 1


def test_random_forest_batch_timing(sample_schema):
    """Test that batch timing is distributed correctly."""
    model = RandomForestModel(sample_schema)
    model.load_model("/nonexistent.joblib")
    
    flows = [
        {"f1": 1.0, "f2": 2.0, "f3": 3.0},
        {"f1": 4.0, "f2": 5.0, "f3": 6.0},
        {"f1": 7.0, "f2": 8.0, "f3": 9.0},
    ]
    
    batch = model.predict(flows)
    
    # All inference times should be positive
    assert all(t > 0 for t in batch.inference_times_ms)
    # All times should be roughly equal (distributed from single batch inference)
    assert len(set([round(t, 2) for t in batch.inference_times_ms])) <= 2


def test_random_forest_get_metadata(sample_schema):
    """Test RF metadata reporting."""
    model = RandomForestModel(sample_schema)
    model.load_model("/nonexistent.joblib")
    meta = model.get_metadata()
    
    assert meta["model_type"] == "random_forest"
    assert meta["feature_count"] == 3
    assert "n_estimators" in meta
    assert meta["version"] == "1.0"


def test_xgboost_prediction_consistency(sample_schema):
    """Test that predictions are consistent for same input."""
    model = XGBoostModel(sample_schema)
    model.load_model("/nonexistent.pkl")
    
    flows = [{"f1": 1.0, "f2": 2.0, "f3": 3.0}]
    
    batch1 = model.predict(flows)
    batch2 = model.predict(flows)
    
    # Same input should produce same label and confidence
    assert batch1.predicted_labels == batch2.predicted_labels
    assert batch1.confidence_scores == batch2.confidence_scores


def test_random_forest_prediction_consistency(sample_schema):
    """Test that predictions are consistent for same input."""
    model = RandomForestModel(sample_schema)
    model.load_model("/nonexistent.joblib")
    
    flows = [{"f1": 1.0, "f2": 2.0, "f3": 3.0}]
    
    batch1 = model.predict(flows)
    batch2 = model.predict(flows)
    
    # Same input should produce same label
    assert batch1.predicted_labels == batch2.predicted_labels
