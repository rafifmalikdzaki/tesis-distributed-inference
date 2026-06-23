#!/usr/bin/env python3
"""Per-process CPU% + RAM sampler for the ablation pipeline.

Samples the three pipeline process classes — RustiFlow extraction, the
``csv_nsq_bridge`` producer, and the XGBoost worker pool (``main.py --engine
nsq``) — plus the system aggregate, at a fixed interval for the whole run.
On SIGTERM/SIGINT it reduces the samples to mean/peak %CPU (with a user:kernel
split) and mean/peak RSS (MB) per class and writes a JSON summary.

This closes audit item C2 (no CPU/memory utilization was ever measured) and is
the missing half of RQ2 (eBPF-vs-libpcap efficiency). It is launched by
``run_custom_ablation.sh`` around each ``make`` cell.

Usage:
    python3 scripts/resource_sampler.py --out /path/resource.json --interval 0.2

%CPU is normalized to a single core (0..100*ncpu, like ``top``); a worker pool
spread over 4 cores can therefore report up to ~400%.
"""

import argparse
import json
import os
import signal
import sys
import time

try:
    import psutil
except ImportError:
    sys.stderr.write("resource_sampler: psutil not installed; skipping resource sampling\n")
    sys.exit(0)

# Process-class match patterns (substring against the full cmdline).
CLASS_PATTERNS = {
    "extract": ["rustiflow"],
    "bridge": ["csv_nsq_bridge.py"],
    "worker": ["main.py --engine nsq", "main.py", "--engine nsq"],
}


def classify(cmdline: str):
    """Return the pipeline class for a process cmdline, or None.

    Order matters: bridge/worker are both python3, so match the most specific
    token first. ``extract`` (rustiflow) is checked before the generic python
    classes so a rustiflow wrapper is never miscounted.
    """
    if any(p in cmdline for p in CLASS_PATTERNS["extract"]):
        return "extract"
    if any(p in cmdline for p in CLASS_PATTERNS["bridge"]):
        return "bridge"
    if "--engine nsq" in cmdline or ("main.py" in cmdline and "nsq" in cmdline):
        return "worker"
    return None


def reduce_samples(samples):
    """Reduce a list of per-tick sample dicts to a per-class summary.

    Each sample tick is::

        {"extract": {"cpu": float, "rss_mb": float, "u": float, "s": float}, ...,
         "system": {"cpu": float, "rss_mb": float}}

    where ``cpu`` is summed across all PIDs in the class that tick, ``u``/``s``
    are cumulative user/system CPU-seconds summed across the class's PIDs.

    Pure function (no psutil) so it is unit-testable.
    """
    classes = set()
    for s in samples:
        classes.update(s.keys())

    out = {}
    for cls in sorted(classes):
        cpus = [s[cls]["cpu"] for s in samples if cls in s]
        rss = [s[cls]["rss_mb"] for s in samples if cls in s]
        if not cpus:
            continue
        entry = {
            "cpu_mean": round(sum(cpus) / len(cpus), 2),
            "cpu_peak": round(max(cpus), 2),
            "rss_mb_mean": round(sum(rss) / len(rss), 2) if rss else 0.0,
            "rss_mb_peak": round(max(rss), 2) if rss else 0.0,
            "n_ticks": len(cpus),
        }
        # user:kernel split from first/last cumulative CPU-times for the class.
        us = [s[cls].get("u") for s in samples if cls in s and s[cls].get("u") is not None]
        ss = [s[cls].get("s") for s in samples if cls in s and s[cls].get("s") is not None]
        if len(us) >= 2 and len(ss) >= 2:
            du = max(us[-1] - us[0], 0.0)
            ds = max(ss[-1] - ss[0], 0.0)
            tot = du + ds
            entry["cpu_user_pct"] = round(100.0 * du / tot, 1) if tot > 0 else 0.0
            entry["cpu_kernel_pct"] = round(100.0 * ds / tot, 1) if tot > 0 else 0.0
        out[cls] = entry
    return out


class Sampler:
    def __init__(self, interval):
        self.interval = interval
        self.samples = []
        self._procs = {}  # pid -> psutil.Process (primed for cpu_percent)
        self._running = True

    def _discover(self):
        live = {}
        for p in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmd = " ".join(p.info["cmdline"] or [])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if not cmd:
                continue
            cls = classify(cmd)
            if cls is None:
                continue
            pid = p.info["pid"]
            if pid == os.getpid():
                continue
            if pid not in self._procs:
                try:
                    proc = psutil.Process(pid)
                    proc.cpu_percent(None)  # prime baseline
                    self._procs[pid] = (proc, cls)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            live[pid] = cls
        # drop dead pids
        for pid in list(self._procs):
            if pid not in live:
                self._procs.pop(pid, None)

    def _tick(self):
        self._discover()
        agg = {}
        for pid, (proc, cls) in list(self._procs.items()):
            try:
                cpu = proc.cpu_percent(None)
                mem = proc.memory_info().rss / (1024 * 1024)
                ct = proc.cpu_times()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                self._procs.pop(pid, None)
                continue
            e = agg.setdefault(cls, {"cpu": 0.0, "rss_mb": 0.0, "u": 0.0, "s": 0.0})
            e["cpu"] += cpu
            e["rss_mb"] += mem
            e["u"] += ct.user
            e["s"] += ct.system
        agg["system"] = {
            "cpu": psutil.cpu_percent(None),
            "rss_mb": psutil.virtual_memory().used / (1024 * 1024),
        }
        if agg:
            self.samples.append(agg)

    def run(self):
        psutil.cpu_percent(None)  # prime system baseline
        while self._running:
            self._tick()
            time.sleep(self.interval)

    def stop(self, *_):
        self._running = False


def main(argv=None):
    p = argparse.ArgumentParser(description="Per-process CPU%/RAM sampler for the ablation pipeline.")
    p.add_argument("--out", required=True, help="Output JSON summary path")
    p.add_argument("--interval", type=float, default=0.2, help="Sample interval seconds (>=1Hz; 5Hz default)")
    args = p.parse_args(argv)

    s = Sampler(args.interval)
    signal.signal(signal.SIGTERM, s.stop)
    signal.signal(signal.SIGINT, s.stop)
    try:
        s.run()
    finally:
        summary = reduce_samples(s.samples)
        summary["_meta"] = {"interval_s": args.interval, "ticks": len(s.samples), "ncpu": psutil.cpu_count()}
        with open(args.out, "w") as f:
            json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
