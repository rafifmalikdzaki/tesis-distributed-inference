"""Modular training pipeline orchestrator.

Stages:
    1. Extract  — PCAP → RustiFlow feature CSV
    2. Label    — feature CSV + ground-truth CSV → labeled DataFrame
    3. Split    — labeled DataFrame → (train_df, test_df)
    4. Train    — (train_df, test_df) → (model, metrics, feature_columns)
    5. Publish  — model + metadata → artifact files

Usage (programmatic):
    from modular_inference.training.pipeline import TrainingPipeline
    pipeline = TrainingPipeline.from_yaml("examples/config_training_cic.yaml")
    manifest = pipeline.run("data/traffic.pcap", "data/labels.csv")

Usage (CLI):
    python3 -m modular_inference.training examples/config_training_cic.yaml \\
        --pcap data/traffic.pcap --ground-truth data/labels.csv
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from modular_inference.training.config import TrainingConfig, load_training_config
from modular_inference.training.extractors import RustiFlowExtractor
from modular_inference.training.interfaces import Extractor, Labeler, ModelPublisher, Splitter, Trainer
from modular_inference.training.labelers import BiflowLabeler, CSVLabeler
from modular_inference.training.publishers import ArtifactPublisher
from modular_inference.training.splitters import RandomSplitter, TimeSplitter
from modular_inference.training.trainers import RandomForestTrainer, XGBoostTrainer


def _make_extractor(cfg: TrainingConfig) -> Extractor:
    ec = cfg.extractor
    if ec.type == "rustiflow":
        return RustiFlowExtractor(
            feature_set=cfg.feature_set,
            rustiflow_bin=ec.rustiflow_bin,
            active_timeout=ec.active_timeout,
            idle_timeout=ec.idle_timeout,
            threads=ec.threads,
            skip_if_exists=ec.skip_if_exists,
        )
    raise NotImplementedError(f"Extractor type not supported: {ec.type}")


def _make_labeler(cfg: TrainingConfig) -> Labeler:
    lc = cfg.labeler
    if lc.type == "csv":
        return CSVLabeler(time_tolerance_sec=lc.time_tolerance_sec)
    if lc.type == "biflow":
        return BiflowLabeler()
    raise NotImplementedError(f"Labeler type not supported: {lc.type}")


def _make_splitter(cfg: TrainingConfig) -> Splitter:
    sc = cfg.splitter
    if sc.type == "time":
        return TimeSplitter(test_ratio=sc.test_ratio)
    if sc.type == "random":
        return RandomSplitter(test_ratio=sc.test_ratio, random_state=sc.random_state)
    raise NotImplementedError(f"Splitter type not supported: {sc.type}")


def _make_trainer(cfg: TrainingConfig) -> Trainer:
    tc = cfg.trainer
    if tc.type == "xgboost":
        return XGBoostTrainer(
            n_estimators=tc.n_estimators,
            max_depth=tc.max_depth,
            learning_rate=tc.learning_rate,
            random_state=tc.random_state,
        )
    if tc.type == "random_forest":
        return RandomForestTrainer(
            n_estimators=tc.n_estimators,
            max_depth=tc.max_depth if tc.max_depth > 0 else None,
            random_state=tc.random_state,
        )
    raise NotImplementedError(f"Trainer type not supported: {tc.type}")


def _make_publisher(cfg: TrainingConfig) -> ModelPublisher:
    pc = cfg.publisher
    return ArtifactPublisher(
        destinations=pc.destinations,
        publish_mode=pc.publish_mode,
    )


class TrainingPipeline:
    """End-to-end training pipeline: PCAP + ground-truth CSV → trained model artifacts."""

    def __init__(
        self,
        config: TrainingConfig,
        extractor: Optional[Extractor] = None,
        labeler: Optional[Labeler] = None,
        splitter: Optional[Splitter] = None,
        trainer: Optional[Trainer] = None,
        publisher: Optional[ModelPublisher] = None,
    ) -> None:
        self.config    = config
        self.extractor = extractor or _make_extractor(config)
        self.labeler   = labeler   or _make_labeler(config)
        self.splitter  = splitter  or _make_splitter(config)
        self.trainer   = trainer   or _make_trainer(config)
        self.publisher = publisher or _make_publisher(config)

    @classmethod
    def from_yaml(cls, config_path: str) -> "TrainingPipeline":
        return cls(config=load_training_config(config_path))

    def run(
        self,
        pcap_path: str,
        ground_truth_csv: str,
        skip_extraction: bool = False,
    ) -> dict:
        """Run all pipeline stages and return a run manifest dict."""
        cfg = self.config
        output_root = Path(cfg.output_dir).resolve()
        output_root.mkdir(parents=True, exist_ok=True)

        model_name = f"{cfg.trainer.type}_{cfg.feature_set}"
        extracted_csv = str(output_root / f"flows_{cfg.feature_set}.csv")

        manifest: dict = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "config_name": cfg.name,
            "pcap_path": pcap_path,
            "ground_truth_csv": ground_truth_csv,
            "feature_set": cfg.feature_set,
            "model_name": model_name,
        }

        # --- Stage 1: Extract ---
        if skip_extraction and Path(extracted_csv).exists():
            print(f"[1/5] Skipping extraction, using: {extracted_csv}")
        else:
            print(f"[1/5] Extracting {cfg.feature_set} features from PCAP...")
            extracted_csv = self.extractor.extract(pcap_path, extracted_csv)
        manifest["extracted_csv"] = extracted_csv

        # --- Stage 2: Label ---
        print(f"[2/5] Loading flows from {extracted_csv}...")
        flows_df = pd.read_csv(extracted_csv)
        print(f"[2/5] Labeling {len(flows_df)} flows against {ground_truth_csv}...")
        labeled_df = self.labeler.label(flows_df, ground_truth_csv)
        attack_count = int(labeled_df["label"].sum())
        manifest["total_flows"] = len(labeled_df)
        manifest["attack_flows"] = attack_count
        manifest["benign_flows"] = len(labeled_df) - attack_count

        labeled_csv = output_root / f"labeled_{cfg.feature_set}.csv"
        labeled_df.to_csv(labeled_csv, index=False)
        manifest["labeled_csv"] = str(labeled_csv)

        # --- Stage 3: Split ---
        print(f"[3/5] Splitting ({cfg.splitter.type}, test_ratio={cfg.splitter.test_ratio})...")
        train_df, test_df, split_meta = self.splitter.split(labeled_df)
        train_csv = output_root / f"train_{cfg.feature_set}.csv"
        test_csv  = output_root / f"test_{cfg.feature_set}.csv"
        train_df.to_csv(train_csv, index=False)
        test_df.to_csv(test_csv,   index=False)
        manifest["split_meta"] = split_meta

        # --- Stage 4: Train ---
        print(f"[4/5] Training {cfg.trainer.type} on {split_meta['train_rows']} flows...")
        model, metrics, feature_columns = self.trainer.train(train_df, test_df)
        print(f"[4/5] Metrics: precision={metrics['precision']:.3f} "
              f"recall={metrics['recall']:.3f} f1={metrics['f1_score']:.3f}")
        manifest["metrics"] = metrics

        # --- Stage 5: Publish ---
        print(f"[5/5] Publishing artifacts to {cfg.output_dir}...")
        artifact_paths = self.publisher.publish(
            model=model,
            metrics=metrics,
            feature_columns=feature_columns,
            output_dir=str(output_root),
            model_name=model_name,
            split_meta=split_meta,
        )
        manifest["artifacts"] = artifact_paths

        run_manifest_path = output_root / "run_manifest.json"
        run_manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Done. Run manifest: {run_manifest_path}")
        return manifest
