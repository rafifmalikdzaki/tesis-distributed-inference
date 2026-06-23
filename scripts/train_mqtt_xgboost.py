"""Train an XGBoost IDS model on the MQTT-IoT dataset.

Processes all 5 PCAP→biflow pairs:
  1. Extracts RustiFlow CIC features from each PCAP (skips if CSV exists)
  2. Labels flows via 5-tuple join against the corresponding biflow CSV
  3. Combines all labeled flows into one dataset
  4. Stratified random split (80/20)
  5. Trains XGBoost classifier
  6. Publishes artifacts to modular_inference/models/

Usage:
    python3 scripts/train_mqtt_xgboost.py
    python3 scripts/train_mqtt_xgboost.py --rustiflow-bin RustiFlow/target/release/rustiflow
    python3 scripts/train_mqtt_xgboost.py --output-dir output/training/mqtt_cic --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from tqdm import tqdm

# Allow running from repo root without installing the package
_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from modular_inference.training.extractors.rustiflow import RustiFlowExtractor
from modular_inference.training.labelers.biflow_labeler import BiflowLabeler
from modular_inference.training.publishers.artifact_publisher import ArtifactPublisher
from modular_inference.training.splitters.random_split import RandomSplitter
from modular_inference.training.trainers.xgboost_trainer import XGBoostTrainer

_DATASET_ROOT = _REPO_ROOT / "datasets" / "MQTT-IoT"

# (pcap stem, biflow stem) — poc_combined has no matching biflow CSV
_PAIRS = [
    ("normal",          "biflow_normal"),
    ("mqtt_bruteforce", "biflow_mqtt_bruteforce"),
    ("scan_A",          "biflow_scan_A"),
    ("scan_sU",         "biflow_scan_sU"),
    ("sparta",          "biflow_sparta"),
]


def _parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train XGBoost on MQTT-IoT CIC flows")
    p.add_argument(
        "--rustiflow-bin",
        default="rustiflow",
        help="Path to the rustiflow binary (default: 'rustiflow' on PATH)",
    )
    p.add_argument(
        "--output-dir",
        default="output/training/mqtt_cic",
        help="Directory for intermediate and final artifacts",
    )
    p.add_argument(
        "--test-ratio",
        type=float,
        default=0.2,
        help="Fraction of flows held out for test (default: 0.2)",
    )
    p.add_argument(
        "--n-estimators",
        type=int,
        default=300,
    )
    p.add_argument(
        "--max-depth",
        type=int,
        default=6,
    )
    p.add_argument(
        "--learning-rate",
        type=float,
        default=0.05,
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would run without executing",
    )
    return p.parse_args()


def main() -> int:
    args = _parse()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    extractor = RustiFlowExtractor(
        feature_set="cic",
        rustiflow_bin=args.rustiflow_bin,
        active_timeout=3600,
        idle_timeout=120,
        skip_if_exists=True,
    )
    labeler   = BiflowLabeler()
    splitter  = RandomSplitter(test_ratio=args.test_ratio, random_state=42)
    trainer   = XGBoostTrainer(
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
        learning_rate=args.learning_rate,
        random_state=42,
    )
    publisher = ArtifactPublisher(
        destinations=[
            str(_REPO_ROOT / "modular_inference" / "models"),
            str(_REPO_ROOT / "sec-testbed" / "data" / "models"),
        ],
        publish_mode="copy",
    )

    train_csv = output_dir / "train_cic.csv"
    test_csv  = output_dir / "test_cic.csv"

    if train_csv.exists() and test_csv.exists():
        # Fast path: skip extract → label → combine → split
        print(f"[cache]   Found existing split CSVs, loading directly …")
        print(f"          {train_csv}")
        print(f"          {test_csv}")
        print(f"          (delete these files to force a full re-run)")
        train_df = pd.read_csv(train_csv)
        test_df  = pd.read_csv(test_csv)
        split_meta = {"train_rows": len(train_df), "test_rows": len(test_df)}
        per_file_stats = []
        total_attack = int(pd.concat([train_df, test_df])["label"].sum())
        total_benign = len(train_df) + len(test_df) - total_attack
        print(f"          train={split_meta['train_rows']}  test={split_meta['test_rows']}")
    else:
        all_labeled: list[pd.DataFrame] = []
        per_file_stats: list[dict] = []

        for pcap_stem, biflow_stem in tqdm(_PAIRS, desc="[pipeline] files", unit="file", ncols=80):
            pcap_path   = _DATASET_ROOT / "pcap_files"     / f"{pcap_stem}.pcap"
            biflow_path = _DATASET_ROOT / "biflow_features" / f"{biflow_stem}.csv"
            out_csv     = output_dir / f"flows_cic_{pcap_stem}.csv"

            if args.dry_run:
                print(f"[dry-run] {pcap_path.name} → {out_csv.name} → label via {biflow_path.name}")
                continue

            # Stage 1: Extract
            tqdm.write(f"\n[extract] {pcap_path.name} …")
            extracted_csv = extractor.extract(str(pcap_path), str(out_csv))

            # Stage 2: Label
            tqdm.write(f"[label]   {biflow_path.name} …")
            flows_df = pd.read_csv(extracted_csv)
            labeled_df = labeler.label(flows_df, str(biflow_path))

            n_attack = int(labeled_df["label"].sum())
            n_benign = len(labeled_df) - n_attack
            per_file_stats.append({
                "pcap": pcap_path.name,
                "total":   len(labeled_df),
                "attack":  n_attack,
                "benign":  n_benign,
            })
            all_labeled.append(labeled_df)

        if args.dry_run:
            return 0

        # Stage 3: Combine
        print(f"\n[combine] Concatenating {len(all_labeled)} labeled DataFrames …")
        combined = pd.concat(
            tqdm(all_labeled, desc="  merging", unit="file", ncols=80, leave=False),
            ignore_index=True,
        )
        # Drop any columns that became duplicates after canonical normalization
        # (e.g. "Total Length of Fwd Packet" and "Total Fwd Packet" → same name).
        combined = combined.loc[:, ~combined.columns.duplicated(keep="first")]
        combined_csv = output_dir / "labeled_cic_combined.csv"
        combined.to_csv(combined_csv, index=False)
        total_attack = int(combined["label"].sum())
        total_benign = len(combined) - total_attack
        print(f"         Total: {len(combined)} flows  |  attack={total_attack}  benign={total_benign}  "
              f"ratio={total_attack / len(combined):.3f}")

        # Stage 4: Split
        print(f"\n[split]   stratified random split (test_ratio={args.test_ratio}) …")
        train_df, test_df, split_meta = splitter.split(combined)
        train_df.to_csv(train_csv, index=False)
        test_df.to_csv(test_csv,   index=False)
        print(f"         train={split_meta['train_rows']}  test={split_meta['test_rows']}")

    # Stage 5: Train
    print(f"\n[train]   XGBoost (n_estimators={args.n_estimators}, "
          f"max_depth={args.max_depth}, lr={args.learning_rate}) …")
    model, metrics, feature_columns = trainer.train(train_df, test_df)
    print(f"         precision={metrics['precision']:.3f}  recall={metrics['recall']:.3f}  "
          f"f1={metrics['f1_score']:.3f}  auc={metrics['roc_auc']:.3f}")

    # Stage 6: Publish
    print(f"\n[publish] Writing artifacts …")
    artifact_paths = publisher.publish(
        model=model,
        metrics=metrics,
        feature_columns=feature_columns,
        output_dir=str(output_dir),
        model_name="xgboost_cic",
        split_meta=split_meta,
    )

    manifest = {
        "created_at":     datetime.now(timezone.utc).isoformat(),
        "dataset":        "MQTT-IoT",
        "feature_set":    "cic",
        "model_name":     "xgboost_cic",
        "per_file_stats": per_file_stats,
        "total_flows":    split_meta["train_rows"] + split_meta["test_rows"],
        "attack_flows":   total_attack,
        "benign_flows":   total_benign,
        "split_meta":     split_meta,
        "metrics":        metrics,
        "artifacts":      artifact_paths,
        "train_csv":      str(train_csv),
        "test_csv":       str(test_csv),
    }
    manifest_path = output_dir / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nDone. Manifest: {manifest_path}")
    print(f"      Test set for TCP replay: {test_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
