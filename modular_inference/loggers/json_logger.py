"""JSON stream logger for predictions."""

import json
import logging
from typing import TextIO, Optional
from datetime import datetime

from modular_inference.core.interfaces import ResultLogger
from modular_inference.metrics.schema import ClassificationResult, BatchMetrics

logger = logging.getLogger(__name__)


class JSONStreamLogger(ResultLogger):
    """Log predictions to JSONL file (one result per line)."""
    
    def __init__(self, output_path: str):
        """
        Initialize JSON logger.
        
        Args:
            output_path: Path to output JSONL file
        """
        self.output_path = output_path
        self.file_handle: Optional[TextIO] = None
        self.prediction_count = 0
    
    def _ensure_open(self) -> None:
        """Open file if not already open."""
        if self.file_handle is None:
            try:
                self.file_handle = open(self.output_path, 'a')
                logger.info(f"JSONStreamLogger opened {self.output_path}")
            except Exception as e:
                logger.error(f"Failed to open {self.output_path}: {e}")
                raise
    
    def log_prediction(self, result: ClassificationResult) -> None:
        """Log single prediction as JSON line."""
        self._ensure_open()
        
        try:
            # Serialize result to JSON
            record = {
                "timestamp": result.timestamp.isoformat(),
                "run_id": result.run_id,
                "flow_id": result.flow_id,
                "predicted_label": result.predicted_label,
                "confidence": result.confidence,
                "model_used": result.model_used,
                "latency_ms": result.metrics.total_latency_ms,
                "inference_ms": result.metrics.inference_ms,
            }
            
            json_line = json.dumps(record)
            self.file_handle.write(json_line + '\n')
            self.prediction_count += 1
        except Exception as e:
            logger.error(f"Failed to log prediction: {e}")
    
    def log_batch_summary(self, metrics: BatchMetrics) -> None:
        """Log batch summary metrics."""
        self._ensure_open()
        
        try:
            record = {
                "timestamp": metrics.timestamp.isoformat(),
                "type": "batch_summary",
                "batch_size": metrics.batch_size,
                "avg_latency_ms": metrics.avg_latency_ms,
                "min_latency_ms": metrics.min_latency_ms,
                "max_latency_ms": metrics.max_latency_ms,
                "successful": metrics.successful_predictions,
                "failed": metrics.failed_predictions,
                "avg_confidence": metrics.avg_confidence,
                "throughput_pps": metrics.throughput_pps,
            }
            
            json_line = json.dumps(record)
            self.file_handle.write(json_line + '\n')
        except Exception as e:
            logger.error(f"Failed to log batch summary: {e}")
    
    def close(self) -> None:
        """Close file and flush."""
        if self.file_handle:
            try:
                self.file_handle.flush()
                self.file_handle.close()
                logger.info(f"JSONStreamLogger closed ({self.prediction_count} predictions logged)")
            except Exception as e:
                logger.error(f"Error closing logger: {e}")
            finally:
                self.file_handle = None
