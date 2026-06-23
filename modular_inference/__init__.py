"""Modular ML Inference Pipeline.

A production-grade, model-agnostic inference system that allows seamless swapping
of ML algorithms, reasoning modules, and transport mechanisms without code changes.
"""

__version__ = "0.1.0"
__author__ = "Thesis Research"
__license__ = "MIT"

from .core import InferencePipeline
from .config import load_pipeline_config, PipelineConfig

__all__ = [
    'InferencePipeline',
    'load_pipeline_config',
    'PipelineConfig',
]
