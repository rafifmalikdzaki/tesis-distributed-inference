"""Random stratified train/test split."""

from __future__ import annotations

from typing import Any, Dict, Tuple

import pandas as pd
from sklearn.model_selection import train_test_split

from modular_inference.training.interfaces import Splitter


class RandomSplitter(Splitter):
    """Stratified random split that preserves class balance in both partitions.

    Use this when temporal ordering is not important (e.g., the dataset has
    already been shuffled, or you need reproducible balanced splits).
    For PCAP-derived datasets prefer TimeSplitter to avoid temporal leakage.
    """

    def __init__(self, test_ratio: float = 0.2, random_state: int = 42) -> None:
        if not 0 < test_ratio < 1:
            raise ValueError("test_ratio must be between 0 and 1")
        self.test_ratio = test_ratio
        self.random_state = random_state

    def split(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
        if df.empty:
            raise ValueError("Cannot split an empty DataFrame")

        # Only stratify if every class has at least 2 members (sklearn requirement)
        if "label" in df.columns:
            counts = df["label"].value_counts()
            stratify = df["label"] if (counts >= 2).all() else None
        else:
            stratify = None
        train_df, test_df = train_test_split(
            df,
            test_size=self.test_ratio,
            random_state=self.random_state,
            stratify=stratify,
        )
        train_df = train_df.reset_index(drop=True)
        test_df  = test_df.reset_index(drop=True)
        meta: Dict[str, Any] = {
            "split_mode": "random",
            "random_state": self.random_state,
            "train_rows": int(len(train_df)),
            "test_rows":  int(len(test_df)),
        }
        return train_df, test_df, meta
