"""CSV-based ground-truth labeler.

Aligns RustiFlow feature CSV output with a ground-truth reference CSV
using 5-tuple + timestamp matching.  Adapted from sec-testbed/training/label_reference_csv.py.

Ground-truth CSV format (flexible column names via alias table):
    start_time, last_time, source_ip, destination_ip, source_port,
    destination_port, protocol, attack_category, attack_name, ...

All original feature columns are preserved in the output.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

from modular_inference.utils.column_normalizer import normalize_df_columns, resolve_column

_MATCH_COLS = ("ts", "src_ip", "dst_ip", "src_port", "dst_port", "proto")

_REF_COL_CANDIDATES: dict[str, tuple[str, ...]] = {
    "start_time":        ("start_time", "start", "ts", "stime", "first_seen"),
    "last_time":         ("last_time", "end_time", "end", "ltime", "last_seen"),
    "source_ip":         ("source_ip", "src_ip", "srcip"),
    "destination_ip":    ("destination_ip", "dst_ip", "dstip"),
    "source_port":       ("source_port", "src_port", "sport"),
    "destination_port":  ("destination_port", "dst_port", "dport"),
    "protocol":          ("protocol", "proto", "l4_proto"),
}

_ATTACK_META_COLS = [
    ("attack_category",    ("attack_category",    "category")),
    ("attack_subcategory", ("attack_subcategory", "subcategory")),
    ("attack_name",        ("attack_name",        "attack", "name")),
    ("attack_reference",   ("attack_reference",   "reference")),
]


def _pick_col(columns: Iterable[str], candidates: tuple[str, ...]) -> str:
    for c in candidates:
        if c in columns:
            return c
    raise ValueError(f"Missing column. Tried: {list(candidates)}")


def _to_epoch(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        vals = pd.to_numeric(series, errors="coerce")
        if not vals.dropna().empty and vals.dropna().abs().max() > 1e12:
            return vals / 1000.0
        return vals
    dt = pd.to_datetime(series, errors="coerce", utc=True)
    return (dt.astype("int64") / 1e9).astype("float64")


def _norm_proto(val: object) -> str:
    if pd.isna(val):
        return ""
    text = str(val).strip().lower()
    return {"6": "tcp", "17": "udp", "1": "icmp"}.get(text, text)


def _normalize_reference(reference: pd.DataFrame) -> pd.DataFrame:
    """Normalize the ground-truth CSV to a standard internal form."""
    if reference.empty:
        return pd.DataFrame(columns=list(_REF_COL_CANDIDATES) + [c for c, _ in _ATTACK_META_COLS])

    ref = normalize_df_columns(reference)
    mapped: dict[str, pd.Series] = {}
    for dst, candidates in _REF_COL_CANDIDATES.items():
        src = _pick_col(ref.columns, candidates)
        mapped[dst] = ref[src]

    out = pd.DataFrame(mapped)
    out["start_time"] = _to_epoch(out["start_time"])
    out["last_time"]  = _to_epoch(out["last_time"])
    out["source_port"]      = pd.to_numeric(out["source_port"],      errors="coerce").fillna(0).astype(int)
    out["destination_port"] = pd.to_numeric(out["destination_port"], errors="coerce").fillna(0).astype(int)
    out["protocol"] = out["protocol"].map(_norm_proto)

    for dst_col, candidates in _ATTACK_META_COLS:
        src = next((c for c in candidates if c in ref.columns), None)
        out[dst_col] = ref[src] if src else None

    return out


def label_flows(
    flows: pd.DataFrame,
    reference: pd.DataFrame,
    tolerance_sec: float = 2.0,
) -> pd.DataFrame:
    """Label flows with binary attack labels (0=benign, 1=attack).

    All feature columns from *flows* are preserved.  Matching uses the
    flow's 5-tuple and timestamp against the reference's time windows.
    Bidirectional matching is applied (forward and reverse directions).
    """
    labeled = normalize_df_columns(flows).copy()
    missing = [c for c in _MATCH_COLS if c not in labeled.columns]
    if missing:
        raise ValueError(
            f"Flows missing required columns after normalization: {missing}. "
            f"Available: {list(labeled.columns)}"
        )

    labeled["ts"]       = _to_epoch(labeled["ts"])
    labeled["src_port"] = pd.to_numeric(labeled["src_port"], errors="coerce").fillna(0).astype(int)
    labeled["dst_port"] = pd.to_numeric(labeled["dst_port"], errors="coerce").fillna(0).astype(int)
    labeled["proto"]    = labeled["proto"].map(_norm_proto)

    ref_df = _normalize_reference(reference)

    labeled["label"]              = 0
    labeled["attack_category"]    = None
    labeled["attack_subcategory"] = None
    labeled["attack_name"]        = None
    labeled["attack_reference"]   = None

    if ref_df.empty:
        return labeled

    print(f"Labeling {len(labeled)} flows using {len(ref_df)} reference windows "
          f"(tolerance ±{tolerance_sec}s)...")

    for i, flow in labeled.iterrows():
        flow_ts    = float(flow["ts"])
        flow_proto = str(flow["proto"])

        window = ref_df[
            (ref_df["start_time"] - tolerance_sec <= flow_ts)
            & (ref_df["last_time"]  + tolerance_sec >= flow_ts)
            & (ref_df["protocol"] == flow_proto)
        ]
        if window.empty:
            continue

        for _, gt in window.iterrows():
            fwd = (
                flow["src_ip"]   == gt["source_ip"]   and
                flow["dst_ip"]   == gt["destination_ip"] and
                int(flow["src_port"]) == int(gt["source_port"]) and
                int(flow["dst_port"]) == int(gt["destination_port"])
            )
            rev = (
                flow["src_ip"]   == gt["destination_ip"] and
                flow["dst_ip"]   == gt["source_ip"] and
                int(flow["src_port"]) == int(gt["destination_port"]) and
                int(flow["dst_port"]) == int(gt["source_port"])
            )
            if fwd or rev:
                labeled.at[i, "label"]              = 1
                labeled.at[i, "attack_category"]    = gt.get("attack_category")
                labeled.at[i, "attack_subcategory"] = gt.get("attack_subcategory")
                labeled.at[i, "attack_name"]        = gt.get("attack_name")
                labeled.at[i, "attack_reference"]   = gt.get("attack_reference")
                break

    attack_count = int(labeled["label"].sum())
    print(f"Labeled: {attack_count} attacks, {len(labeled) - attack_count} benign")
    return labeled


from modular_inference.training.interfaces import Labeler  # noqa: E402 (avoid circular)


class CSVLabeler(Labeler):
    """Label flows using a ground-truth CSV with time windows and 5-tuple keys."""

    def __init__(self, time_tolerance_sec: float = 2.0) -> None:
        self.time_tolerance_sec = time_tolerance_sec

    def label(self, flows_df: pd.DataFrame, ground_truth_csv: str) -> pd.DataFrame:
        reference = pd.read_csv(ground_truth_csv)
        return label_flows(flows_df, reference, tolerance_sec=self.time_tolerance_sec)
