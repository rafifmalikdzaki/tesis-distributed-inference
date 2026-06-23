"""Post-hoc ground-truth labeler for the predictions SQLite DB.

Joins ``predictions.{src_ip, dst_ip, src_port, dst_port, proto}`` against a
biflow reference CSV (``is_attack`` 0/1) and writes the result into
``predictions.true_label`` so the thesis precision/recall/F1 query can run.

Matching is bidirectional (A→B in ref also marks B→A in predictions as
attack) — same semantics as ``label_flows_biflow`` in the training pipeline
at ``modular_inference/training/labelers/biflow_labeler.py``.

CLI:
    python3 -m modular_inference.metrics.label_predictions \\
        <db_path> <biflow_csv> [--run-id RUN_ID]
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from typing import Dict, Iterable, Optional, Set, Tuple


_PROTO_MAP = {"6": "tcp", "17": "udp", "1": "icmp"}

# Column aliases — covers the MQTT-IoT biflow_*.csv format
# (ip_src/prt_src/...) and the canonical RustiFlow/CIC names. Mirrors the
# behaviour of ``modular_inference.utils.column_normalizer.normalize_keys``
# without pulling pandas in (this module runs inside the inference
# container which has no network/pandas).
_COL_ALIASES = {
    "src_ip":   {"src_ip", "srcip", "source_ip", "ip_src", "ipsrc"},
    "dst_ip":   {"dst_ip", "dstip", "destination_ip", "ip_dst", "ipdst"},
    "src_port": {"src_port", "srcport", "source_port", "prt_src", "prtsrc"},
    "dst_port": {"dst_port", "dstport", "destination_port", "prt_dst", "prtdst"},
    "proto":    {"proto", "protocol", "protocol_type"},
    "label":    {"label", "class", "attack", "is_attack", "target"},
}


def _norm_proto(val: object) -> str:
    if val is None:
        return ""
    text = str(val).strip().lower()
    return _PROTO_MAP.get(text, text)


def _resolve_columns(header: list) -> Dict[str, str]:
    """Map canonical names → actual CSV header keys."""
    lc = {h.strip().lower().replace(" ", "_").replace("-", "_"): h for h in header}
    resolved: Dict[str, str] = {}
    for canonical, aliases in _COL_ALIASES.items():
        for alias in aliases:
            if alias in lc:
                resolved[canonical] = lc[alias]
                break
    return resolved


def _build_attack_tuples(biflow_csv: str) -> Set[Tuple[str, str, int, int, str]]:
    """Return the set of attack 5-tuples (forward + reverse) from the biflow CSV."""
    tuples: Set[Tuple[str, str, int, int, str]] = set()
    with open(biflow_csv, newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        cols = _resolve_columns(header)
        required = ("src_ip", "dst_ip", "src_port", "dst_port", "proto", "label")
        missing = [c for c in required if c not in cols]
        if missing:
            raise ValueError(
                f"Biflow CSV missing required columns: {missing}. "
                f"Header: {header}"
            )

        for row in reader:
            try:
                lbl = int(float(row[cols["label"]]))
            except (TypeError, ValueError):
                continue
            if lbl != 1:
                continue
            try:
                sp = int(float(row[cols["src_port"]] or 0))
                dp = int(float(row[cols["dst_port"]] or 0))
            except (TypeError, ValueError):
                continue
            sip = row[cols["src_ip"]]
            dip = row[cols["dst_ip"]]
            pr  = _norm_proto(row[cols["proto"]])
            tuples.add((sip, dip, sp, dp, pr))
            tuples.add((dip, sip, dp, sp, pr))
    return tuples


def _classify(
    rows: Iterable[sqlite3.Row],
    attack_tuples: Set[Tuple[str, str, int, int, str]],
) -> Dict[str, list]:
    """Bucket prediction rows into attack/benign/unmatched UPDATE batches."""
    attack_ids: list = []
    benign_ids: list = []
    unmatched = 0
    for row in rows:
        src_ip = row["src_ip"]
        dst_ip = row["dst_ip"]
        if src_ip is None or dst_ip is None:
            unmatched += 1
            continue
        try:
            src_port = int(row["src_port"]) if row["src_port"] is not None else 0
            dst_port = int(row["dst_port"]) if row["dst_port"] is not None else 0
        except (TypeError, ValueError):
            unmatched += 1
            continue
        proto = _norm_proto(row["proto"])
        key = (src_ip, dst_ip, src_port, dst_port, proto)
        if key in attack_tuples:
            attack_ids.append(row["id"])
        else:
            benign_ids.append(row["id"])
    return {"attack": attack_ids, "benign": benign_ids, "unmatched": unmatched}


def label_predictions_db(
    db_path: str,
    biflow_csv: str,
    run_id: Optional[str] = None,
) -> Dict[str, int]:
    """Update ``predictions.true_label`` in-place from a biflow CSV.

    Returns a counts dict: ``{matched, attacks, benigns, skipped_no_5tuple}``.
    Attack tuples are matched bidirectionally to absorb RustiFlow's
    flow-anchoring ambiguity (which endpoint sent first).
    """
    attack_tuples = _build_attack_tuples(biflow_csv)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    query = (
        "SELECT id, src_ip, dst_ip, src_port, dst_port, proto FROM predictions"
    )
    params: tuple = ()
    if run_id:
        query += " WHERE run_id = ?"
        params = (run_id,)

    cursor.execute(query, params)
    rows = cursor.fetchall()

    buckets = _classify(rows, attack_tuples)

    # Batched UPDATE — chunk to avoid SQLite parameter limit (~999).
    def _update(label: str, ids: list) -> None:
        chunk = 500
        for i in range(0, len(ids), chunk):
            batch = ids[i:i + chunk]
            placeholders = ",".join("?" * len(batch))
            cursor.execute(
                f"UPDATE predictions SET true_label = ? WHERE id IN ({placeholders})",
                (label, *batch),
            )

    _update("1", buckets["attack"])
    _update("0", buckets["benign"])
    conn.commit()
    conn.close()

    total_with_5tuple = len(buckets["attack"]) + len(buckets["benign"])
    return {
        "matched": total_with_5tuple,
        "attacks": len(buckets["attack"]),
        "benigns": len(buckets["benign"]),
        "skipped_no_5tuple": buckets["unmatched"],
        "attack_tuples_in_ref": len(attack_tuples) // 2,
    }


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Label predictions.true_label from a biflow ground-truth CSV."
    )
    parser.add_argument("db", help="Path to results.db")
    parser.add_argument("biflow_csv", help="Path to biflow_*.csv with is_attack column")
    parser.add_argument("--run-id", default=None, help="Limit to a specific run_id")
    args = parser.parse_args(argv)

    print(f"[label] db={args.db}")
    print(f"[label] biflow={args.biflow_csv}")
    if args.run_id:
        print(f"[label] run_id={args.run_id}")

    stats = label_predictions_db(args.db, args.biflow_csv, args.run_id)

    print(
        f"[label] matched={stats['matched']} "
        f"(attacks={stats['attacks']}, benigns={stats['benigns']}) "
        f"skipped_no_5tuple={stats['skipped_no_5tuple']} "
        f"ref_attack_pairs={stats['attack_tuples_in_ref']}"
    )

    if stats["skipped_no_5tuple"] > 0:
        pct_skipped = (
            stats["skipped_no_5tuple"]
            / (stats["matched"] + stats["skipped_no_5tuple"])
            * 100
        )
        if pct_skipped > 20:
            print(
                f"[label] WARNING: {pct_skipped:.1f}% of rows lack 5-tuple data "
                "(predates schema migration). Re-run inference to label them."
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
