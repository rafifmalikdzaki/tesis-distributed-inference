"""Random Forest model wrapper."""

import logging
import os
import time
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier

from modular_inference.core.interfaces import InferenceModel
from modular_inference.inference_models.xgboost_model import (
    _canonical_flow_id,
    _coerce_numeric,
)
from modular_inference.metrics.schema import FeatureSchema, PredictionBatch
from modular_inference.utils.errors import ComponentLoadError

logger = logging.getLogger(__name__)


class RandomForestModel(InferenceModel):
    """Wrapper for scikit-learn RandomForest models."""

    def __init__(self, feature_schema: FeatureSchema, allow_dummy_fallback: bool = False):
        self.feature_schema = feature_schema
        self.model = None
        self.model_path: Optional[str] = None
        env_opt_in = os.environ.get("MODULAR_INFERENCE_ALLOW_DUMMY") == "1"
        self.allow_dummy_fallback = allow_dummy_fallback or env_opt_in

    def load_model(self, model_path: str) -> None:
        self.model_path = model_path
        try:
            self.model = joblib.load(model_path)
            logger.info(f"Loaded RandomForest model from {model_path}")
        except FileNotFoundError as e:
            if self.allow_dummy_fallback:
                logger.warning(f"Model file not found: {model_path} — using dummy model (allowed)")
                self._create_dummy_model()
            else:
                raise ComponentLoadError(
                    f"RandomForest model file not found: {model_path}. "
                    "Set allow_dummy_fallback=True (or env MODULAR_INFERENCE_ALLOW_DUMMY=1) "
                    "to allow a dummy fallback for tests."
                ) from e
        except Exception as e:
            raise ComponentLoadError(f"Failed to load RandomForest model: {e}") from e

    def _create_dummy_model(self) -> None:
        n_features = max(1, len(self.feature_schema.feature_names))
        self.model = RandomForestClassifier(n_estimators=1, max_depth=2, random_state=42)
        rng = np.random.default_rng(42)
        X_dummy = rng.standard_normal((10, n_features))
        y_dummy = rng.integers(0, 2, 10)
        self.model.fit(X_dummy, y_dummy)

    def predict(self, flows: List[Dict[str, Any]]) -> PredictionBatch:
        batch_size = len(flows)
        if batch_size == 0:
            return PredictionBatch(
                flow_ids=[], raw_scores={}, predicted_labels=[],
                confidence_scores=[], inference_times_ms=[],
                model_used="random_forest", flow_metadata=[],
            )

        X = np.array([self._extract_features(f) for f in flows], dtype=np.float64)

        start = time.perf_counter()
        if self.model is not None:
            try:
                proba = self.model.predict_proba(X)
                preds = np.argmax(proba, axis=1)
                classes = getattr(self.model, "classes_", None)
                if classes is not None:
                    predicted_labels = [str(classes[i]) for i in preds]
                else:
                    predicted_labels = [str(i) for i in preds]
                confidence_scores = proba.max(axis=1).tolist()
            except Exception as e:
                logger.error(f"Prediction error: {e}")
                predicted_labels = ["unknown"] * batch_size
                confidence_scores = [0.5] * batch_size
        else:
            predicted_labels = ["benign"] * batch_size
            confidence_scores = [0.5] * batch_size
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        per_flow_ms = elapsed_ms / batch_size if batch_size else 0.0
        inference_times = [per_flow_ms] * batch_size

        flow_ids = [_canonical_flow_id(f, i) for i, f in enumerate(flows)]
        flow_metadata = [
            {
                "src_ip": f.get("src_ip"),
                "dst_ip": f.get("dst_ip"),
                "src_port": f.get("src_port"),
                "dst_port": f.get("dst_port"),
                "proto": f.get("proto"),
            }
            for f in flows
        ]
        raw_scores = {
            "rf_predictions": predicted_labels,
            "rf_confidence": confidence_scores,
        }

        return PredictionBatch(
            flow_ids=flow_ids,
            raw_scores=raw_scores,
            predicted_labels=predicted_labels,
            confidence_scores=confidence_scores,
            inference_times_ms=inference_times,
            model_used="random_forest",
            flow_metadata=flow_metadata,
        )

    def _extract_features(self, flow: Dict[str, Any]) -> List[float]:
        return [_coerce_numeric(flow.get(name, 0.0)) for name in self.feature_schema.feature_names]

    def get_feature_requirements(self) -> FeatureSchema:
        return self.feature_schema

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "model_type": "random_forest",
            "model_path": self.model_path,
            "feature_count": len(self.feature_schema.feature_names),
            "n_estimators": getattr(self.model, "n_estimators", "unknown"),
            "version": "1.0",
        }
