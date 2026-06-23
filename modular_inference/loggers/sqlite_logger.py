"""SQLite logger for queryable prediction storage."""

import sqlite3
import logging
from typing import Optional
from datetime import datetime

from modular_inference.core.interfaces import ResultLogger
from modular_inference.metrics.schema import ClassificationResult, BatchMetrics

logger = logging.getLogger(__name__)


class SQLiteResultLogger(ResultLogger):
    """Log predictions to SQLite database."""
    
    def __init__(self, db_path: str):
        """
        Initialize SQLite logger.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.conn: Optional[sqlite3.Connection] = None
        self._create_schema()
        self.prediction_count = 0
        self.failed_inserts = 0
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get or create database connection."""
        if self.conn is None:
            try:
                self.conn = sqlite3.connect(self.db_path)
                self.conn.row_factory = sqlite3.Row
                # Optimize database performance
                self.conn.execute("PRAGMA journal_mode=WAL")
                self.conn.execute("PRAGMA synchronous=NORMAL")
                logger.info(f"SQLiteResultLogger connected to {self.db_path} (WAL enabled)")
            except Exception as e:
                logger.error(f"Failed to connect to database: {e}")
                raise
        return self.conn
    
    def _create_schema(self) -> None:
        """Create database tables if they don't exist."""
        conn = self._get_connection()
        cursor = conn.cursor()

        # World-writable so host-side tooling (make metrics,
        # label_predictions) can update the file even when the inference
        # container runs as root and the host user does not.
        try:
            import os as _os
            _os.chmod(self.db_path, 0o666)
        except OSError:
            pass

        try:
            # Create predictions table — full thesis schema with 5-tuple, all
            # phase latencies, and a ground-truth slot for the biflow join.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS predictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    run_id TEXT,
                    flow_id TEXT NOT NULL,
                    predicted_label TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    confidence_score REAL,
                    true_label TEXT,
                    src_ip TEXT,
                    dst_ip TEXT,
                    src_port INTEGER,
                    dst_port INTEGER,
                    proto TEXT,
                    model_used TEXT NOT NULL,
                    ingestion_ms REAL,
                    preprocessing_ms REAL,
                    reasoning_ms REAL,
                    inference_ms REAL,
                    postprocessing_ms REAL,
                    total_latency_ms REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Idempotent migration: bring older DBs (which only had the 8-col
            # schema) up to the full schema. Pre-existing rows keep NULLs for
            # the new columns — they cannot be retroactively labeled because
            # the 5-tuple was never persisted.
            for col, typ in (
                ("confidence_score", "REAL"),
                ("true_label", "TEXT"),
                ("src_ip", "TEXT"),
                ("dst_ip", "TEXT"),
                ("src_port", "INTEGER"),
                ("dst_port", "INTEGER"),
                ("proto", "TEXT"),
                ("ingestion_ms", "REAL"),
                ("preprocessing_ms", "REAL"),
                ("reasoning_ms", "REAL"),
                ("postprocessing_ms", "REAL"),
            ):
                try:
                    cursor.execute(f"ALTER TABLE predictions ADD COLUMN {col} {typ}")
                except sqlite3.OperationalError:
                    pass  # column already exists

            # Create indexes for common queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predictions_run_id
                ON predictions(run_id)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predictions_model
                ON predictions(model_used)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predictions_label
                ON predictions(predicted_label)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predictions_5tuple
                ON predictions(src_ip, dst_ip, src_port, dst_port, proto)
            """)
            
            # Create batch_metrics table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS batch_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    batch_size INTEGER,
                    avg_latency_ms REAL,
                    min_latency_ms REAL,
                    max_latency_ms REAL,
                    successful_predictions INTEGER,
                    failed_predictions INTEGER,
                    avg_confidence REAL,
                    throughput_pps REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            conn.commit()
        except Exception as e:
            logger.error(f"Failed to create schema: {e}")
            raise
    
    def log_prediction(self, result: ClassificationResult) -> None:
        """Log prediction to database."""
        conn = self._get_connection()
        cursor = conn.cursor()

        meta = result.raw_features or {}
        src_port = meta.get("src_port")
        dst_port = meta.get("dst_port")
        try:
            src_port = int(src_port) if src_port is not None and src_port != "" else None
        except (TypeError, ValueError):
            src_port = None
        try:
            dst_port = int(dst_port) if dst_port is not None and dst_port != "" else None
        except (TypeError, ValueError):
            dst_port = None

        try:
            cursor.execute("""
                INSERT INTO predictions
                (timestamp, run_id, flow_id, predicted_label, confidence,
                 confidence_score, model_used,
                 src_ip, dst_ip, src_port, dst_port, proto,
                 ingestion_ms, preprocessing_ms, reasoning_ms,
                 inference_ms, postprocessing_ms, total_latency_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                result.timestamp.isoformat(),
                result.run_id,
                result.flow_id,
                result.predicted_label,
                result.confidence,
                result.confidence,  # confidence_score mirrors confidence
                result.model_used,
                meta.get("src_ip"),
                meta.get("dst_ip"),
                src_port,
                dst_port,
                str(meta.get("proto")) if meta.get("proto") is not None else None,
                result.metrics.ingestion_ms,
                result.metrics.preprocessing_ms,
                result.metrics.reasoning_ms,
                result.metrics.inference_ms,
                result.metrics.postprocessing_ms,
                result.metrics.total_latency_ms,
            ))
            self.prediction_count += 1
            if self.prediction_count % 1000 == 0:
                conn.commit()
        except Exception as e:
            self.failed_inserts += 1
            if self.failed_inserts % 100 == 1:
                logger.error(
                    f"Failed to insert prediction (total failures={self.failed_inserts}): {e}"
                )
    
    def log_batch_summary(self, metrics: BatchMetrics) -> None:
        """Log batch metrics to database."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                INSERT INTO batch_metrics
                (timestamp, batch_size, avg_latency_ms, min_latency_ms, max_latency_ms,
                 successful_predictions, failed_predictions, avg_confidence, throughput_pps)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                metrics.timestamp.isoformat(),
                metrics.batch_size,
                metrics.avg_latency_ms,
                metrics.min_latency_ms,
                metrics.max_latency_ms,
                metrics.successful_predictions,
                metrics.failed_predictions,
                metrics.avg_confidence,
                metrics.throughput_pps,
            ))
            conn.commit()
        except Exception as e:
            logger.error(f"Failed to insert batch metrics: {e}")
    
    def close(self) -> None:
        """Close database connection."""
        if self.conn:
            try:
                self.conn.commit()
                self.conn.close()
                logger.info(
                    f"SQLiteResultLogger closed ({self.prediction_count} predictions, "
                    f"{self.failed_inserts} failed inserts)"
                )
            except Exception as e:
                logger.error(f"Error closing connection: {e}")
            finally:
                self.conn = None
