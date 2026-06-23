"""Tests for example configurations."""

import pytest
from pathlib import Path
from modular_inference.config.loader import load_pipeline_config

EXAMPLES_DIR = Path(__file__).parent.parent.parent / "examples"

def test_config_xgboost_loads():
    """Test XGBoost config loads correctly."""
    config_path = EXAMPLES_DIR / "config_xgboost_only.yaml"
    if config_path.exists():
        config = load_pipeline_config(str(config_path))
        assert config.name == "xgboost_only_pipeline"
        assert config.inference_model.type.value == "xgboost"

def test_config_random_forest_loads():
    """Test RandomForest config loads correctly."""
    config_path = EXAMPLES_DIR / "config_random_forest.yaml"
    if config_path.exists():
        config = load_pipeline_config(str(config_path))
        assert config.name == "random_forest_pipeline"
        assert config.inference_model.type.value == "random_forest"

def test_config_hybrid_loads():
    """Test hybrid config loads correctly."""
    config_path = EXAMPLES_DIR / "config_cbr_xgboost_hybrid.yaml"
    if config_path.exists():
        config = load_pipeline_config(str(config_path))
        assert config.name == "cbr_xgboost_hybrid"
        assert config.reasoning.type.value == "cbr"

def test_config_rules_loads():
    """Test rules config loads correctly."""
    config_path = EXAMPLES_DIR / "config_rules_based.yaml"
    if config_path.exists():
        config = load_pipeline_config(str(config_path))
        assert config.name == "rules_only_pipeline"
        assert config.reasoning.type.value == "rules"
