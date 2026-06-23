"""Generic dataset trainer — reads a dataset.yaml, trains XGBoost classifier.

Replaces the MQTT-specific entrypoint with a dataset-agnostic one. The pairs and
feature set come from the YAML, so adding a new dataset is just:

  1. Drop pcaps in datasets/<your-set>/pcap_files/
  2. Drop biflow CSVs in datasets/<your-set>/biflow_features/
  3. Write datasets/<your-set>/dataset.yaml (see datasets/MQTT-IoT/dataset.yaml)
  4. Run: make train DATASET=<your-set>

Usage:
    python3 scripts/train_dataset.py datasets/MQTT-IoT/dataset.yaml
    python3 scripts/train_dataset.py datasets/MQTT-IoT/dataset.yaml --dry-run
    python3 scripts/train_dataset.py datasets/MQTT-IoT/dataset.yaml \
        --rustiflow-bin RustiFlow/target/release/rustiflow \
        --output-dir output/training/mqtt_cic
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml
from tqdm import tqdm

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from modular_inference.training.extractors.rustiflow import RustiFlowExtractor
from modular_inference.training.labelers.biflow_labeler import BiflowLabeler
from modular_inference.training.publishers.artifact_publisher import ArtifactPublisher
from modular_inference.training.splitters.random_split import RandomSplitter
from modular_inference.training.trainers.xgboost_trainer import XGBoostTrainer


def _parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train XGBoost from dataset.yaml descriptor")
    p.add_argument("dataset_yaml", help="Path to dataset.yaml")
    p.add_argument("--rustiflow-bin", default="rustiflow")
    p.add_argument("--output-dir", default=None,
                   help="Defaults to output/training/<dataset-name>_<feature_set>")
    p.add_argument("--test-ratio", type=float, default=0.2)
    p.add_argument("--n-estimators", type=int, default=300)
    p.add_argument("--max-depth", type=int, default=6)
    p.add_argument("--learning-rate", type=float, default=0.05)
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args()


def main() -> int:
    args = _parse()
    cfg = yaml.safe_load(Path(args.dataset_yaml).read_text())
    dataset_root = Path(args.dataset_yaml).resolve().parent
    pcap_dir = dataset_root / cfg.get("pcap_dir", "pcap_files")
    biflow_dir = dataset_root / cfg.get("biflow_dir", "biflow_features")
    feature_set = cfg.get("feature_set", "cic")
    model_name = cfg.get("model_name", "xgboost_cic")
    name = cfg["name"]

    pairs = [p for p in cfg["pairs"] if p.get("biflow")]  # labeled-only for training
    if not pairs:
        print("❌ No labeled pairs (pcap+biflow) found in dataset.yaml")
        return 1

    output_dir = Path(args.output_dir or f"output/training/{name}_{feature_set}").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"📂 dataset:    {name}  ({len(pairs)} labeled pairs)")
    print(f"📂 feature:    {feature_set}")
    print(f"📂 output:     {output_dir}")

    extractor = RustiFlowExtractor(feature_set=feature_set, rustiflow_bin=args.rustiflow_bin,
                                    active_timeout=3600, idle_timeout=120, skip_if_exists=True)
    labeler = BiflowLabeler()
    splitter = RandomSplitter(test_ratio=args.test_ratio, random_state=42)
    trainer = XGBoostTrainer(n_estimators=args.n_estimators, max_depth=args.max_depth,
                             learning_rate=args.learning_rate, random_state=42)
    publisher = ArtifactPublisher(
        destinations=[str(_REPO_ROOT / "modular_inference" / "models"),
                      str(_REPO_ROOT / "sec-testbed" / "data" / "models")],
        publish_mode="copy")

    train_csv = output_dir / "train.csv"
    test_csv = output_dir / "test.csv"

    if train_csv.exists() and test_csv.exists():
        print(f"[cache] Found split CSVs, loading directly (delete to re-extract)")
        train_df, test_df = pd.read_csv(train_csv), pd.read_csv(test_csv)
        split_meta = {"train_rows": len(train_df), "test_rows": len(test_df)}
        per_file_stats = []
        total_attack = int(pd.concat([train_df, test_df])["label"].sum())
        total_benign = len(train_df) + len(test_df) - total_attack
    else:
        all_labeled, per_file_stats = [], []
        for pair in tqdm(pairs, desc="[pipeline] pcaps", unit="pcap", ncols=80):
            pcap_path = pcap_dir / pair["pcap"]
            biflow_path = biflow_dir / pair["biflow"]
            out_csv = output_dir / f"flows_{Path(pair['pcap']).stem}.csv"
            if args.dry_run:
                print(f"[dry-run] {pcap_path.name} → {out_csv.name} (label: {biflow_path.name})")
                continue
            tqdm.write(f"\n[extract] {pcap_path.name}")
            extracted = extractor.extract(str(pcap_path), str(out_csv))
            tqdm.write(f"[label]   {biflow_path.name}")
            labeled = labeler.label(pd.read_csv(extracted), str(biflow_path))
            n_attack = int(labeled["label"].sum())
            per_file_stats.append({"pcap": pair["pcap"], "attack_type": pair["attack_type"],
                                   "total": len(labeled), "attack": n_attack,
                                   "benign": len(labeled) - n_attack})
            all_labeled.append(labeled)
        if args.dry_run:
            return 0
        combined = pd.concat(all_labeled, ignore_index=True)
        combined = combined.loc[:, ~combined.columns.duplicated(keep="first")]
        combined.to_csv(output_dir / "labeled_combined.csv", index=False)
        total_attack = int(combined["label"].sum())
        total_benign = len(combined) - total_attack
        print(f"[combine] {len(combined)} flows | attack={total_attack} benign={total_benign}")
        train_df, test_df, split_meta = splitter.split(combined)
        train_df.to_csv(train_csv, index=False)
        test_df.to_csv(test_csv, index=False)

    print(f"\n[train] XGBoost(n={args.n_estimators}, d={args.max_depth}, lr={args.learning_rate})")
    model, metrics, feature_columns = trainer.train(train_df, test_df)
    print(f"        P={metrics['precision']:.3f}  R={metrics['recall']:.3f}  "
          f"F1={metrics['f1_score']:.3f}  AUC={metrics['roc_auc']:.3f}")

    artifact_paths = publisher.publish(
        model=model, metrics=metrics, feature_columns=feature_columns,
        output_dir=str(output_dir), model_name=model_name, split_meta=split_meta)

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": name, "feature_set": feature_set, "model_name": model_name,
        "per_file_stats": per_file_stats, "split_meta": split_meta,
        "total_flows": split_meta["train_rows"] + split_meta["test_rows"],
        "attack_flows": total_attack, "benign_flows": total_benign,
        "metrics": metrics, "artifacts": artifact_paths,
    }
    (output_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"\n✅ Done. Manifest: {output_dir / 'run_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
