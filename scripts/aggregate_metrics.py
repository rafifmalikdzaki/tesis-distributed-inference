#!/usr/bin/env python3
"""Aggregate per-cell metrics.txt confusion matrices into per-pcap detection metrics.

Each archived run dir (run_<pcap>_mbps..._bs..._flush.../metrics.txt) holds a confusion
matrix from `make metrics` (biflow ground truth). Detection quality is a per-pcap property
(config affects throughput/latency, not which class a flow belongs to), so we pool the
confusion counts across all configs of a pcap and recompute P/R/F1/specificity/FPR from the
pooled totals — and also report per-cell P/R/F1 spread to show stability.

Resolves audit F1 (benign FPR), D3 (specificity/FPR), D4 (clean P/R/F1 under repl≈1).
NOTE: the PDR printed in metrics.txt is the flow-based one (audit D6, unusable); packet-based
PDR needs a packet-level Rx source not in these files — reported as a gap, not computed here.
"""
import argparse
import csv
import glob
import os
import re
import statistics as st
from collections import defaultdict

CONF_RE = re.compile(r"Confusion:\s*TP=(\d+)\s+FP=(\d+)\s+FN=(\d+)\s+TN=(\d+)")
P_RE = re.compile(r"Precision \(3\.5\):\s*([\d.]+)")
R_RE = re.compile(r"Recall\s+\(3\.6\):\s*([\d.]+)")
F1_RE = re.compile(r"F1-Score\s+\(3\.7\):\s*([\d.]+)")
MATCH_RE = re.compile(r"matched=(\d+)\s+\(attacks=(\d+),\s*benigns=(\d+)\)")
PCAP_RE = re.compile(r"run_(.+?)_mbps")


def safe_div(a, b):
    return a / b if b else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root",
                    default="output/results_ablation/custom_sweep_loadbalance")
    ap.add_argument("--out",
                    default="output/results_ablation/custom_sweep_loadbalance/detection_aggregated.csv")
    args = ap.parse_args()

    paths = sorted(glob.glob(os.path.join(args.root, "run_*", "metrics.txt")))
    if not paths:
        print(f"⚠️  no metrics.txt under {args.root}/run_*")
        return 1

    # per-pcap pooled confusion + per-cell P/R/F1 lists
    pool = defaultdict(lambda: dict(TP=0, FP=0, FN=0, TN=0, n=0,
                                    atk=0, ben=0, P=[], R=[], F1=[]))
    for p in paths:
        m = PCAP_RE.search(os.path.basename(os.path.dirname(p)))
        if not m:
            continue
        pcap = m.group(1)
        txt = open(p).read()
        cm = CONF_RE.search(txt)
        if not cm:
            continue
        tp, fp, fn, tn = map(int, cm.groups())
        d = pool[pcap]
        d["TP"] += tp; d["FP"] += fp; d["FN"] += fn; d["TN"] += tn; d["n"] += 1
        mm = MATCH_RE.search(txt)
        if mm:
            d["atk"] += int(mm.group(2)); d["ben"] += int(mm.group(3))
        for rx, key in ((P_RE, "P"), (R_RE, "R"), (F1_RE, "F1")):
            mr = rx.search(txt)
            if mr:
                d[key].append(float(mr.group(1)))

    rows = []
    for pcap in sorted(pool):
        d = pool[pcap]
        tp, fp, fn, tn = d["TP"], d["FP"], d["FN"], d["TN"]
        prec = safe_div(tp, tp + fp)
        rec = safe_div(tp, tp + fn)
        f1 = safe_div(2 * prec * rec, prec + rec) if (prec and rec) else None
        spec = safe_div(tn, tn + fp)
        fpr = safe_div(fp, fp + tn)
        is_benign = (tp + fn) == 0  # no positive class
        rows.append(dict(
            pcap=pcap, n_cells=d["n"],
            TP=tp, FP=fp, FN=fn, TN=tn,
            gt_attacks=d["atk"], gt_benigns=d["ben"],
            precision=round(prec, 4) if prec is not None else "",
            recall=round(rec, 4) if rec is not None else "",
            f1=round(f1, 4) if f1 is not None else "",
            specificity=round(spec, 4) if spec is not None else "",
            fpr=round(fpr, 6) if fpr is not None else "",
            note="benign: no positive class -> use specificity/FPR" if is_benign else "",
        ))

    cols = ["pcap", "n_cells", "TP", "FP", "FN", "TN", "gt_attacks", "gt_benigns",
            "precision", "recall", "f1", "specificity", "fpr", "note"]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader(); w.writerows(rows)

    print(f"parsed {len(paths)} metrics.txt -> {len(rows)} pcaps (pooled confusion)")
    print(f"written: {args.out}\n")
    print(f"{'pcap':16} {'cells':>5} {'precision':>9} {'recall':>7} {'f1':>7} "
          f"{'specif':>7} {'FPR':>9}")
    for r in rows:
        print(f"{r['pcap']:16} {r['n_cells']:>5} {str(r['precision']):>9} "
              f"{str(r['recall']):>7} {str(r['f1']):>7} {str(r['specificity']):>7} "
              f"{str(r['fpr']):>9}  {r['note']}")
    # per-cell stability
    print("\nper-cell P/R/F1 spread (stability across the 36 configs/pcap):")
    for pcap in sorted(pool):
        d = pool[pcap]
        for key in ("P", "R", "F1"):
            v = d[key]
            if v and (max(v) - min(v)) > 1e-6:
                print(f"  {pcap:16} {key}: min={min(v):.4f} max={max(v):.4f} "
                      f"mean={st.mean(v):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
