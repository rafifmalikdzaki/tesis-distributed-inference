"""Modular training pipeline for RustiFlow + ground-truth CSV label alignment.

Typical usage:
    from modular_inference.training.pipeline import TrainingPipeline
    pipeline = TrainingPipeline.from_yaml("examples/config_training_cic.yaml")
    manifest = pipeline.run("data/traffic.pcap", "data/labels.csv")
"""

from modular_inference.training.pipeline import TrainingPipeline
from modular_inference.training.interfaces import Extractor, Labeler, ModelPublisher, Splitter, Trainer

__all__ = [
    "TrainingPipeline",
    "Extractor",
    "Labeler",
    "Splitter",
    "Trainer",
    "ModelPublisher",
]
