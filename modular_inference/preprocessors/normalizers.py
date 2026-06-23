"""Feature normalization for preprocessing."""

import logging
import numpy as np
from typing import Dict, List, Any
from modular_inference.core.interfaces import Preprocessor
from modular_inference.metrics.schema import FeatureSchema

logger = logging.getLogger(__name__)


class ZScoreNormalizer(Preprocessor):
    """Normalize features using Z-score (standardization)."""
    
    def __init__(self, feature_schema: FeatureSchema):
        """
        Initialize normalizer.
        
        Args:
            feature_schema: Features to normalize
        """
        self.feature_schema = feature_schema
        self.means = {}
        self.stds = {}
        self.fitted = False
    
    def fit(self, flows: List[Dict[str, Any]]) -> None:
        """Fit normalizer on training data."""
        feature_names = self.feature_schema.feature_names
        
        # Collect all values for each feature
        values_per_feature = {name: [] for name in feature_names}
        
        for flow in flows:
            for name in feature_names:
                if name in flow:
                    try:
                        values_per_feature[name].append(float(flow[name]))
                    except (ValueError, TypeError):
                        pass
        
        # Calculate means and stds
        for name in feature_names:
            if values_per_feature[name]:
                arr = np.array(values_per_feature[name])
                self.means[name] = float(np.mean(arr))
                self.stds[name] = float(np.std(arr))
                if self.stds[name] == 0:
                    self.stds[name] = 1.0  # Avoid division by zero
        
        self.fitted = True
        logger.info(f"ZScoreNormalizer fitted on {len(flows)} flows")
    
    def transform(self, flows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Normalize flows."""
        if not self.fitted:
            logger.warning("ZScoreNormalizer not fitted - returning unchanged flows")
            return flows
        
        normalized = []
        for flow in flows:
            norm_flow = flow.copy()
            for feature_name in self.feature_schema.feature_names:
                if feature_name in norm_flow and feature_name in self.means:
                    try:
                        value = float(norm_flow[feature_name])
                        normalized_value = (value - self.means[feature_name]) / self.stds[feature_name]
                        norm_flow[feature_name] = normalized_value
                    except (ValueError, TypeError, KeyError):
                        pass
            normalized.append(norm_flow)
        
        return normalized
    
    def validate(self, flow: Dict[str, Any]) -> bool:
        """All flows valid for normalization."""
        return True
    
    def get_feature_schema(self) -> FeatureSchema:
        """Return feature schema."""
        return self.feature_schema


class MinMaxNormalizer(Preprocessor):
    """Normalize features to [0, 1] range."""
    
    def __init__(self, feature_schema: FeatureSchema):
        """
        Initialize normalizer.
        
        Args:
            feature_schema: Features to normalize
        """
        self.feature_schema = feature_schema
        self.mins = {}
        self.maxs = {}
        self.fitted = False
    
    def fit(self, flows: List[Dict[str, Any]]) -> None:
        """Fit normalizer on training data."""
        feature_names = self.feature_schema.feature_names
        
        values_per_feature = {name: [] for name in feature_names}
        
        for flow in flows:
            for name in feature_names:
                if name in flow:
                    try:
                        values_per_feature[name].append(float(flow[name]))
                    except (ValueError, TypeError):
                        pass
        
        for name in feature_names:
            if values_per_feature[name]:
                arr = np.array(values_per_feature[name])
                self.mins[name] = float(np.min(arr))
                self.maxs[name] = float(np.max(arr))
                if self.maxs[name] == self.mins[name]:
                    self.maxs[name] = self.mins[name] + 1.0
        
        self.fitted = True
        logger.info(f"MinMaxNormalizer fitted on {len(flows)} flows")
    
    def transform(self, flows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Normalize flows to [0, 1]."""
        if not self.fitted:
            logger.warning("MinMaxNormalizer not fitted - returning unchanged flows")
            return flows
        
        normalized = []
        for flow in flows:
            norm_flow = flow.copy()
            for feature_name in self.feature_schema.feature_names:
                if feature_name in norm_flow and feature_name in self.mins:
                    try:
                        value = float(norm_flow[feature_name])
                        min_val = self.mins[feature_name]
                        max_val = self.maxs[feature_name]
                        normalized_value = (value - min_val) / (max_val - min_val)
                        norm_flow[feature_name] = max(0.0, min(1.0, normalized_value))
                    except (ValueError, TypeError, KeyError):
                        pass
            normalized.append(norm_flow)
        
        return normalized
    
    def validate(self, flow: Dict[str, Any]) -> bool:
        """All flows valid for normalization."""
        return True
    
    def get_feature_schema(self) -> FeatureSchema:
        """Return feature schema."""
        return self.feature_schema
