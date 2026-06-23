"""Metric and data schemas for inference pipeline."""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from datetime import datetime
from enum import Enum


class ReasoningAction(str, Enum):
    """Actions reasoning module can take."""
    PASS_TO_INFERENCE = "pass_to_inference"
    BLOCK = "block"
    ALLOW = "allow"


@dataclass
class ExecutionMetrics:
    """Per-flow execution timing metrics."""
    ingestion_ms: float
    preprocessing_ms: float
    reasoning_ms: float
    inference_ms: float
    postprocessing_ms: float
    total_latency_ms: float
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    @property
    def total_computed(self) -> float:
        """Verify total matches sum of components."""
        return (self.ingestion_ms + self.preprocessing_ms + self.reasoning_ms +
                self.inference_ms + self.postprocessing_ms)


@dataclass
class ReasoningOutput:
    """Output from reasoning module."""
    action: ReasoningAction
    confidence: float  # 0.0-1.0
    reasoning_trace: Optional[str] = None
    blocked_reason: Optional[str] = None


@dataclass
class FeatureSchema:
    """Schema for feature set."""
    feature_names: List[str]
    feature_types: Dict[str, str]  # name -> 'float', 'int', 'categorical'
    required_features: List[str]
    feature_set_name: str  # 'cic', 'basic', 'rustiflow', etc.


@dataclass
class PredictionBatch:
    """Batch of predictions from inference model."""
    flow_ids: List[str]
    raw_scores: Dict[str, Any]  # model-specific scores
    predicted_labels: List[str]  # predicted class for each flow
    confidence_scores: List[float]  # confidence for each prediction
    inference_times_ms: List[float]  # per-flow timing
    model_used: str
    # 5-tuple per row (parallel to flow_ids). Carried through so the
    # postprocessor can persist src_ip/dst_ip/ports/proto into the SQLite
    # predictions table, which the biflow ground-truth labeler joins on.
    flow_metadata: List[Dict[str, Any]] = field(default_factory=list)
    batch_size: int = field(init=False)

    def __post_init__(self):
        self.batch_size = len(self.flow_ids)


@dataclass
class ClassificationResult:
    """Final result for a single flow after all processing."""
    flow_id: str
    predicted_label: str
    confidence: float
    model_used: str
    reasoning_output: Optional[ReasoningOutput]
    metrics: ExecutionMetrics
    raw_features: Dict[str, Any]
    timestamp: datetime = field(default_factory=datetime.utcnow)
    run_id: Optional[str] = None  # For thesis analysis grouping


@dataclass
class BatchMetrics:
    """Summary metrics for a batch of predictions."""
    batch_size: int
    timestamp: datetime
    avg_latency_ms: float
    min_latency_ms: float
    max_latency_ms: float
    successful_predictions: int
    failed_predictions: int
    avg_confidence: float
    throughput_pps: float  # packets per second
