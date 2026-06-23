"""Base logger implementations."""

import logging
from modular_inference.core.interfaces import ResultLogger
from modular_inference.metrics.schema import ClassificationResult, BatchMetrics

logger = logging.getLogger(__name__)


class PrintLogger(ResultLogger):
    """Logger that prints results to console."""

    def log_prediction(self, result: ClassificationResult) -> None:
        """Print prediction result."""
        print(f"[PREDICTION] {result.flow_id} -> {result.predicted_label} (confidence={result.confidence:.2f})")

    def log_batch_summary(self, metrics: BatchMetrics) -> None:
        """Print batch summary."""
        print(f"[BATCH] size={metrics.batch_size}, avg_latency={metrics.avg_latency_ms:.2f}ms, throughput={metrics.throughput_pps:.2f}pps")

    def close(self) -> None:
        """Close (no-op)."""
        pass
