"""Biflow-based ground-truth labeler.

Labels RustiFlow-extracted flows by joining on 5-tuple against a biflow CSV
that carries a binary ``is_attack`` column.  No timestamp is required — the
biflow CSVs produced by the MQTT-IoT dataset tool contain only the 5-tuple
and per-direction statistics with no flow start/end timestamps.

Matching is bidirectional: an attack entry (A→B) also marks the reverse
direction (B→A) as attack, since RustiFlow may anchor the flow from either
endpoint depending on which packet it sees first.

When the same 5-tuple appears with mixed labels (benign in one entry, attack
in another), attack wins.
"""

from __future__ import annotations

import pandas as pd

from modular_inference.training.interfaces import Labeler
from modular_inference.utils.column_normalizer import normalize_df_columns

_PROTO_MAP = {"6": "tcp", "17": "udp", "1": "icmp"}


def _norm_proto(val: object) -> str:
    if pd.isna(val):
        return ""
    text = str(val).strip().lower()
    return _PROTO_MAP.get(text, text)


def label_flows_biflow(
    flows: pd.DataFrame,
    reference: pd.DataFrame,
) -> pd.DataFrame:
    """Label *flows* using a biflow reference DataFrame.

    Parameters
    ----------
    flows:
        RustiFlow CIC output.  Must contain src_ip, dst_ip, src_port,
        dst_port, proto after column normalization.
    reference:
        Biflow CSV loaded as a DataFrame.  Must contain ip_src/src_ip,
        ip_dst/dst_ip, prt_src/src_port, prt_dst/dst_port, proto, and
        is_attack/label after normalization.
    """
    labeled = normalize_df_columns(flows).copy()
    ref = normalize_df_columns(reference).copy()

    required = ("src_ip", "dst_ip", "src_port", "dst_port", "proto")
    missing = [c for c in required if c not in labeled.columns]
    if missing:
        raise ValueError(
            f"Flows missing required columns after normalization: {missing}. "
            f"Available: {list(labeled.columns)}"
        )
    ref_missing = [c for c in (*required, "label") if c not in ref.columns]
    if ref_missing:
        raise ValueError(
            f"Reference CSV missing required columns after normalization: {ref_missing}. "
            f"Available: {list(ref.columns)}"
        )

    labeled["src_port"] = pd.to_numeric(labeled["src_port"], errors="coerce").fillna(0).astype(int)
    labeled["dst_port"] = pd.to_numeric(labeled["dst_port"], errors="coerce").fillna(0).astype(int)
    labeled["proto"]    = labeled["proto"].map(_norm_proto)

    ref["src_port"] = pd.to_numeric(ref["src_port"], errors="coerce").fillna(0).astype(int)
    ref["dst_port"] = pd.to_numeric(ref["dst_port"], errors="coerce").fillna(0).astype(int)
    ref["proto"]    = ref["proto"].map(_norm_proto)
    ref["label"]    = pd.to_numeric(ref["label"], errors="coerce").fillna(0).astype(int)

    attack_ref = ref[ref["label"] == 1]

    # Build set of attack 5-tuples (forward + reverse directions)
    attack_tuples: set[tuple] = set()
    for row in attack_ref.itertuples(index=False):
        fwd = (row.src_ip, row.dst_ip, int(row.src_port), int(row.dst_port), row.proto)
        rev = (row.dst_ip, row.src_ip, int(row.dst_port), int(row.src_port), row.proto)
        attack_tuples.add(fwd)
        attack_tuples.add(rev)

    def _is_attack(row: pd.Series) -> int:
        key = (row["src_ip"], row["dst_ip"], int(row["src_port"]), int(row["dst_port"]), row["proto"])
        return 1 if key in attack_tuples else 0

    labeled["label"]              = labeled.apply(_is_attack, axis=1)
    labeled["attack_category"]    = ""
    labeled["attack_subcategory"] = ""
    labeled["attack_name"]        = ""
    labeled["attack_reference"]   = ""

    attack_count = int(labeled["label"].sum())
    from tqdm import tqdm as _tqdm
    _tqdm.write(f"         Labeled: {attack_count} attacks, {len(labeled) - attack_count} benign "
                f"({len(attack_tuples) // 2} attack 5-tuples in reference)")
    return labeled


class BiflowLabeler(Labeler):
    """Label flows using a biflow CSV with 5-tuple + is_attack column (no timestamps)."""

    def label(self, flows_df: pd.DataFrame, ground_truth_csv: str) -> pd.DataFrame:
        reference = pd.read_csv(ground_truth_csv)
        return label_flows_biflow(flows_df, reference)
