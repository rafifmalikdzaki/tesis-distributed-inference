"""Human-readable per-prediction text logger.

Writes one line per classified flow with timestamp, label, confidence,
and 5-tuple. Designed for live inspection (``tail -f predictions.log``)
and quick spot-checks during a run — complement, not replacement for the
JSONL / SQLite loggers.

Line format::

    2026-05-26T08:00:56.769  label=1 conf=0.9999  flow=flow_0  10.0.0.10:42990 -> 192.168.1.7:1883 proto=6  lat=3.276ms
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional, TextIO

from modular_inference.core.interfaces import ResultLogger
from modular_inference.metrics.schema import BatchMetrics, ClassificationResult

logger = logging.getLogger(__name__)


class TextPredictionLogger(ResultLogger):
    """Append a human-friendly line per prediction."""

    def __init__(self, output_path: str):
        self.output_path = output_path
        self.file_handle: Optional[TextIO] = None
        self.prediction_count = 0

    def _ensure_open(self) -> None:
        if self.file_handle is None:
            try:
                # buffering=1 → line-buffered so `tail -f` reflects predictions live.
                self.file_handle = open(self.output_path, "a", buffering=1)
                logger.info(f"TextPredictionLogger opened {self.output_path}")
            except Exception as e:
                logger.error(f"Failed to open {self.output_path}: {e}")
                raise

    def log_prediction(self, result: ClassificationResult) -> None:
        self._ensure_open()
        meta = result.raw_features or {}
        sip = meta.get("src_ip", "-")
        dip = meta.get("dst_ip", "-")
        sp = meta.get("src_port", "-")
        dp = meta.get("dst_port", "-")
        pr = meta.get("proto", "-")
        ts = result.timestamp.isoformat(timespec="milliseconds")
        line = (
            f"{ts}  label={result.predicted_label} "
            f"conf={result.confidence:.4f}  "
            f"flow={result.flow_id}  "
            f"{sip}:{sp} -> {dip}:{dp} proto={pr}  "
            f"lat={result.metrics.total_latency_ms:.3f}ms\n"
        )
        try:
            self.file_handle.write(line)
            self.prediction_count += 1
        except Exception as e:
            logger.error(f"Failed to write prediction line: {e}")

    def log_batch_summary(self, metrics: BatchMetrics) -> None:
        # Batch summaries land in the SQLite logger; the text log is
        # per-flow only to keep the tail view useful.
        return

    def close(self) -> None:
        if self.file_handle:
            try:
                self.file_handle.close()
                logger.info(
                    f"TextPredictionLogger closed "
                    f"({self.prediction_count} lines)"
                )
            except Exception as e:
                logger.error(f"Error closing text log: {e}")
            finally:
                self.file_handle = None
