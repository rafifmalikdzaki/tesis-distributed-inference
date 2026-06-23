"""Base postprocessor implementations."""

from typing import List
from modular_inference.core.interfaces import Postprocessor
from modular_inference.metrics.schema import PredictionBatch, ClassificationResult, ExecutionMetrics
from datetime import datetime


class PassThruPostprocessor(Postprocessor):
    """Pass-through postprocessor that converts predictions to results."""

    def process(self, batch: PredictionBatch) -> List[ClassificationResult]:
        """Convert batch to individual results."""
        results = []
        for i, flow_id in enumerate(batch.flow_ids):
            metadata = batch.flow_metadata[i] if i < len(batch.flow_metadata) else {}
            result = ClassificationResult(
                flow_id=flow_id,
                predicted_label=batch.predicted_labels[i],
                confidence=batch.confidence_scores[i],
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
