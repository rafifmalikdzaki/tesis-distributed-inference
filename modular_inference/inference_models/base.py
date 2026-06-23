"""Base inference model implementations."""

from typing import Dict, List, Any
import logging
from modular_inference.core.interfaces import InferenceModel
from modular_inference.metrics.schema import PredictionBatch, FeatureSchema

logger = logging.getLogger(__name__)


class DummyInferenceModel(InferenceModel):
    """Dummy model that returns random predictions."""

    def load_model(self, model_path: str) -> None:
        """Load model (no-op)."""
        logger.warning(f"DummyInferenceModel: ignoring model_path={model_path}")

    def predict(self, flows: List[Dict[str, Any]]) -> PredictionBatch:
        """Return dummy predictions."""
        batch_size = len(flows)
        return PredictionBatch(
            flow_ids=[str(i) for i in range(batch_size)],
            raw_scores={"dummy": [0.5] * batch_size},
            predicted_labels=["benign"] * batch_size,
            confidence_scores=[0.5] * batch_size,
            inference_times_ms=[1.0] * batch_size,
            model_used="dummy"
        )

    def get_feature_requirements(self) -> FeatureSchema:
        """Return empty requirements."""
        return FeatureSchema(
            feature_names=[],
            feature_types={},
            required_features=[],
            feature_set_name="dummy"
        )

    def get_metadata(self) -> Dict[str, Any]:
        """Return dummy metadata."""
        return {
            "model_type": "dummy",
            "version": "0.0.1"
        }
