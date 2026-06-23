"""Base preprocessor implementations."""

from typing import Dict, List, Any
from modular_inference.core.interfaces import Preprocessor
from modular_inference.metrics.schema import FeatureSchema


class NoOpPreprocessor(Preprocessor):
    """No-operation preprocessor that passes data through."""

    def fit(self, flows: List[Dict[str, Any]]) -> None:
        """Fit (no-op)."""
        pass

    def transform(self, flows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Pass through unchanged."""
        return flows

    def validate(self, flow: Dict[str, Any]) -> bool:
        """All flows valid in no-op mode."""
        return True

    def get_feature_schema(self) -> FeatureSchema:
        """Return empty schema."""
        return FeatureSchema(
            feature_names=[],
            feature_types={},
            required_features=[],
            feature_set_name="noop"
        )
