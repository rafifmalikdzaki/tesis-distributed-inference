"""Abstract base classes for pipeline components."""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from modular_inference.metrics.schema import (
    ExecutionMetrics, ReasoningOutput, PredictionBatch, ClassificationResult, FeatureSchema, BatchMetrics
)


class Ingester(ABC):
    """Abstract base class for data ingestion."""
    
    @abstractmethod
    def connect(self) -> None:
        """Establish connection to data source."""
        pass
    
    @abstractmethod
    def get_batch(self, timeout_seconds: float = 1.0) -> List[Dict[str, Any]]:
        """
        Retrieve a batch of flows.
        
        Returns:
            List of flow records as dicts. Empty list if timeout without data.
        """
        pass
    
    @abstractmethod
    def close(self) -> None:
        """Close connection to data source."""
        pass
    
    @abstractmethod
    def get_metadata(self) -> Dict[str, Any]:
        """Return metadata about the source (e.g., packet count, source type)."""
        pass


class Preprocessor(ABC):
    """Abstract base class for feature preprocessing."""
    
    @abstractmethod
    def fit(self, flows: List[Dict[str, Any]]) -> None:
        """Fit preprocessor on training data."""
        pass
    
    @abstractmethod
    def transform(self, flows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Transform flows (validate, normalize)."""
        pass
    
    @abstractmethod
    def validate(self, flow: Dict[str, Any]) -> bool:
        """Check if flow has all required features."""
        pass
    
    @abstractmethod
    def get_feature_schema(self) -> FeatureSchema:
        """Return schema of features this preprocessor expects/produces."""
        pass


class ReasoningModule(ABC):
    """Abstract base class for reasoning (pre-inference)."""
    
    @abstractmethod
    def reason(self, flow: Dict[str, Any]) -> ReasoningOutput:
        """
        Apply reasoning logic to flow.
        
        Returns:
            ReasoningOutput with action (PASS_TO_INFERENCE, BLOCK, ALLOW)
        """
        pass


class InferenceModel(ABC):
    """Abstract base class for ML inference models."""
    
    @abstractmethod
    def load_model(self, model_path: str) -> None:
        """Load model from disk."""
        pass
    
    @abstractmethod
    def predict(self, flows: List[Dict[str, Any]]) -> PredictionBatch:
        """
        Run inference on batch of flows.
        
        Returns:
            PredictionBatch with predictions and timing
        """
        pass
    
    @abstractmethod
    def get_feature_requirements(self) -> FeatureSchema:
        """Return schema of features model expects."""
        pass
    
    @abstractmethod
    def get_metadata(self) -> Dict[str, Any]:
        """Return model metadata (version, feature count, etc)."""
        pass


class Postprocessor(ABC):
    """Abstract base class for post-inference processing."""
    
    @abstractmethod
    def process(self, batch: PredictionBatch) -> List[ClassificationResult]:
        """
        Post-process predictions (e.g., apply threshold, ensemble).
        
        Returns:
            List of ClassificationResult
        """
        pass


class ResultLogger(ABC):
    """Abstract base class for result logging."""
    
    @abstractmethod
    def log_prediction(self, result: ClassificationResult) -> None:
        """Log a single prediction result."""
        pass
    
    @abstractmethod
    def log_batch_summary(self, metrics: BatchMetrics) -> None:
        """Log summary metrics for a batch."""
        pass
    
    @abstractmethod
    def close(self) -> None:
        """Close logger and flush any buffered data."""
        pass
