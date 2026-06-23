"""Column name normalization for heterogeneous IDS datasets.

Mirrors sec-testbed/training/column_normalizer.py so that the inference
pipeline uses exactly the same canonical names as the training pipeline.

Usage:
    from modular_inference.utils.column_normalizer import resolve_column, normalize_keys
    flow = normalize_keys(flow)           # dict → dict with canonical key names
    df   = normalize_df_columns(df)       # DataFrame → DataFrame with canonical column names
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

CANONICAL_ALIASES: dict[str, list[str]] = {
    # --- 5-tuple ---
    "src_ip": [
        "src_ip", "srcip", "source_ip", "ip_src", "s_ip", "ipsrc",
        "Src IP", "Source IP", "src",
    ],
    "dst_ip": [
        "dst_ip", "dstip", "destination_ip", "ip_dst", "d_ip", "ipdst",
        "Dst IP", "Destination IP", "dst",
    ],
    "src_port": [
        "src_port", "sport", "source_port", "prt_src", "srcport", "s_port",
        "Src Port", "Source Port",
    ],
    "dst_port": [
        "dst_port", "dport", "dsport", "destination_port", "prt_dst", "dstport", "d_port",
        "Dst Port", "Destination Port",
    ],
    "proto": [
        "proto", "protocol", "l4_proto", "ip_proto", "protocol_type", "prot",
        "Protocol",
    ],

    # --- Timestamps ---
    "ts": [
        "ts", "timestamp", "flow_timestamp", "first_timestamp", "stime",
        "start_time", "Timestamp", "Flow Start", "flow_start", "time",
    ],

    # --- Flow stats ---
    "flow_duration": ["flow_duration", "duration", "dur", "Flow Duration"],
    "total_fwd_packet": [
        "total_fwd_packet", "tot_fwd_pkts", "fwd_pkts",
        "Total Fwd Packet",
    ],
    "total_bwd_packets": [
        "total_bwd_packets", "tot_bwd_pkts", "bwd_pkts",
        "Total Bwd packets",
    ],
    # Byte totals — semantically distinct from packet counts above
    "total_fwd_length": [
        "total_fwd_length", "total_length_of_fwd_packet", "sbytes",
        "Total Length of Fwd Packet",
    ],
    "total_bwd_length": [
        "total_bwd_length", "total_length_of_bwd_packet", "dbytes",
        "Total Length of Bwd Packet",
    ],
    "flow_bytes_per_s": ["flow_bytes_per_s", "flow_byts_s", "Flow Bytes/s", "flow_bytes_s"],
    "flow_packets_per_s": ["flow_packets_per_s", "flow_pkts_s", "Flow Packets/s", "flow_packets_s"],

    # --- KDD Cup 99 ---
    "src_bytes": ["src_bytes"],
    "dst_bytes": ["dst_bytes"],
    "service":   ["service", "Service"],
    "flag":      ["flag", "Flag", "tcp_flags"],

    # --- Label ---
    "label": [
        "label", "class", "attack", "is_attack", "target",
        "attack_type", "class_label", "Label", "Class",
    ],
}

_REVERSE: dict[str, str] = {}
for _canonical, _aliases in CANONICAL_ALIASES.items():
    _REVERSE[_canonical] = _canonical
    for _alias in _aliases:
        _key = _alias.strip().lower().replace(" ", "_").replace("-", "_").replace("/", "_")
        _key = re.sub(r'_+', '_', _key).strip('_')
        _REVERSE[_key] = _canonical


def to_snake_case(name: str) -> str:
    """Convert any column name to lowercase snake_case."""
    s = name.strip()
    s = s.replace(" ", "_").replace("-", "_").replace("/", "_").replace(".", "_")
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s)
    s = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1_\2', s)
    s = s.lower()
    s = re.sub(r'_+', '_', s)
    return s.strip('_')


def resolve_column(name: str) -> str:
    """Return the canonical snake_case name for a column, resolving known aliases."""
    snake = to_snake_case(name)
    return _REVERSE.get(snake, snake)


def normalize_keys(record: dict) -> dict:
    """Return a new dict with all keys resolved to canonical snake_case names."""
    return {resolve_column(k): v for k, v in record.items()}


def normalize_df_columns(df: "pd.DataFrame") -> "pd.DataFrame":
    """Return a new DataFrame with all column names resolved to canonical snake_case.

    Use this before any training or labeling step when loading a CSV from an
    external dataset (CIC-IDS, UNSW-NB15, KDD Cup 99, RustiFlow output, etc.).
    """
    return df.rename(columns={col: resolve_column(col) for col in df.columns})
