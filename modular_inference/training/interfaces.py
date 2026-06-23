"""Abstract base classes for the modular training pipeline.

Each stage of the pipeline is represented by one ABC:
    Extractor     — PCAP → feature CSV via RustiFlow (or other tools)
    Labeler       — feature CSV + ground-truth CSV → labeled DataFrame
    Splitter      — labeled DataFrame → (train_df, test_df, split_meta)
    Trainer       — (train_df, test_df) → (model, metrics, feature_columns)
    ModelPublisher— model + metadata → artifact files on disk
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Tuple

import pandas as pd


class Extractor(ABC):
    """Convert a PCAP file into a feature CSV using a flow extraction tool."""

    @abstractmethod
    def extract(self, pcap_path: str, output_csv: str) -> str:
        """Run extraction and return the path to the written CSV."""

    @property
    @abstractmethod
    def feature_set(self) -> str:
        """The feature set name (e.g. 'cic', 'basic')."""


class Labeler(ABC):
    """Align extracted flow features with ground-truth attack labels."""

    @abstractmethod
    def label(self, flows_df: pd.DataFrame, ground_truth_csv: str) -> pd.DataFrame:
        """Return flows_df with an added 'label' column (0=benign, 1=attack).

        All original feature columns are preserved.  Additional metadata
        columns (attack_category, attack_name, etc.) may be appended.
        """


class Splitter(ABC):
    """Divide a labeled DataFrame into train and test partitions."""

    @abstractmethod
    def split(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
        """Return (train_df, test_df, split_meta).

        split_meta is a dict describing the split (mode, boundary, row counts).
        """


class Trainer(ABC):
    """Fit an ML classifier on labeled training data."""

    @abstractmethod
    def train(
        self,
        train_df: pd.DataFrame,
        test_df: pd.DataFrame,
        label_col: str = "label",
    ) -> Tuple[Any, Dict[str, Any], List[str]]:
        """Return (model, metrics_dict, feature_columns).

        metrics_dict must contain at minimum: precision, recall, f1_score.
        feature_columns is the ordered list of feature names used for training.
        """


class ModelPublisher(ABC):
    """Persist a trained model and its metadata as reusable artifact files."""

    @abstractmethod
    def publish(
        self,
        model: Any,
        metrics: Dict[str, Any],
        feature_columns: List[str],
        output_dir: str,
        model_name: str,
        split_meta: Dict[str, Any] | None = None,
    ) -> Dict[str, str]:
        """Write artifacts and return a dict of {artifact_type: file_path}."""
