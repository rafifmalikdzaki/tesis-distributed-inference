"""Training pipeline configuration — YAML schema and loader."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import yaml


# All feature sets supported by the current RustiFlow binary.
SUPPORTED_FEATURE_SETS = {"basic", "cic", "cidds", "nfstream", "rustiflow", "custom"}


@dataclass
class ExtractorConfig:
    type: str = "rustiflow"
    rustiflow_bin: str = "rustiflow"
    active_timeout: int = 3600
    idle_timeout: int = 120
    threads: Optional[int] = None
    skip_if_exists: bool = False


@dataclass
class LabelerConfig:
    type: str = "csv"
    time_tolerance_sec: float = 2.0


@dataclass
class SplitterConfig:
    type: str = "time"          # "time" | "random"
    test_ratio: float = 0.2
    random_state: int = 42


@dataclass
class TrainerConfig:
    type: str = "xgboost"       # "xgboost" | "random_forest"
    n_estimators: int = 200
    max_depth: int = 6
    learning_rate: float = 0.05
    random_state: int = 42


@dataclass
class PublisherConfig:
    destinations: List[str] = field(default_factory=list)
    publish_mode: str = "copy"  # "copy" | "symlink"


@dataclass
class TrainingConfig:
    name: str
    feature_set: str            # one of SUPPORTED_FEATURE_SETS
    output_dir: str
    extractor: ExtractorConfig = field(default_factory=ExtractorConfig)
    labeler: LabelerConfig = field(default_factory=LabelerConfig)
    splitter: SplitterConfig = field(default_factory=SplitterConfig)
    trainer: TrainerConfig = field(default_factory=TrainerConfig)
    publisher: PublisherConfig = field(default_factory=PublisherConfig)
    description: str = ""

    def __post_init__(self) -> None:
        fs = self.feature_set.strip().lower()
        if fs not in SUPPORTED_FEATURE_SETS:
            raise ValueError(
                f"feature_set '{fs}' not supported. Choose from: {sorted(SUPPORTED_FEATURE_SETS)}"
            )
        self.feature_set = fs


def load_training_config(path: str) -> TrainingConfig:
    """Load and validate a training YAML config file."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

    def _sub(key: str, cls, defaults: dict | None = None):
        raw: dict = data.get(key, {})
        if defaults:
            raw = {**defaults, **raw}
        valid = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**valid)

    return TrainingConfig(
        name=data.get("name", Path(path).stem),
        feature_set=data.get("feature_set", "cic"),
        output_dir=data.get("output_dir", "output/training"),
        description=data.get("description", ""),
        extractor=_sub("extractor", ExtractorConfig),
        labeler=_sub("labeler", LabelerConfig),
        splitter=_sub("splitter", SplitterConfig),
        trainer=_sub("trainer", TrainerConfig),
        publisher=_sub("publisher", PublisherConfig),
    )
