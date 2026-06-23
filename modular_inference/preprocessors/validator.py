"""Feature validation for preprocessing."""

import logging
from typing import Dict, List, Any
from modular_inference.core.interfaces import Preprocessor
from modular_inference.metrics.schema import FeatureSchema
from modular_inference.utils.column_normalizer import normalize_keys, resolve_column

logger = logging.getLogger(__name__)


class FeatureValidator(Preprocessor):
    """Validates and normalizes flow dicts against a feature schema.

    On transform():
      1. ALL keys are resolved to canonical snake_case via the shared alias table
         ("Src IP"→"src_ip", "Protocol"→"proto", "srcip"→"src_ip", etc.)
      2. Flows missing any required feature are dropped and counted as errors.
      3. Original dicts are never mutated; new dicts are returned.
    """

    def __init__(self, feature_schema: FeatureSchema):
        self.feature_schema = feature_schema
        self.validation_errors = 0
        self.flows_validated = 0

    def fit(self, flows: List[Dict[str, Any]]) -> None:
        """Fit validator (no-op for basic validator)."""
        logger.info(f"Validator fitted on {len(flows)} flows")

    def transform(self, flows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Validate flows and return new dicts with canonical key names."""
        valid_flows = []
        for flow in flows:
            normalized = self._normalize(flow)
            if normalized is not None:
                valid_flows.append(normalized)
            else:
                self.validation_errors += 1
        self.flows_validated += len(flows)
        return valid_flows

    def validate(self, flow: Dict[str, Any]) -> bool:
        """Check required features are present and values match their declared types."""
        canonical = {resolve_column(k): v for k, v in flow.items()}
        for required in self.feature_schema.required_features:
            if required not in canonical:
                logger.debug(f"Missing required feature: {required}")
                return False
        for field, type_str in self.feature_schema.feature_types.items():
            if field not in canonical or type_str not in ("float", "int"):
                continue
            value = canonical[field]
            # bool is a subclass of int in Python — always reject it
            if isinstance(value, bool):
                logger.debug(f"Type mismatch for {field}: bool not accepted for {type_str}")
                return False
            # Numeric strings (e.g. from CSV) are coerced before type-checking
            if isinstance(value, str):
                try:
                    value = int(value) if "." not in value else float(value)
                except ValueError:
                    logger.debug(f"Type mismatch for {field}: non-numeric string for {type_str}")
                    return False
            # int is accepted for float; float is NOT accepted for int
            if type_str == "float" and not isinstance(value, (float, int)):
                logger.debug(f"Type mismatch for {field}: expected float-compatible, got {type(value).__name__}")
                return False
            if type_str == "int" and not isinstance(value, int):
                logger.debug(f"Type mismatch for {field}: expected int, got {type(value).__name__}")
                return False
        return True

    def _normalize(self, flow: Dict[str, Any]) -> Dict[str, Any]:
        """Return a new dict with all keys resolved to canonical names, or None if invalid."""
        # Normalize every key in the flow using the shared alias table
        normalized = normalize_keys(flow)
        # Then verify required features are present
        for required in self.feature_schema.required_features:
            if required not in normalized:
                logger.debug(f"Missing required feature after normalization: {required}")
                return None
        return normalized

    def get_feature_schema(self) -> FeatureSchema:
        return self.feature_schema
