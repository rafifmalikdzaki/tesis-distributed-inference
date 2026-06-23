"""CLI entrypoint: python3 -m modular_inference.training <config.yaml> [options]"""

from __future__ import annotations

import argparse
import sys

from modular_inference.training.pipeline import TrainingPipeline


def _parse():
    p = argparse.ArgumentParser(
        description="Train an IDS model from a PCAP + ground-truth label CSV"
    )
    p.add_argument("config", help="Path to training YAML config file")
    p.add_argument("--pcap",          required=True, help="Path to PCAP file")
    p.add_argument("--ground-truth",  required=True, dest="ground_truth",
                   help="Path to ground-truth label CSV")
    p.add_argument("--skip-extraction", action="store_true",
                   help="Skip RustiFlow extraction if CSV already exists")
    return p.parse_args()


def main() -> int:
    args = _parse()
    pipeline = TrainingPipeline.from_yaml(args.config)
    pipeline.run(
        pcap_path=args.pcap,
        ground_truth_csv=args.ground_truth,
        skip_extraction=args.skip_extraction,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
