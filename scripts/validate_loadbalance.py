#!/usr/bin/env python3
"""Validation gate for the load-balance ablation re-run.

Reads a summary_results.csv produced by the instrumented run_custom_ablation.sh and
asserts the three things the re-run exists to prove (audit C1/C2/C3 + Part C):

  1. replication_factor ~= 1.0  -> load-balance, not fan-out. Under fan-out with N
     workers it would sit near N (the old data: mean 9.22). Threshold: mean < 1.5,
     max < 3.0 (small slack for NSQ requeue / flow-boundary jitter).
  2. resource sampler populated -> CPU%/RSS columns non-empty (audit C2 closed).
  3. granular TTD populated -> ttd_queue_mean non-empty (audit D9/Part C.a closed).

Exit code: 0 if PASS, 1 if FAIL or the CSV is missing/empty. Prints a human summary;
the wrapper tees it to VALIDATION.txt and only writes the .DONE sentinel on PASS.
"""

import csv
import statistics
import sys


def _floats(rows, col):
    out = []
    for r in rows:
        v = (r.get(col) or "").strip()
        if v in ("", "ERROR", "None"):
            continue
        try:
            out.append(float(v))
        except ValueError:
            pass
    return out


def main(argv=None):
    argv = argv or sys.argv[1:]
    if not argv:
        print("usage: validate_loadbalance.py <summary_results.csv>")
        return 1
    path = argv[0]
    try:
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        print(f"FAIL: summary CSV not found: {path}")
        return 1

    data_rows = [r for r in rows if (r.get("replication_factor") or "").strip() not in ("", "ERROR")]
    n_err = len(rows) - len(data_rows)
    print(f"== load-balance validation: {path} ==")
    print(f"rows: {len(rows)} total, {len(data_rows)} valid, {n_err} ERROR")
    if not data_rows:
        print("FAIL: no valid rows to validate.")
        return 1

    checks = []

    # (1) replication_factor ~= 1.0
    repl = _floats(data_rows, "replication_factor")
    if repl:
        rmean, rmax, rmin = statistics.mean(repl), max(repl), min(repl)
        ok_repl = rmean < 1.5 and rmax < 3.0
        print(f"[{'PASS' if ok_repl else 'FAIL'}] replication_factor  mean={rmean:.3f} "
              f"min={rmin:.3f} max={rmax:.3f}  (want mean<1.5, max<3.0; fan-out would be ~workers)")
        checks.append(ok_repl)
    else:
        print("[FAIL] replication_factor column empty"); checks.append(False)

    # (2) resource sampler populated
    cpu = _floats(data_rows, "cpu_worker_mean")
    rss = _floats(data_rows, "rss_worker_mb_peak")
    ok_res = len(cpu) > 0 and len(rss) > 0
    print(f"[{'PASS' if ok_res else 'FAIL'}] resource sampler   cpu_worker_mean n={len(cpu)} "
          f"(e.g. {cpu[0] if cpu else 'n/a'}%), rss_worker_mb_peak n={len(rss)} "
          f"(e.g. {rss[0] if rss else 'n/a'} MB)")
    checks.append(ok_res)

    # (3) granular TTD populated
    tq = _floats(data_rows, "ttd_queue_mean")
    tif = _floats(data_rows, "ttd_ingest_feat_mean")
    ok_ttd = len(tq) > 0
    print(f"[{'PASS' if ok_ttd else 'FAIL'}] granular TTD       ttd_queue_mean n={len(tq)} "
          f"(e.g. {tq[0] if tq else 'n/a'} ms), ttd_ingest_feat_mean n={len(tif)}")
    checks.append(ok_ttd)

    verdict = all(checks)
    print(f"\nVERDICT: {'PASS — load-balance data is valid; Phase 2 may proceed.' if verdict else 'FAIL — do not sync docs on this data.'}")
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
