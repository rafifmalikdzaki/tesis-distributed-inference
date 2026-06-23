"""Thesis system-performance metrics: ZLT, PDR, CPU_Util.

These complement the per-flow latency / classification metrics in
``queries.py``. They operate on artefacts produced by a run, not on the
SQLite predictions table directly:

* **PDR** (3.2) — derived from generator counters (tcpreplay log) and the
  application-side processed-flow count.
* **ZLT** (3.1) — sweep harness that replays at increasing rates and reports
  the highest rate at which PDR ≤ ``loss_tol`` (default 0 = strict
  zero-loss).
* **CPU_Util** (3.4) — periodic sampler over ``/proc/stat`` that records
  per-core ``user`` and ``kernel`` time deltas and writes them to a JSONL
  log; ``summarize_cpu_log`` then computes the equation 3.4 average.

All three are deliberately decoupled from the inference pipeline process so
they can be invoked from the host or from a sidecar container without
touching the inference path latency.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence


# ---------------------------------------------------------------------------
# PDR — Packet Drop Rate  (Equation 3.2)
# ---------------------------------------------------------------------------

# tcpreplay summary line: "Actual: 25694 packets ..."
_RE_TCPREPLAY_ACTUAL = re.compile(
    r"Actual:\s*(?P<pkts>\d+)\s+packets\s*\(",
    re.IGNORECASE,
)
# Fallback (older tcpreplay): "Successful packets: 25694"
_RE_TCPREPLAY_SUCCESS = re.compile(
    r"Successful\s+packets:\s*(?P<pkts>\d+)", re.IGNORECASE
)


def parse_tcpreplay_tx_gen(log_path: str) -> Optional[int]:
    """Read tcpreplay output (or attacker_logs/pcap_replay.log) and return
    Tx_Gen — packets emitted by the generator. ``None`` if not found."""
    try:
        text = Path(log_path).read_text(errors="ignore")
    except FileNotFoundError:
        return None
    for pattern in (_RE_TCPREPLAY_ACTUAL, _RE_TCPREPLAY_SUCCESS):
        m = pattern.search(text)
        if m:
            return int(m.group("pkts"))
    return None


def count_rx_app(db_path: str, run_id: Optional[str] = None) -> int:
    """Count predictions emitted by the application (Rx_App)."""
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        if run_id:
            cur.execute(
                "SELECT COUNT(*) FROM predictions WHERE run_id = ?", (run_id,)
            )
        else:
            cur.execute("SELECT COUNT(*) FROM predictions")
        return int(cur.fetchone()[0])
    finally:
        conn.close()


def packet_drop_rate(tx_gen: int, rx_app: int) -> Dict[str, float]:
    """Implements Equation 3.2.

    PDR(%) = ((Tx_Gen − Rx_App) / Tx_Gen) × 100

    Note: this PDR compares *packets generated* against *flows processed*.
    A pcap with N packets typically yields << N flows (one biflow may
    bundle thousands of packets), so a positive PDR here does not directly
    indicate packet loss when Rx_App is in flow units. Use the dedicated
    packet-level Rx counter for the strict thesis interpretation; here we
    report both the percentage and the raw counts so the consumer can
    decide.
    """
    if tx_gen <= 0:
        return {"pdr_pct": 0.0, "tx_gen": tx_gen, "rx_app": rx_app}
    dropped = max(0, tx_gen - rx_app)
    return {
        "pdr_pct": round((dropped / tx_gen) * 100.0, 4),
        "tx_gen": tx_gen,
        "rx_app": rx_app,
        "dropped": dropped,
    }


# ---------------------------------------------------------------------------
# CPU_Util — average per-core utilisation  (Equation 3.4)
# ---------------------------------------------------------------------------

@dataclass
class _CpuSample:
    user: int
    nice: int
    system: int
    idle: int
    iowait: int
    irq: int
    softirq: int
    steal: int

    @property
    def total(self) -> int:
        return (
            self.user + self.nice + self.system + self.idle
            + self.iowait + self.irq + self.softirq + self.steal
        )

    @property
    def user_active(self) -> int:
        return self.user + self.nice

    @property
    def kernel_active(self) -> int:
        return self.system + self.irq + self.softirq


def _read_proc_stat() -> Dict[str, _CpuSample]:
    """Read /proc/stat and return per-cpu raw counters (cpu0, cpu1, …)."""
    samples: Dict[str, _CpuSample] = {}
    with open("/proc/stat", "r") as fh:
        for line in fh:
            if not line.startswith("cpu"):
                break
            parts = line.split()
            name = parts[0]
            if name == "cpu":
                continue  # the aggregate line is the average of the rest
            vals = [int(x) for x in parts[1:9]]
            # pad if /proc/stat has fewer columns on this kernel
            while len(vals) < 8:
                vals.append(0)
            samples[name] = _CpuSample(*vals[:8])
    return samples


def sample_cpu_util(
    duration_s: float,
    interval_s: float = 1.0,
    out_path: Optional[str] = None,
) -> Dict[str, float]:
    """Sample /proc/stat every ``interval_s`` for ``duration_s``.

    Each tick computes per-core (user_active + kernel_active) / total deltas
    and writes a JSONL record to ``out_path`` if given. Returns the final
    Equation 3.4 average across all cores and the whole sample window.
    """
    end = time.monotonic() + duration_s
    prev = _read_proc_stat()
    log_fh = open(out_path, "w") if out_path else None
    try:
        user_sum: Dict[str, float] = {c: 0.0 for c in prev}
        kernel_sum: Dict[str, float] = {c: 0.0 for c in prev}
        ticks = 0
        while time.monotonic() < end:
            time.sleep(interval_s)
            curr = _read_proc_stat()
            ticks += 1
            per_core_record: Dict[str, float] = {}
            for core, c_now in curr.items():
                c_prev = prev.get(core)
                if c_prev is None:
                    continue
                dt = max(1, c_now.total - c_prev.total)
                du = (c_now.user_active - c_prev.user_active) / dt
                dk = (c_now.kernel_active - c_prev.kernel_active) / dt
                user_sum[core] = user_sum.get(core, 0.0) + du
                kernel_sum[core] = kernel_sum.get(core, 0.0) + dk
                per_core_record[core] = round((du + dk) * 100.0, 3)
            if log_fh:
                log_fh.write(
                    json.dumps({"ts": time.time(), "per_core_pct": per_core_record})
                    + "\n"
                )
                log_fh.flush()
            prev = curr

        if ticks == 0 or not user_sum:
            return {"cpu_util_pct": 0.0, "cores": 0, "samples": 0}

        # Equation 3.4: (1/N) * sum over cores of (U_user + U_kernel),
        # averaged again over the time window.
        n_cores = len(user_sum)
        per_core_avg_pct = [
            ((user_sum[c] + kernel_sum[c]) / ticks) * 100.0
            for c in user_sum
        ]
        avg = sum(per_core_avg_pct) / n_cores
        return {
            "cpu_util_pct": round(avg, 3),
            "cores": n_cores,
            "samples": ticks,
            "per_core_avg_pct": [round(x, 3) for x in per_core_avg_pct],
        }
    finally:
        if log_fh:
            log_fh.close()


def summarize_cpu_log(log_path: str) -> Dict[str, float]:
    """Aggregate a CPU sample log (one JSONL line per tick) to Equation 3.4."""
    totals: Dict[str, float] = {}
    counts: Dict[str, int] = {}
    with open(log_path) as fh:
        for line in fh:
            rec = json.loads(line)
            for core, pct in rec.get("per_core_pct", {}).items():
                totals[core] = totals.get(core, 0.0) + pct
                counts[core] = counts.get(core, 0) + 1
    if not totals:
        return {"cpu_util_pct": 0.0, "cores": 0}
    per_core_avg = [totals[c] / counts[c] for c in totals]
    return {
        "cpu_util_pct": round(sum(per_core_avg) / len(per_core_avg), 3),
        "cores": len(totals),
        "per_core_avg_pct": [round(x, 3) for x in per_core_avg],
    }


# ---------------------------------------------------------------------------
# ZLT — Zero-Loss Throughput  (Equation 3.1)
# ---------------------------------------------------------------------------

def zero_loss_throughput(
    rate_samples: Sequence[Dict[str, float]],
    loss_tol: float = 0.0,
) -> Dict[str, float]:
    """Pick the highest input rate at which Loss(R) ≤ ``loss_tol``.

    ``rate_samples`` is a list of ``{"rate_mbps": R, "pdr_pct": L}`` dicts
    produced by repeated replays at increasing R. ``loss_tol=0`` enforces
    the strict ZLT definition (Equation 3.1); raise it to e.g. 0.1 if the
    thesis cites a soft variant.
    """
    eligible = [s for s in rate_samples if s["pdr_pct"] <= loss_tol]
    if not eligible:
        return {"zlt_mbps": 0.0, "loss_tol_pct": loss_tol, "samples": len(rate_samples)}
    best = max(eligible, key=lambda s: s["rate_mbps"])
    return {
        "zlt_mbps": best["rate_mbps"],
        "loss_tol_pct": loss_tol,
        "matched_pdr_pct": best["pdr_pct"],
        "samples": len(rate_samples),
    }


# ---------------------------------------------------------------------------
# CLI dispatch
# ---------------------------------------------------------------------------

def _cli_pdr(args: argparse.Namespace) -> int:
    if args.tx_gen is not None:
        tx_gen = args.tx_gen
    elif args.tcpreplay_log:
        parsed = parse_tcpreplay_tx_gen(args.tcpreplay_log)
        if parsed is None:
            print(f"[pdr] could not parse Tx_Gen from {args.tcpreplay_log}",
                  file=sys.stderr)
            return 2
        tx_gen = parsed
    else:
        print("[pdr] must pass --tx-gen N or --tcpreplay-log PATH",
              file=sys.stderr)
        return 2
    rx_app = count_rx_app(args.db, args.run_id)
    result = packet_drop_rate(tx_gen, rx_app)
    print(json.dumps(result, indent=2))
    return 0


def _cli_cpu(args: argparse.Namespace) -> int:
    result = sample_cpu_util(args.duration, args.interval, args.out)
    print(json.dumps(result, indent=2))
    return 0


def _cli_zlt(args: argparse.Namespace) -> int:
    samples = json.loads(Path(args.samples).read_text())
    result = zero_loss_throughput(samples, args.loss_tol)
    print(json.dumps(result, indent=2))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="modular_inference.metrics.system_metrics",
        description="ZLT, PDR, CPU_Util — thesis system-performance metrics.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pdr = sub.add_parser("pdr", help="Compute Packet Drop Rate (Eq. 3.2)")
    p_pdr.add_argument("db")
    p_pdr.add_argument("--tx-gen", type=int, default=None,
                       help="Total packets sent by traffic generator")
    p_pdr.add_argument("--tcpreplay-log", default=None,
                       help="Parse Tx_Gen from a tcpreplay log file")
    p_pdr.add_argument("--run-id", default=None)
    p_pdr.set_defaults(func=_cli_pdr)

    p_cpu = sub.add_parser("cpu", help="Sample CPU utilisation (Eq. 3.4)")
    p_cpu.add_argument("--duration", type=float, default=30.0,
                       help="Sample window seconds (default 30)")
    p_cpu.add_argument("--interval", type=float, default=1.0,
                       help="Sample interval seconds (default 1)")
    p_cpu.add_argument("--out", default=None, help="Write per-tick JSONL log here")
    p_cpu.set_defaults(func=_cli_cpu)

    p_zlt = sub.add_parser("zlt", help="Pick ZLT from a JSON sample file (Eq. 3.1)")
    p_zlt.add_argument(
        "samples",
        help="Path to JSON list of {rate_mbps, pdr_pct} samples",
    )
    p_zlt.add_argument("--loss-tol", type=float, default=0.0,
                       help="Loss tolerance in %% (default 0 = strict)")
    p_zlt.set_defaults(func=_cli_zlt)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
