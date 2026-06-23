"""Generic model artifact publisher.

Writes the trained model alongside its feature list, metrics, and a manifest
to a directory.  Compatible with the modular_inference inference pipeline —
place the artifacts in modular_inference/models/ and the pipeline auto-loads them.

Output files for a model named "xgboost_cic":
    xgboost_cic.joblib          sklearn-compatible model (joblib)
    xgboost_cic.json            XGBoost booster JSON (XGBoost only, skipped for RF)
    xgboost_cic.features.json   {"feature_set": ..., "feature_columns": [...]}
    xgboost_cic.metrics.json    {"feature_set": ..., "metrics": {...}}
    xgboost_cic.manifest.json   paths + split_meta
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib

from modular_inference.training.interfaces import ModelPublisher


class ArtifactPublisher(ModelPublisher):
    """Write model artifacts to disk and optionally copy to extra destinations."""

    def __init__(
        self,
        destinations: Optional[List[str]] = None,
        publish_mode: str = "copy",
    ) -> None:
        self.destinations = destinations or []
        self.publish_mode = publish_mode  # "copy" | "symlink"

    def publish(
        self,
        model: Any,
        metrics: Dict[str, Any],
        feature_columns: List[str],
        output_dir: str,
        model_name: str,
        split_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        joblib_path  = out / f"{model_name}.joblib"
        features_path = out / f"{model_name}.features.json"
        metrics_path  = out / f"{model_name}.metrics.json"
        manifest_path = out / f"{model_name}.manifest.json"

        # Infer feature_set from model_name (e.g. "xgboost_cic" → "cic")
        parts = model_name.rsplit("_", 1)
        feature_set = parts[-1] if len(parts) > 1 else model_name

        joblib.dump(model, joblib_path)

        artifact_paths: Dict[str, str] = {
            "joblib_path":   str(joblib_path),
            "features_path": str(features_path),
            "metrics_path":  str(metrics_path),
            "manifest_path": str(manifest_path),
        }

        # XGBoost-specific: also save native JSON booster
        if hasattr(model, "get_booster"):
            json_path = out / f"{model_name}.json"
            model.get_booster().save_model(str(json_path))
            artifact_paths["json_path"] = str(json_path)

        features_path.write_text(
            json.dumps({"feature_set": feature_set, "feature_columns": feature_columns}, indent=2),
            encoding="utf-8",
        )
        metrics_path.write_text(
            json.dumps({"feature_set": feature_set, "metrics": metrics}, indent=2),
            encoding="utf-8",
        )
        manifest_payload = {
            "model_name": model_name,
            "feature_set": feature_set,
            "split_meta": split_meta or {},
            **{k: v for k, v in artifact_paths.items()},
        }
        manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")

        if self.destinations:
            self._copy_to_destinations(artifact_paths)

        return artifact_paths

    def _copy_to_destinations(self, artifact_paths: Dict[str, str]) -> None:
        files = [Path(p) for p in artifact_paths.values() if Path(p).exists()]
        for dest in self.destinations:
            dst_dir = Path(dest)
            dst_dir.mkdir(parents=True, exist_ok=True)
            for src in files:
                dst = dst_dir / src.name
                if self.publish_mode == "symlink":
                    if dst.exists() or dst.is_symlink():
                        dst.unlink()
                    dst.symlink_to(src.resolve())
                else:
                    shutil.copy2(src, dst)
