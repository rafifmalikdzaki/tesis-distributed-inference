#!/usr/bin/env python3
"""Collapse replicate sweep dirs to mean +/- 95% CI per cell (error bars for figures).

Reads every output/results_ablation/<tier>_rep<N>/summary_results.csv, groups rows by
(tier, parameter-key) across replicates, and emits one row per cell with mean / sd /
95%-CI / n for the thesis-relevant metric columns.

CI uses Student-t (small n): t_{0.975, n-1}. n=1 -> sd/ci blank (single observation).
"""
import argparse
import csv
import glob
import math
import os
import re
from collections import defaultdict

# Parameter columns that identify a unique cell (the grid coordinates).
KEY_COLS = ["pcap", "mbps_rate", "workers", "rustiflow_threads",
            "xgb_threads", "batch_size", "flush_interval_ms"]

# Metrics that land in thesis figures (keeps the output narrow + readable).
METRIC_COLS = [
    "flow_thru_fps", "pred_thru_pps", "replication_factor", "attack_ratio",
    "avg_latency_ms", "inference_ms_per_row",
    "ttd_ingest_feat_mean", "ttd_queue_mean", "ttd_proc_mean", "ttd_infer_mean",
    "cpu_worker_mean", "cpu_worker_peak", "cpu_user_pct", "cpu_kernel_pct",
    "rss_worker_mb_peak", "rss_total_mb_peak",
]

# t_{0.975, df} for small df; df>=30 -> 1.96 normal approx.
T_TABLE = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
           6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}


def t_crit(n):
    df = n - 1
    if df <= 0:
        return float("nan")
    return T_TABLE.get(df, 1.96)


def tier_of(dirname):
    """extend_t1_scaling_rep3 -> extend_t1_scaling."""
    return re.sub(r"_rep\d+$", "", dirname)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="output/results_ablation")
    ap.add_argument("--out", default="output/results_ablation/extend_aggregated.csv")
    ap.add_argument("--glob", default="extend_*_rep*",
                    help="dir glob under --root holding replicate runs")
    args = ap.parse_args()

    paths = sorted(glob.glob(os.path.join(args.root, args.glob, "summary_results.csv")))
    if not paths:
        print(f"⚠️  no replicate CSVs under {args.root}/{args.glob}")
        return 1

    # groups[(tier, keytuple)][metric] = [values...]
    groups = defaultdict(lambda: defaultdict(list))
    keymeta = {}
    for p in paths:
        tier = tier_of(os.path.basename(os.path.dirname(p)))
        for row in csv.DictReader(open(p)):
            try:
                key = tuple(row[k] for k in KEY_COLS)
            except KeyError:
                continue
            gk = (tier, key)
            keymeta[gk] = (tier, row)
            for m in METRIC_COLS:
                v = row.get(m, "")
                try:
                    groups[gk][m].append(float(v))
                except (TypeError, ValueError):
                    pass

    out_cols = ["tier"] + KEY_COLS + ["n"]
    for m in METRIC_COLS:
        out_cols += [f"{m}_mean", f"{m}_sd", f"{m}_ci95"]

    rows_out = []
    for gk in sorted(groups.keys()):
        tier, key = gk
        meta_row = keymeta[gk][1]
        n_obs = max((len(groups[gk][m]) for m in METRIC_COLS), default=0)
        out = {"tier": tier, "n": n_obs}
        for i, k in enumerate(KEY_COLS):
            out[k] = key[i]
        for m in METRIC_COLS:
            vals = groups[gk][m]
            n = len(vals)
            if n == 0:
                mean = sd = ci = ""
            else:
                mean = sum(vals) / n
                if n >= 2:
                    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1))
                    ci = t_crit(n) * sd / math.sqrt(n)
                    sd = round(sd, 4)
                    ci = round(ci, 4)
                else:
                    sd = ci = ""  # single observation: no spread
                mean = round(mean, 4)
            out[f"{m}_mean"] = mean
            out[f"{m}_sd"] = sd
            out[f"{m}_ci95"] = ci
        rows_out.append(out)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=out_cols)
        w.writeheader()
        w.writerows(rows_out)

    # console summary
    print(f"aggregated {len(paths)} replicate CSV(s) -> {len(rows_out)} cells")
    print(f"written: {args.out}")
    by_tier = defaultdict(lambda: [0, 0])
    for r in rows_out:
        by_tier[r["tier"]][0] += 1
        by_tier[r["tier"]][1] = max(by_tier[r["tier"]][1], r["n"])
    for t, (cells, reps) in sorted(by_tier.items()):
        print(f"  {t:24} cells={cells:3d}  reps={reps}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
