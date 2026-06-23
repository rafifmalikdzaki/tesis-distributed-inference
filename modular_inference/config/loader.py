"""Configuration loading system for inference pipeline."""

import yaml
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from enum import Enum
from pathlib import Path


class IngesterType(str, Enum):
    """Types of data ingesters."""
    ZMQ = "zmq"
    NSQ = "nsq"
    FILE = "file"
    CSV = "csv"


class PreprocessorType(str, Enum):
    """Types of preprocessors."""
    VALIDATOR = "validator"
    ZSCORE_NORMALIZER = "zscore_normalizer"
    MINMAX_NORMALIZER = "minmax_normalizer"


class ReasoningType(str, Enum):
    """Types of reasoning modules."""
    NOOP = "noop"
    CBR = "cbr"
    RULES = "rules"
    HYBRID = "hybrid"


class InferenceModelType(str, Enum):
    """Types of inference models."""
    XGBOOST = "xgboost"
    RANDOM_FOREST = "random_forest"
    SVM = "svm"
    NEURAL_NETWORK = "neural_network"


class PostprocessorType(str, Enum):
    """Types of postprocessors."""
    THRESHOLD = "threshold"
    ENSEMBLE = "ensemble"
    PASSTHROUGH = "passthrough"


class LoggerType(str, Enum):
    """Types of result loggers."""
    JSON = "json"
    SQLITE = "sqlite"
    TEXT = "text"
    PROMETHEUS = "prometheus"
    COMPOSITE = "composite"


@dataclass
class IngesterConfig:
    """Configuration for an ingester."""
    type: IngesterType
    zmq_endpoint: Optional[str] = None  # for ZMQ: "tcp://127.0.0.1:5555"
    nsq_topic: Optional[str] = None  # for NSQ
    nsq_channel: Optional[str] = None
    nsq_lookupd: Optional[str] = None
    file_path: Optional[str] = None  # for FILE (JSONL) or CSV
    batch_size: int = 32
    timeout_seconds: float = 1.0
    tail: bool = False  # CSV only: keep reading as file grows (like tail -f)
    poll_interval: float = 0.5  # CSV tail: seconds between EOF retries


@dataclass
class PreprocessorConfig:
    """Configuration for a preprocessor."""
    type: PreprocessorType
    feature_schema: str  # reference name: 'cic_83', 'basic_12', etc.
    fit_on_startup: bool = False
    training_data_path: Optional[str] = None  # if fit_on_startup=True


@dataclass
class ReasoningConfig:
    """Configuration for reasoning module."""
    type: ReasoningType
    cbr_config: Optional[Dict[str, Any]] = None  # CBR-specific settings
    rules_config: Optional[Dict[str, Any]] = None  # Rules-specific settings


@dataclass
class InferenceModelConfig:
    """Configuration for inference model."""
    type: InferenceModelType
    model_path: str  # path to model file (.pkl, .joblib, etc.)
    feature_schema: str  # expected features
    confidence_threshold: float = 0.5


@dataclass
class PostprocessorConfig:
    """Configuration for postprocessor."""
    type: PostprocessorType
    threshold: Optional[float] = None  # for THRESHOLD type


@dataclass
class LoggerConfig:
    """Configuration for a result logger."""
    type: LoggerType
    output_path: Optional[str] = None  # for JSON, SQLITE
    prometheus_endpoint: Optional[str] = None  # for PROMETHEUS


@dataclass
class PipelineConfig:
    """Complete pipeline configuration."""
    name: str
    ingester: IngesterConfig
    preprocessor: PreprocessorConfig
    reasoning: ReasoningConfig
    inference_model: InferenceModelConfig
    postprocessor: PostprocessorConfig
    loggers: List[LoggerConfig]
    run_id: Optional[str] = None
    description: Optional[str] = None


def load_pipeline_config(yaml_path: str) -> PipelineConfig:
    """
    Load pipeline configuration from YAML file.
    
    Args:
        yaml_path: Path to YAML configuration file
        
    Returns:
        Parsed PipelineConfig object
        
    Raises:
        ConfigError: If YAML is invalid or missing required fields
    """
    from modular_inference.utils.errors import ConfigError
    
    try:
        with open(yaml_path, 'r') as f:
            config_dict = yaml.safe_load(f)
    except FileNotFoundError as e:
        raise ConfigError(f"Config file not found: {yaml_path}") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML: {e}") from e
    
    try:
        # Parse nested configs
        ingester = IngesterConfig(
            type=IngesterType(config_dict['ingester']['type']),
            zmq_endpoint=config_dict['ingester'].get('zmq_endpoint'),
            nsq_topic=config_dict['ingester'].get('nsq_topic'),
            nsq_channel=config_dict['ingester'].get('nsq_channel'),
            nsq_lookupd=config_dict['ingester'].get('nsq_lookupd'),
            file_path=config_dict['ingester'].get('file_path'),
            batch_size=config_dict['ingester'].get('batch_size', 32),
            timeout_seconds=config_dict['ingester'].get('timeout_seconds', 1.0),
            tail=config_dict['ingester'].get('tail', False),
            poll_interval=config_dict['ingester'].get('poll_interval', 0.5),
        )
        
        preprocessor = PreprocessorConfig(
            type=PreprocessorType(config_dict['preprocessor']['type']),
            feature_schema=config_dict['preprocessor']['feature_schema'],
            fit_on_startup=config_dict['preprocessor'].get('fit_on_startup', False),
            training_data_path=config_dict['preprocessor'].get('training_data_path'),
        )
        
        reasoning = ReasoningConfig(
            type=ReasoningType(config_dict['reasoning']['type']),
            cbr_config=config_dict['reasoning'].get('cbr_config'),
            rules_config=config_dict['reasoning'].get('rules_config'),
        )
        
        inference_model = InferenceModelConfig(
            type=InferenceModelType(config_dict['inference_model']['type']),
            model_path=config_dict['inference_model']['model_path'],
            feature_schema=config_dict['inference_model']['feature_schema'],
            confidence_threshold=config_dict['inference_model'].get('confidence_threshold', 0.5),
        )
        
        postprocessor = PostprocessorConfig(
            type=PostprocessorType(config_dict['postprocessor']['type']),
            threshold=config_dict['postprocessor'].get('threshold'),
        )
        
        loggers = []
        for logger_cfg in config_dict.get('loggers', []):
            loggers.append(LoggerConfig(
                type=LoggerType(logger_cfg['type']),
                output_path=logger_cfg.get('output_path'),
                prometheus_endpoint=logger_cfg.get('prometheus_endpoint'),
            ))
        
        return PipelineConfig(
            name=config_dict['name'],
            ingester=ingester,
            preprocessor=preprocessor,
            reasoning=reasoning,
            inference_model=inference_model,
            postprocessor=postprocessor,
            loggers=loggers,
            run_id=config_dict.get('run_id'),
            description=config_dict.get('description'),
        )
    
    except KeyError as e:
        raise ConfigError(f"Missing required config field: {e}") from e
    except ValueError as e:
        raise ConfigError(f"Invalid enum value: {e}") from e
