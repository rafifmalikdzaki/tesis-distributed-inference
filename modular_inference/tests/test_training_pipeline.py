"""Unit tests for the modular training pipeline.

All tests use synthetic in-memory data — no PCAP or rustiflow binary required.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_flow_df(n=200, n_attack=40, seed=0) -> pd.DataFrame:
    """Synthetic labeled flow DataFrame with ts + 5 numeric features."""
    rng = np.random.default_rng(seed)
    ts = np.sort(rng.uniform(1_600_000_000, 1_600_100_000, n))
    feats = {f"feat_{i}": rng.random(n).astype(np.float32) for i in range(5)}
    labels = np.zeros(n, dtype=int)
    labels[:n_attack] = 1
    rng.shuffle(labels)
    return pd.DataFrame({"ts": ts, "label": labels, **feats})


def _make_ground_truth_csv(tmp_path: Path) -> Path:
    """Ground-truth CSV with two attack time windows."""
    csv = tmp_path / "labels.csv"
    csv.write_text(
        "start_time,last_time,source_ip,destination_ip,source_port,destination_port,protocol,attack_category\n"
        "1600010000,1600020000,10.0.0.1,10.0.0.2,1234,80,tcp,dos\n"
        "1600030000,1600040000,10.0.0.3,10.0.0.4,5678,443,tcp,scan\n"
    )
    return csv


def _make_flow_csv(tmp_path: Path) -> Path:
    """Flow CSV that partially overlaps the ground-truth windows."""
    rows = [
        "ts,src_ip,dst_ip,src_port,dst_port,proto,flow_duration\n",
        "1600015000,10.0.0.1,10.0.0.2,1234,80,tcp,1.0\n",   # attack window 1
        "1600035000,10.0.0.3,10.0.0.4,5678,443,tcp,2.0\n",  # attack window 2
        "1600050000,192.168.1.1,192.168.1.2,9999,8080,tcp,3.0\n",  # benign
    ]
    csv = tmp_path / "flows.csv"
    csv.write_text("".join(rows))
    return csv


# ---------------------------------------------------------------------------
# Column normalizer
# ---------------------------------------------------------------------------

class TestNormalizeDfColumns:
    def test_canonical_passthrough(self):
        from modular_inference.utils.column_normalizer import normalize_df_columns
        df = pd.DataFrame({"src_ip": ["1.2.3.4"], "dst_ip": ["5.6.7.8"]})
        out = normalize_df_columns(df)
        assert list(out.columns) == ["src_ip", "dst_ip"]

    def test_alias_resolution(self):
        from modular_inference.utils.column_normalizer import normalize_df_columns
        df = pd.DataFrame({"Source IP": ["1.2.3.4"], "Destination IP": ["5.6.7.8"], "Protocol": ["tcp"]})
        out = normalize_df_columns(df)
        assert "src_ip" in out.columns
        assert "dst_ip" in out.columns
        assert "proto" in out.columns


# ---------------------------------------------------------------------------
# Labeler
# ---------------------------------------------------------------------------

class TestCSVLabeler:
    def test_labels_matching_flows(self, tmp_path):
        from modular_inference.training.labelers import CSVLabeler
        flow_csv = _make_flow_csv(tmp_path)
        gt_csv   = _make_ground_truth_csv(tmp_path)

        labeler = CSVLabeler(time_tolerance_sec=2.0)
        flows_df = pd.read_csv(flow_csv)
        labeled  = labeler.label(flows_df, str(gt_csv))

        assert "label" in labeled.columns
        attack_count = labeled["label"].sum()
        assert attack_count == 2, f"Expected 2 attacks, got {attack_count}"

    def test_benign_flows_not_labeled(self, tmp_path):
        from modular_inference.training.labelers import CSVLabeler
        flow_csv = _make_flow_csv(tmp_path)
        gt_csv   = _make_ground_truth_csv(tmp_path)

        labeler  = CSVLabeler(time_tolerance_sec=2.0)
        flows_df = pd.read_csv(flow_csv)
        labeled  = labeler.label(flows_df, str(gt_csv))

        benign_rows = labeled[labeled["label"] == 0]
        assert len(benign_rows) == 1
        assert benign_rows.iloc[0]["src_ip"] == "192.168.1.1"

    def test_preserves_all_feature_columns(self, tmp_path):
        from modular_inference.training.labelers import CSVLabeler
        flow_csv = _make_flow_csv(tmp_path)
        gt_csv   = _make_ground_truth_csv(tmp_path)

        labeler  = CSVLabeler()
        flows_df = pd.read_csv(flow_csv)
        labeled  = labeler.label(flows_df, str(gt_csv))

        assert "flow_duration" in labeled.columns
        assert "label" in labeled.columns

    def test_empty_reference_labels_all_benign(self, tmp_path):
        from modular_inference.training.labelers.csv_labeler import label_flows
        empty_ref_csv = tmp_path / "empty.csv"
        empty_ref_csv.write_text("start_time,last_time,source_ip,destination_ip,source_port,destination_port,protocol\n")
        flows_df  = pd.read_csv(_make_flow_csv(tmp_path))
        reference = pd.read_csv(empty_ref_csv)
        labeled   = label_flows(flows_df, reference)
        assert labeled["label"].sum() == 0


# ---------------------------------------------------------------------------
# Splitters
# ---------------------------------------------------------------------------

class TestTimeSplitter:
    def test_split_is_chronological(self):
        from modular_inference.training.splitters import TimeSplitter
        df = _make_flow_df()
        train, test, meta = TimeSplitter(test_ratio=0.2).split(df)
        assert train["ts"].max() <= test["ts"].min()
        assert meta["split_mode"] == "time"

    def test_split_ratios_approximate(self):
        from modular_inference.training.splitters import TimeSplitter
        df = _make_flow_df(n=100)
        train, test, _ = TimeSplitter(test_ratio=0.2).split(df)
        assert len(test) == 20
        assert len(train) == 80

    def test_raises_on_empty(self):
        from modular_inference.training.splitters import TimeSplitter
        with pytest.raises(ValueError, match="empty"):
            TimeSplitter().split(pd.DataFrame())


class TestRandomSplitter:
    def test_split_sizes(self):
        from modular_inference.training.splitters import RandomSplitter
        df = _make_flow_df(n=100)
        train, test, meta = RandomSplitter(test_ratio=0.2).split(df)
        assert len(train) + len(test) == 100
        assert meta["split_mode"] == "random"

    def test_stratification_preserved(self):
        from modular_inference.training.splitters import RandomSplitter
        df = _make_flow_df(n=100, n_attack=50)
        _, test, _ = RandomSplitter(test_ratio=0.2, random_state=0).split(df)
        attack_ratio = test["label"].mean()
        assert 0.4 <= attack_ratio <= 0.6


# ---------------------------------------------------------------------------
# Trainers
# ---------------------------------------------------------------------------

class TestXGBoostTrainer:
    def test_train_returns_model_metrics_features(self):
        from modular_inference.training.trainers import XGBoostTrainer
        df = _make_flow_df(n=200, n_attack=50)
        train = df.iloc[:160]
        test  = df.iloc[160:]
        model, metrics, features = XGBoostTrainer(n_estimators=10).train(train, test)
        assert model is not None
        assert {"precision", "recall", "f1_score"} <= metrics.keys()
        assert features  # non-empty

    def test_raises_on_single_class(self):
        from modular_inference.training.trainers import XGBoostTrainer
        df = _make_flow_df(n=100, n_attack=0)  # all benign
        with pytest.raises(ValueError, match="both benign and attack"):
            XGBoostTrainer(n_estimators=5).train(df, df)


class TestRandomForestTrainer:
    def test_train_returns_model_metrics_features(self):
        from modular_inference.training.trainers import RandomForestTrainer
        df = _make_flow_df(n=200, n_attack=50)
        train = df.iloc[:160]
        test  = df.iloc[160:]
        model, metrics, features = RandomForestTrainer(n_estimators=10).train(train, test)
        assert model is not None
        assert "f1_score" in metrics
        assert features

    def test_feature_columns_exclude_non_features(self):
        from modular_inference.training.trainers import RandomForestTrainer
        df = _make_flow_df(n=100, n_attack=30)
        train = df.iloc[:80]
        test  = df.iloc[80:]
        _, _, features = RandomForestTrainer(n_estimators=5).train(train, test)
        assert "label" not in features
        assert "ts" not in features


# ---------------------------------------------------------------------------
# Publisher
# ---------------------------------------------------------------------------

class TestArtifactPublisher:
    def test_writes_joblib_and_features_json(self, tmp_path):
        from sklearn.ensemble import RandomForestClassifier
        from modular_inference.training.publishers import ArtifactPublisher

        model = RandomForestClassifier(n_estimators=2).fit(
            np.random.rand(10, 3), np.array([0, 1] * 5)
        )
        publisher = ArtifactPublisher()
        paths = publisher.publish(
            model=model,
            metrics={"precision": 0.9, "recall": 0.8, "f1_score": 0.85},
            feature_columns=["a", "b", "c"],
            output_dir=str(tmp_path),
            model_name="rf_cic",
        )
        assert Path(paths["joblib_path"]).exists()
        assert Path(paths["features_path"]).exists()
        features = json.loads(Path(paths["features_path"]).read_text())
        assert features["feature_columns"] == ["a", "b", "c"]

    def test_publishes_to_destination(self, tmp_path):
        from sklearn.ensemble import RandomForestClassifier
        from modular_inference.training.publishers import ArtifactPublisher

        dest = tmp_path / "dest"
        model = RandomForestClassifier(n_estimators=2).fit(
            np.random.rand(10, 3), np.array([0, 1] * 5)
        )
        publisher = ArtifactPublisher(destinations=[str(dest)])
        publisher.publish(
            model=model,
            metrics={"precision": 0.9, "recall": 0.8, "f1_score": 0.85},
            feature_columns=["a", "b", "c"],
            output_dir=str(tmp_path / "primary"),
            model_name="rf_basic",
        )
        assert (dest / "rf_basic.joblib").exists()


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

class TestTrainingConfigLoader:
    def test_loads_valid_yaml(self, tmp_path):
        from modular_inference.training.config import load_training_config
        cfg_file = tmp_path / "cfg.yaml"
        cfg_file.write_text(
            "name: test\nfeature_set: cic\noutput_dir: /tmp/out\n"
            "trainer:\n  type: random_forest\n  n_estimators: 50\n"
        )
        cfg = load_training_config(str(cfg_file))
        assert cfg.feature_set == "cic"
        assert cfg.trainer.type == "random_forest"
        assert cfg.trainer.n_estimators == 50

    def test_rejects_invalid_feature_set(self, tmp_path):
        from modular_inference.training.config import load_training_config
        cfg_file = tmp_path / "bad.yaml"
        cfg_file.write_text("name: x\nfeature_set: bogus\noutput_dir: /tmp\n")
        with pytest.raises(ValueError, match="not supported"):
            load_training_config(str(cfg_file))


# ---------------------------------------------------------------------------
# Pipeline integration (no rustiflow, uses pre-extracted CSV)
# ---------------------------------------------------------------------------

class TestTrainingPipelineIntegration:
    def test_pipeline_run_skip_extraction(self, tmp_path):
        """Full pipeline using a pre-labeled DataFrame (bypasses PCAP + ground-truth)."""
        from modular_inference.training.config import TrainingConfig
        from modular_inference.training.pipeline import TrainingPipeline
        from modular_inference.training.trainers import XGBoostTrainer
        from modular_inference.training.labelers import CSVLabeler
        from modular_inference.training.splitters import TimeSplitter
        from modular_inference.training.publishers import ArtifactPublisher

        # Write a synthetic labeled CSV large enough for a real split + train
        labeled_df = _make_flow_df(n=100, n_attack=40, seed=1)
        flow_csv = tmp_path / "flows_cic.csv"
        labeled_df.to_csv(flow_csv, index=False)

        # Ground truth CSV that will match some flows via timestamp window
        gt_csv = tmp_path / "gt.csv"
        gt_csv.write_text(
            "start_time,last_time,source_ip,destination_ip,source_port,destination_port,protocol\n"
        )  # empty → all benign; we already have labels in the CSV

        cfg = TrainingConfig(
            name="test",
            feature_set="cic",
            output_dir=str(tmp_path / "out"),
        )

        # Use a labeler that uses the pre-existing 'label' column by not overwriting it
        class _PreLabeledLabeler:
            def label(self, flows_df, ground_truth_csv):
                # flows already have a 'label' column — just return as-is
                return flows_df

        pipeline = TrainingPipeline(
            config=cfg,
            labeler=_PreLabeledLabeler(),
            splitter=TimeSplitter(test_ratio=0.2),
            trainer=XGBoostTrainer(n_estimators=5),
            publisher=ArtifactPublisher(),
        )

        # Patch extractor so it returns the pre-written CSV
        pipeline.extractor = MagicMock()
        pipeline.extractor.extract.return_value = str(flow_csv)

        manifest = pipeline.run(str(tmp_path / "dummy.pcap"), str(gt_csv))
        assert manifest["total_flows"] == 100
        assert "metrics" in manifest
        assert {"precision", "recall", "f1_score"} <= manifest["metrics"].keys()
        assert Path(manifest["artifacts"]["joblib_path"]).exists()
