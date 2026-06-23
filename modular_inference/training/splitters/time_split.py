"""Time-ordered train/test split (no temporal leakage)."""

from __future__ import annotations

import math
from typing import Any, Dict, Tuple

import pandas as pd

from modular_inference.training.interfaces import Splitter


class TimeSplitter(Splitter):
    """Split data chronologically so test flows always come after training flows.

    This prevents temporal leakage — the model cannot learn patterns from
    future data.  The split boundary is recorded in split_meta so it can be
    stored alongside the model for reproducibility.
    """

    def __init__(self, test_ratio: float = 0.2, ts_col: str = "ts") -> None:
        if not 0 < test_ratio < 1:
            raise ValueError("test_ratio must be between 0 and 1")
        self.test_ratio = test_ratio
        self.ts_col = ts_col

    def split(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
        if df.empty:
            raise ValueError("Cannot split an empty DataFrame")
        if self.ts_col not in df.columns:
            raise ValueError(f"Timestamp column not found: {self.ts_col}")

        ordered = df.sort_values(self.ts_col).reset_index(drop=True)
        cut = math.floor(len(ordered) * (1 - self.test_ratio))
        if cut <= 0 or cut >= len(ordered):
            raise ValueError("Split produced an empty train or test partition")

        train_df = ordered.iloc[:cut].reset_index(drop=True)
        test_df  = ordered.iloc[cut:].reset_index(drop=True)
        meta: Dict[str, Any] = {
            "split_mode": "time",
            "split_boundary_ts": float(test_df.iloc[0][self.ts_col]),
            "train_rows": int(len(train_df)),
            "test_rows":  int(len(test_df)),
        }
        return train_df, test_df, meta
