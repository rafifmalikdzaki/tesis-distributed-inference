"""XGBoost model wrapper."""

import hashlib
import logging
import os
import pickle
import time
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import xgboost as xgb

from modular_inference.core.interfaces import InferenceModel
from modular_inference.metrics.schema import FeatureSchema, PredictionBatch
from modular_inference.utils.errors import ComponentLoadError

logger = logging.getLogger(__name__)


# IP-protocol numbers — keep aligned with training-pipeline encoding.
_PROTO_NAME_TO_NUM = {
    "ICMP": 1, "IGMP": 2, "TCP": 6, "UDP": 17,
    "GRE": 47, "ESP": 50, "AH": 51, "ICMPV6": 58,
}


def _canonical_flow_id(flow: Dict[str, Any], index: int) -> str:
    """Stable per-flow ID — RustiFlow's flow_id preferred, else 5-tuple blake2b hash."""
    fid = flow.get("flow_id") or flow.get("flow_key")
    if fid:
        return str(fid)
    tup = (
        flow.get("src_ip", ""),
        flow.get("src_port", ""),
        flow.get("dst_ip", ""),
        flow.get("dst_port", ""),
        flow.get("proto", ""),
    )
    digest = hashlib.blake2b("|".join(str(x) for x in tup).encode(), digest_size=8).hexdigest()
    return digest or f"flow_{index}"


def _coerce_numeric(val: Any) -> float:
    """Coerce arbitrary value to float; map protocol names to IP-proto numbers; unknown strings → 0.0."""
    if isinstance(val, bool):
        return float(int(val))
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val)
        except ValueError:
            pass
        proto = _PROTO_NAME_TO_NUM.get(val.upper())
        if proto is not None:
            return float(proto)
        return 0.0
    return 0.0


class XGBoostModel(InferenceModel):
    """Wrapper for XGBoost classification models."""

    def __init__(self, feature_schema: FeatureSchema, allow_dummy_fallback: bool = False):
        self.feature_schema = feature_schema
        self.model = None
        self.model_path: Optional[str] = None
        # Tests can opt in without changing call sites by setting the env var.
        env_opt_in = os.environ.get("MODULAR_INFERENCE_ALLOW_DUMMY") == "1"
        self.allow_dummy_fallback = allow_dummy_fallback or env_opt_in

    def load_model(self, model_path: str) -> None:
        """
        Load XGBoost model from disk.

        Raises:
            ComponentLoadError: if file is missing (production) or fails to parse.
        """
        self.model_path = model_path
        try:
            if model_path.endswith(".json"):
                self.model = xgb.XGBClassifier()
                self.model.load_model(model_path)
                logger.info(f"Loaded native XGBoost model from {model_path}")
            elif model_path.endswith(".joblib"):
                self.model = joblib.load(model_path)
                logger.info(f"Loaded XGBoost model via joblib from {model_path}")
            else:
                with open(model_path, "rb") as f:
                    self.model = pickle.load(f)
                logger.info(f"Loaded XGBoost model via pickle from {model_path}")
        except FileNotFoundError as e:
            if self.allow_dummy_fallback:
                logger.warning(f"Model file not found: {model_path} — using dummy model (allowed)")
                self.model = None
            else:
                raise ComponentLoadError(
                    f"XGBoost model file not found: {model_path}. "
                    "Set allow_dummy_fallback=True (or env MODULAR_INFERENCE_ALLOW_DUMMY=1) "
                    "to allow a dummy fallback for tests."
                ) from e
        except Exception as e:
            raise ComponentLoadError(f"Failed to load XGBoost model: {e}") from e

    def predict(self, flows: List[Dict[str, Any]]) -> PredictionBatch:
        batch_size = len(flows)
        if batch_size == 0:
            return PredictionBatch(
                flow_ids=[], raw_scores={}, predicted_labels=[],
                confidence_scores=[], inference_times_ms=[],
                model_used="xgboost", flow_metadata=[],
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
        # Distribute total batch latency across flows (single forward pass).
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
            "xgboost_predictions": predicted_labels,
            "xgboost_confidence": confidence_scores,
        }

        return PredictionBatch(
            flow_ids=flow_ids,
            raw_scores=raw_scores,
            predicted_labels=predicted_labels,
            confidence_scores=confidence_scores,
            inference_times_ms=inference_times,
            model_used="xgboost",
            flow_metadata=flow_metadata,
        )

    def _extract_features(self, flow: Dict[str, Any]) -> List[float]:
        return [_coerce_numeric(flow.get(name, 0.0)) for name in self.feature_schema.feature_names]

    def get_feature_requirements(self) -> FeatureSchema:
        return self.feature_schema

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "model_type": "xgboost",
            "model_path": self.model_path,
            "feature_count": len(self.feature_schema.feature_names),
            "version": "1.0",
        }
