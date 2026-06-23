"""Threshold-based postprocessor."""

import logging
from typing import List
from datetime import datetime

from modular_inference.core.interfaces import Postprocessor
from modular_inference.metrics.schema import (
    PredictionBatch, ClassificationResult, ExecutionMetrics
)

logger = logging.getLogger(__name__)


class ThresholdPostprocessor(Postprocessor):
    """Apply confidence threshold to predictions."""
    
    def __init__(self, threshold: float = 0.5):
        """
        Initialize postprocessor.
        
        Args:
            threshold: Minimum confidence to accept prediction (0.0-1.0)
        
        Raises:
            ValueError: If threshold is not between 0.0 and 1.0
        """
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("Threshold must be between 0.0 and 1.0")
        self.threshold = threshold
        self.accepted_count = 0
        self.rejected_count = 0
    
    def process(self, batch: PredictionBatch) -> List[ClassificationResult]:
        """
        Apply threshold filtering to predictions.
        
        Args:
            batch: PredictionBatch from inference model
        
        Returns:
            List of ClassificationResult for predictions (accepted with predicted_label,
            rejected with predicted_label='uncertain')
        """
        results = []

        for i, flow_id in enumerate(batch.flow_ids):
            confidence = batch.confidence_scores[i]
            metadata = batch.flow_metadata[i] if i < len(batch.flow_metadata) else {}

            if confidence >= self.threshold:
                self.accepted_count += 1
                label = batch.predicted_labels[i]
            else:
                self.rejected_count += 1
                # Low confidence - mark as uncertain
                label = "uncertain"

            result = ClassificationResult(
                flow_id=flow_id,
                predicted_label=label,
                confidence=confidence,
                model_used=batch.model_used,
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=0.0,
                    preprocessing_ms=0.0,
                    reasoning_ms=0.0,
                    inference_ms=batch.inference_times_ms[i],
                    postprocessing_ms=0.0,
                    total_latency_ms=batch.inference_times_ms[i],
                    timestamp=datetime.utcnow()
                ),
                raw_features=metadata,
                timestamp=datetime.utcnow()
            )
            results.append(result)

        return results
    
    def get_metadata(self) -> dict:
        """Return postprocessor metadata."""
        return {
            "type": "threshold",
            "threshold": self.threshold,
            "accepted_count": self.accepted_count,
            "rejected_count": self.rejected_count,
        }
