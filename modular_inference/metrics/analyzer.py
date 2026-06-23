"""Thesis metrics analyzer — prints every metric named in the methodology.

Maps directly onto the equations in Bab 3.6 of the thesis:

* §3.6.1 sistem  — ZLT (3.1), PDR (3.2), TTD (3.3), CPU_Util (3.4)
* §3.6.2 model   — Precision (3.5), Recall (3.6), F1 (3.7)

Run:
    python -m modular_inference.metrics.analyzer <db> [output_dir] \\
        [--tcpreplay-log path] [--tx-gen N] [--cpu-log path] \\
        [--zlt-samples path]
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from modular_inference.metrics.queries import ThesisMetricsExtractor
from modular_inference.metrics.system_metrics import (
    count_rx_app,
    packet_drop_rate,
    parse_tcpreplay_tx_gen,
    summarize_cpu_log,
    zero_loss_throughput,
)


def _print_section(title: str) -> None:
    print(f"\n[{title}]")


def _print_classification(metrics: Dict[str, Any]) -> None:
    _print_section("CLASSIFICATION METRICS — Eq. 3.5/3.6/3.7")
    if metrics.get("error"):
        print(f"  ⚠  {metrics['error']}")
        return
    print(f"  Precision (3.5):  {metrics['precision']:.4f}")
    print(f"  Recall    (3.6):  {metrics['recall']:.4f}")
    print(f"  F1-Score  (3.7):  {metrics['f1_score']:.4f}")
    print(f"  Accuracy:         {metrics['accuracy']:.4f}")
    if "tp" in metrics:
        print(
            f"  Confusion: TP={metrics['tp']}  FP={metrics['fp']}"
            f"  FN={metrics['fn']}  TN={metrics['tn']}"
        )
    print(f"  Labeled predictions: {metrics['total_predictions']}")


def _print_ttd(ttd: Dict[str, Any], breakdown: Dict[str, Any]) -> None:
    _print_section("TIME-TO-DECISION — Eq. 3.3  (TTD = T_ingest + T_feat + T_batch + T_infer)")
    print(f"  Min:  {ttd['min_ttd_ms']:.3f} ms")
    print(f"  Avg:  {ttd['avg_ttd_ms']:.3f} ms")
    print(f"  Max:  {ttd['max_ttd_ms']:.3f} ms")
    if ttd.get("p50_ttd_ms", 0) > 0:
        print(f"  P50:  {ttd['p50_ttd_ms']:.3f} ms")
        print(f"  P95:  {ttd['p95_ttd_ms']:.3f} ms")
        print(f"  P99:  {ttd['p99_ttd_ms']:.3f} ms")

    # Map per-phase averages onto the thesis decomposition. The kernel-side
    # T_ingest + RustiFlow-side T_feat are NOT observable inside the Python
    # pipeline; they are reported separately when a RustiFlow timing log is
    # available, and are implicit inside the gap between packet capture and
    # CSV row arrival otherwise.
    t_batch  = breakdown["ingestion_ms"] + breakdown["preprocessing_ms"] + breakdown["reasoning_ms"]
    t_infer  = breakdown["inference_ms"]
    t_post   = breakdown["postprocessing_ms"]
    print()
    print(f"  T_ingest (kernel XDP):       not measured in Python pipeline")
    print(f"  T_feat   (RustiFlow user):   not measured in Python pipeline")
    print(f"  T_batch  (ingest+pre+reason): {t_batch:.3f} ms")
    print(f"  T_infer  (model forward):     {t_infer:.3f} ms")
    print(f"  + postprocess:                {t_post:.3f} ms")
    print(f"  observed sum:                 {breakdown['total_ms']:.3f} ms")


def _print_models(models) -> None:
    _print_section("MODEL COMPARISON")
    if not models:
        print("  (no predictions)")
        return
    print(f"  {'Model':<20} {'Predictions':<12} {'Avg Latency':<15} {'Avg Conf':<12}")
    print(f"  {'-'*59}")
    for m in models:
        print(
            f"  {m['model']:<20} {m['predictions']:<12} "
            f"{m['avg_latency_ms']:<15.3f} {m['avg_confidence']:<12.4f}"
        )


def _print_pdr(pdr: Dict[str, Any]) -> None:
    _print_section("PACKET DROP RATE — Eq. 3.2")
    print(f"  Tx_Gen (generator): {pdr['tx_gen']}")
    print(f"  Rx_App (predictions):  {pdr['rx_app']}")
    print(f"  PDR(%): {pdr['pdr_pct']:.4f}")
    print("  Note: Tx_Gen is packets, Rx_App is flows — many packets bundle "
          "into one biflow, so a positive PDR here does NOT necessarily mean "
          "packet loss. Use packet-level Rx counts for the strict thesis "
          "interpretation.")


def _print_cpu(cpu: Dict[str, Any]) -> None:
    _print_section("CPU UTILISATION — Eq. 3.4")
    print(f"  CPU_Util(avg over {cpu.get('cores', 0)} cores): "
          f"{cpu['cpu_util_pct']:.3f} %")
    per_core = cpu.get("per_core_avg_pct")
    if per_core:
        print("  Per-core average %:", per_core)


def _print_zlt(zlt: Dict[str, Any]) -> None:
    _print_section("ZERO-LOSS THROUGHPUT — Eq. 3.1")
    if zlt["zlt_mbps"] <= 0:
        print(f"  No rate sample met PDR ≤ {zlt['loss_tol_pct']:.3f}%.")
    else:
        print(f"  ZLT = {zlt['zlt_mbps']:.3f} Mbps  "
              f"(loss tolerance: {zlt['loss_tol_pct']:.3f}%, "
              f"matched PDR: {zlt.get('matched_pdr_pct', 0):.3f}%)")
    print(f"  samples evaluated: {zlt['samples']}")


def analyze_database(
    db_path: str,
    output_dir: Optional[str] = None,
    tx_gen: Optional[int] = None,
    tcpreplay_log: Optional[str] = None,
    cpu_log: Optional[str] = None,
    zlt_samples_path: Optional[str] = None,
) -> bool:
    """Analyze a results DB and print every thesis-defined metric we can compute."""
    if not Path(db_path).exists():
        print(f"Error: Database not found: {db_path}")
        return False

    print(f"\n{'='*60}")
    print("THESIS METRICS ANALYSIS")
    print(f"{'='*60}")
    print(f"Database: {db_path}")

    summary: Dict[str, Any] = {}

    try:
        with ThesisMetricsExtractor(db_path) as extractor:
            metrics  = extractor.precision_recall_f1()
            ttd      = extractor.total_time_detection()
            breakdown= extractor.latency_breakdown()
            models   = extractor.model_comparison()

            _print_classification(metrics)
            _print_ttd(ttd, breakdown)
            _print_models(models)

            summary["classification"]  = metrics
            summary["ttd"]              = ttd
            summary["latency_breakdown"] = breakdown
            summary["model_comparison"] = models

            # System-performance metrics — optional, only when the user
            # supplied the relevant log/sample file.
            if tx_gen is None and tcpreplay_log:
                tx_gen = parse_tcpreplay_tx_gen(tcpreplay_log)
                if tx_gen is None:
                    print(f"\n[pdr] could not parse Tx_Gen from {tcpreplay_log}")
            if tx_gen is not None:
                rx_app = count_rx_app(db_path)
                pdr = packet_drop_rate(tx_gen, rx_app)
                _print_pdr(pdr)
                summary["pdr"] = pdr

            if cpu_log:
                cpu = summarize_cpu_log(cpu_log)
                _print_cpu(cpu)
                summary["cpu_util"] = cpu

            if zlt_samples_path:
                samples = json.loads(Path(zlt_samples_path).read_text())
                zlt = zero_loss_throughput(samples)
                _print_zlt(zlt)
                summary["zlt"] = zlt

            if output_dir:
                output_path = Path(output_dir)
                output_path.mkdir(parents=True, exist_ok=True)
                csv_file  = output_path / "predictions.csv"
                json_file = output_path / "analysis_summary.json"
                extractor.export_to_csv(str(csv_file))
                with open(json_file, "w") as f:
                    json.dump(summary, f, indent=2)
                _print_section("EXPORTS")
                print(f"  CSV: {csv_file}")
                print(f"  Summary JSON: {json_file}")

        print(f"\n{'='*60}\n")
        return True

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return False


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="modular_inference.metrics.analyzer",
        description="Print thesis metrics (3.1–3.7) for a results.db.",
    )
    parser.add_argument("db", help="Path to results.db")
    parser.add_argument("output_dir", nargs="?", default=None,
                        help="Optional directory for CSV/JSON exports")
    parser.add_argument("--tx-gen", type=int, default=None,
                        help="Total packets emitted by tcpreplay (for PDR)")
    parser.add_argument("--tcpreplay-log", default=None,
                        help="Parse Tx_Gen from a tcpreplay log file")
    parser.add_argument("--cpu-log", default=None,
                        help="JSONL file from system_metrics cpu sampler")
    parser.add_argument("--zlt-samples", default=None,
                        help="JSON list of {rate_mbps, pdr_pct} samples")
    # Backwards-compat: allow legacy "analyzer.py <db> <subcmd>" form by
    # ignoring unknown trailing tokens that are not flags.
    args, _ = parser.parse_known_args(argv)
    return args


if __name__ == "__main__":
    args = _parse_args(sys.argv[1:])
    ok = analyze_database(
        db_path=args.db,
        output_dir=args.output_dir if args.output_dir and not args.output_dir.startswith("--") else None,
        tx_gen=args.tx_gen,
        tcpreplay_log=args.tcpreplay_log,
        cpu_log=args.cpu_log,
        zlt_samples_path=args.zlt_samples,
    )
    sys.exit(0 if ok else 1)
