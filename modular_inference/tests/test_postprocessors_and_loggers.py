"""Tests for postprocessors and result loggers."""

import json
import sqlite3
import tempfile
import os
from datetime import datetime
from pathlib import Path

import pytest

from modular_inference.postprocessors.threshold import ThresholdPostprocessor
from modular_inference.loggers.json_logger import JSONStreamLogger
from modular_inference.loggers.sqlite_logger import SQLiteResultLogger
from modular_inference.metrics.schema import (
    PredictionBatch, ClassificationResult, ExecutionMetrics, BatchMetrics
)


class TestThresholdPostprocessor:
    """Tests for ThresholdPostprocessor."""
    
    def test_init_valid_threshold(self):
        """Test initialization with valid thresholds."""
        # Test min
        pp = ThresholdPostprocessor(threshold=0.0)
        assert pp.threshold == 0.0
        
        # Test max
        pp = ThresholdPostprocessor(threshold=1.0)
        assert pp.threshold == 1.0
        
        # Test mid
        pp = ThresholdPostprocessor(threshold=0.5)
        assert pp.threshold == 0.5
    
    def test_init_invalid_threshold_too_low(self):
        """Test initialization with threshold below 0.0."""
        with pytest.raises(ValueError, match="Threshold must be between"):
            ThresholdPostprocessor(threshold=-0.1)
    
    def test_init_invalid_threshold_too_high(self):
        """Test initialization with threshold above 1.0."""
        with pytest.raises(ValueError, match="Threshold must be between"):
            ThresholdPostprocessor(threshold=1.1)
    
    def test_process_all_accept(self):
        """Test processing when all predictions exceed threshold."""
        pp = ThresholdPostprocessor(threshold=0.5)
        
        batch = PredictionBatch(
            flow_ids=["flow1", "flow2", "flow3"],
            raw_scores={"scores": [0.8, 0.9, 0.7]},
            predicted_labels=["benign", "malicious", "benign"],
            confidence_scores=[0.8, 0.9, 0.7],
            inference_times_ms=[1.0, 1.2, 1.1],
            model_used="test_model"
        )
        
        results = pp.process(batch)
        
        assert len(results) == 3
        assert all(r.predicted_label in ["benign", "malicious"] for r in results)
        assert pp.accepted_count == 3
        assert pp.rejected_count == 0
    
    def test_process_all_reject(self):
        """Test processing when all predictions fall below threshold."""
        pp = ThresholdPostprocessor(threshold=0.9)
        
        batch = PredictionBatch(
            flow_ids=["flow1", "flow2"],
            raw_scores={"scores": [0.3, 0.4]},
            predicted_labels=["benign", "malicious"],
            confidence_scores=[0.3, 0.4],
            inference_times_ms=[1.0, 1.2],
            model_used="test_model"
        )
        
        results = pp.process(batch)
        
        assert len(results) == 2
        assert all(r.predicted_label == "uncertain" for r in results)
        assert pp.accepted_count == 0
        assert pp.rejected_count == 2
    
    def test_process_mixed(self):
        """Test processing with mixed accept/reject."""
        pp = ThresholdPostprocessor(threshold=0.7)
        
        batch = PredictionBatch(
            flow_ids=["flow1", "flow2", "flow3", "flow4"],
            raw_scores={"scores": [0.8, 0.6, 0.9, 0.5]},
            predicted_labels=["benign", "malicious", "benign", "malicious"],
            confidence_scores=[0.8, 0.6, 0.9, 0.5],
            inference_times_ms=[1.0, 1.1, 1.2, 1.3],
            model_used="test_model"
        )
        
        results = pp.process(batch)
        
        assert len(results) == 4
        assert results[0].predicted_label == "benign"  # 0.8 >= 0.7
        assert results[1].predicted_label == "uncertain"  # 0.6 < 0.7
        assert results[2].predicted_label == "benign"  # 0.9 >= 0.7
        assert results[3].predicted_label == "uncertain"  # 0.5 < 0.7
        
        assert pp.accepted_count == 2
        assert pp.rejected_count == 2
    
    def test_process_preserves_confidence(self):
        """Test that confidence scores are preserved in results."""
        pp = ThresholdPostprocessor(threshold=0.5)
        
        batch = PredictionBatch(
            flow_ids=["flow1"],
            raw_scores={},
            predicted_labels=["benign"],
            confidence_scores=[0.75],
            inference_times_ms=[1.5],
            model_used="test_model"
        )
        
        results = pp.process(batch)
        
        assert results[0].confidence == 0.75
    
    def test_process_preserves_flow_id(self):
        """Test that flow IDs are preserved in results."""
        pp = ThresholdPostprocessor(threshold=0.5)
        
        batch = PredictionBatch(
            flow_ids=["flow_abc_123"],
            raw_scores={},
            predicted_labels=["benign"],
            confidence_scores=[0.8],
            inference_times_ms=[1.0],
            model_used="test_model"
        )
        
        results = pp.process(batch)
        
        assert results[0].flow_id == "flow_abc_123"
    
    def test_metadata(self):
        """Test metadata reporting."""
        pp = ThresholdPostprocessor(threshold=0.75)
        pp.accepted_count = 10
        pp.rejected_count = 5
        
        metadata = pp.get_metadata()
        
        assert metadata["type"] == "threshold"
        assert metadata["threshold"] == 0.75
        assert metadata["accepted_count"] == 10
        assert metadata["rejected_count"] == 5


class TestJSONStreamLogger:
    """Tests for JSONStreamLogger."""
    
    def test_log_prediction_single(self):
        """Test logging a single prediction."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            logger = JSONStreamLogger(output_file)
            
            result = ClassificationResult(
                flow_id="flow1",
                predicted_label="benign",
                confidence=0.95,
                model_used="test_model",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run1"
            )
            
            logger.log_prediction(result)
            logger.close()
            
            # Verify file exists and contains valid JSON
            assert os.path.exists(output_file)
            with open(output_file, 'r') as f:
                line = f.readline()
                data = json.loads(line)
                assert data["flow_id"] == "flow1"
                assert data["predicted_label"] == "benign"
                assert data["confidence"] == 0.95
                assert data["model_used"] == "test_model"
    
    def test_log_multiple_predictions(self):
        """Test logging multiple predictions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            logger = JSONStreamLogger(output_file)
            
            for i in range(5):
                result = ClassificationResult(
                    flow_id=f"flow{i}",
                    predicted_label="benign" if i % 2 == 0 else "malicious",
                    confidence=0.8 + i * 0.01,
                    model_used="test_model",
                    reasoning_output=None,
                    metrics=ExecutionMetrics(
                        ingestion_ms=1.0,
                        preprocessing_ms=2.0,
                        reasoning_ms=0.0,
                        inference_ms=5.0,
                        postprocessing_ms=1.0,
                        total_latency_ms=9.0,
                        timestamp=datetime.utcnow()
                    ),
                    raw_features={},
                    timestamp=datetime.utcnow(),
                    run_id="run1"
                )
                logger.log_prediction(result)
            
            logger.close()
            
            # Verify all records were written
            with open(output_file, 'r') as f:
                lines = f.readlines()
                assert len(lines) == 5
                for i, line in enumerate(lines):
                    data = json.loads(line)
                    assert data["flow_id"] == f"flow{i}"
    
    def test_log_batch_summary(self):
        """Test logging batch summary metrics."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            logger = JSONStreamLogger(output_file)
            
            metrics = BatchMetrics(
                batch_size=10,
                timestamp=datetime.utcnow(),
                avg_latency_ms=5.5,
                min_latency_ms=3.0,
                max_latency_ms=8.0,
                successful_predictions=9,
                failed_predictions=1,
                avg_confidence=0.92,
                throughput_pps=1000.0
            )
            
            logger.log_batch_summary(metrics)
            logger.close()
            
            # Verify batch summary was written
            with open(output_file, 'r') as f:
                line = f.readline()
                data = json.loads(line)
                assert data["type"] == "batch_summary"
                assert data["batch_size"] == 10
                assert data["avg_latency_ms"] == 5.5
                assert data["throughput_pps"] == 1000.0
    
    def test_jsonl_format_valid(self):
        """Test that output is valid JSONL (one JSON object per line)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            logger = JSONStreamLogger(output_file)
            
            for i in range(3):
                result = ClassificationResult(
                    flow_id=f"flow{i}",
                    predicted_label="benign",
                    confidence=0.9,
                    model_used="test_model",
                    reasoning_output=None,
                    metrics=ExecutionMetrics(
                        ingestion_ms=1.0,
                        preprocessing_ms=2.0,
                        reasoning_ms=0.0,
                        inference_ms=5.0,
                        postprocessing_ms=1.0,
                        total_latency_ms=9.0,
                        timestamp=datetime.utcnow()
                    ),
                    raw_features={},
                    timestamp=datetime.utcnow(),
                    run_id="run1"
                )
                logger.log_prediction(result)
            
            logger.close()
            
            # Verify each line is valid JSON
            with open(output_file, 'r') as f:
                for i, line in enumerate(f):
                    line = line.strip()
                    if line:
                        data = json.loads(line)
                        assert "flow_id" in data
    
    def test_close_flushes_data(self):
        """Test that close() flushes data to disk."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            logger = JSONStreamLogger(output_file)
            
            result = ClassificationResult(
                flow_id="flow1",
                predicted_label="benign",
                confidence=0.9,
                model_used="test_model",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run1"
            )
            
            logger.log_prediction(result)
            # Before close, file might not be flushed
            logger.close()
            
            # After close, file should contain data
            with open(output_file, 'r') as f:
                data = json.loads(f.readline())
                assert data["flow_id"] == "flow1"
    
    def test_append_mode(self):
        """Test that logger appends to existing file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "predictions.jsonl")
            
            # First logger session
            logger1 = JSONStreamLogger(output_file)
            result1 = ClassificationResult(
                flow_id="flow1",
                predicted_label="benign",
                confidence=0.9,
                model_used="model1",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run1"
            )
            logger1.log_prediction(result1)
            logger1.close()
            
            # Second logger session
            logger2 = JSONStreamLogger(output_file)
            result2 = ClassificationResult(
                flow_id="flow2",
                predicted_label="malicious",
                confidence=0.85,
                model_used="model1",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run2"
            )
            logger2.log_prediction(result2)
            logger2.close()
            
            # Verify both records are in file
            with open(output_file, 'r') as f:
                lines = f.readlines()
                assert len(lines) == 2
                data1 = json.loads(lines[0])
                data2 = json.loads(lines[1])
                assert data1["flow_id"] == "flow1"
                assert data2["flow_id"] == "flow2"


class TestSQLiteResultLogger:
    """Tests for SQLiteResultLogger."""
    
    def test_init_creates_database(self):
        """Test that initialization creates database file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            logger.close()
            
            assert os.path.exists(db_path)
    
    def test_schema_creation(self):
        """Test that schema tables are created."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            # Check tables exist
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='predictions'"
            )
            assert cursor.fetchone() is not None
            
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='batch_metrics'"
            )
            assert cursor.fetchone() is not None
            
            conn.close()
            logger.close()
    
    def test_indexes_created(self):
        """Test that indexes are created for efficient queries."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            # Check indexes exist
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            
            indexes = [
                "idx_predictions_run_id",
                "idx_predictions_model",
                "idx_predictions_label"
            ]
            
            for idx in indexes:
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
                    (idx,)
                )
                assert cursor.fetchone() is not None, f"Index {idx} not created"
            
            conn.close()
            logger.close()
    
    def test_log_prediction_single(self):
        """Test logging a single prediction to database."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            result = ClassificationResult(
                flow_id="flow1",
                predicted_label="benign",
                confidence=0.95,
                model_used="test_model",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run1"
            )
            
            logger.log_prediction(result)
            logger.close()
            
            # Verify record was inserted
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM predictions WHERE flow_id=?", ("flow1",))
            row = cursor.fetchone()
            assert row is not None
            
            # Verify data
            assert row[3] == "flow1"  # flow_id column
            assert row[4] == "benign"  # predicted_label column
            
            conn.close()
    
    def test_log_multiple_predictions(self):
        """Test logging multiple predictions to database."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            for i in range(5):
                result = ClassificationResult(
                    flow_id=f"flow{i}",
                    predicted_label="benign" if i % 2 == 0 else "malicious",
                    confidence=0.8 + i * 0.01,
                    model_used="test_model",
                    reasoning_output=None,
                    metrics=ExecutionMetrics(
                        ingestion_ms=1.0,
                        preprocessing_ms=2.0,
                        reasoning_ms=0.0,
                        inference_ms=5.0,
                        postprocessing_ms=1.0,
                        total_latency_ms=9.0,
                        timestamp=datetime.utcnow()
                    ),
                    raw_features={},
                    timestamp=datetime.utcnow(),
                    run_id="run1"
                )
                logger.log_prediction(result)
            
            logger.close()
            
            # Verify records were inserted
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM predictions")
            count = cursor.fetchone()[0]
            assert count == 5
            
            conn.close()
    
    def test_log_batch_summary(self):
        """Test logging batch summary metrics to database."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            metrics = BatchMetrics(
                batch_size=10,
                timestamp=datetime.utcnow(),
                avg_latency_ms=5.5,
                min_latency_ms=3.0,
                max_latency_ms=8.0,
                successful_predictions=9,
                failed_predictions=1,
                avg_confidence=0.92,
                throughput_pps=1000.0
            )
            
            logger.log_batch_summary(metrics)
            logger.close()
            
            # Verify record was inserted
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM batch_metrics")
            row = cursor.fetchone()
            assert row is not None
            
            # Verify data
            assert row[2] == 10  # batch_size column
            assert row[3] == 5.5  # avg_latency_ms column
            
            conn.close()
    
    def test_query_by_run_id(self):
        """Test querying predictions by run_id."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            # Log predictions with different run_ids
            for run_id in ["run1", "run2"]:
                for i in range(3):
                    result = ClassificationResult(
                        flow_id=f"{run_id}_flow{i}",
                        predicted_label="benign",
                        confidence=0.9,
                        model_used="test_model",
                        reasoning_output=None,
                        metrics=ExecutionMetrics(
                            ingestion_ms=1.0,
                            preprocessing_ms=2.0,
                            reasoning_ms=0.0,
                            inference_ms=5.0,
                            postprocessing_ms=1.0,
                            total_latency_ms=9.0,
                            timestamp=datetime.utcnow()
                        ),
                        raw_features={},
                        timestamp=datetime.utcnow(),
                        run_id=run_id
                    )
                    logger.log_prediction(result)
            
            logger.close()
            
            # Query by run_id
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM predictions WHERE run_id=?", ("run1",))
            count = cursor.fetchone()[0]
            assert count == 3
            
            conn.close()
    
    def test_query_by_model(self):
        """Test querying predictions by model_used."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            # Log predictions with different models
            for model in ["model_a", "model_b"]:
                result = ClassificationResult(
                    flow_id=f"flow_{model}",
                    predicted_label="benign",
                    confidence=0.9,
                    model_used=model,
                    reasoning_output=None,
                    metrics=ExecutionMetrics(
                        ingestion_ms=1.0,
                        preprocessing_ms=2.0,
                        reasoning_ms=0.0,
                        inference_ms=5.0,
                        postprocessing_ms=1.0,
                        total_latency_ms=9.0,
                        timestamp=datetime.utcnow()
                    ),
                    raw_features={},
                    timestamp=datetime.utcnow(),
                    run_id="run1"
                )
                logger.log_prediction(result)
            
            logger.close()
            
            # Query by model
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM predictions WHERE model_used=?", ("model_a",))
            count = cursor.fetchone()[0]
            assert count == 1
            
            conn.close()
    
    def test_query_by_label(self):
        """Test querying predictions by predicted_label."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            # Log predictions with different labels
            labels = ["benign", "malicious", "benign"]
            for i, label in enumerate(labels):
                result = ClassificationResult(
                    flow_id=f"flow{i}",
                    predicted_label=label,
                    confidence=0.9,
                    model_used="test_model",
                    reasoning_output=None,
                    metrics=ExecutionMetrics(
                        ingestion_ms=1.0,
                        preprocessing_ms=2.0,
                        reasoning_ms=0.0,
                        inference_ms=5.0,
                        postprocessing_ms=1.0,
                        total_latency_ms=9.0,
                        timestamp=datetime.utcnow()
                    ),
                    raw_features={},
                    timestamp=datetime.utcnow(),
                    run_id="run1"
                )
                logger.log_prediction(result)
            
            logger.close()
            
            # Query by label
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM predictions WHERE predicted_label=?", ("benign",))
            count = cursor.fetchone()[0]
            assert count == 2
            
            conn.close()
    
    def test_close_closes_connection(self):
        """Test that close() properly closes database connection."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "results.db")
            logger = SQLiteResultLogger(db_path)
            
            result = ClassificationResult(
                flow_id="flow1",
                predicted_label="benign",
                confidence=0.9,
                model_used="test_model",
                reasoning_output=None,
                metrics=ExecutionMetrics(
                    ingestion_ms=1.0,
                    preprocessing_ms=2.0,
                    reasoning_ms=0.0,
                    inference_ms=5.0,
                    postprocessing_ms=1.0,
                    total_latency_ms=9.0,
                    timestamp=datetime.utcnow()
                ),
                raw_features={},
                timestamp=datetime.utcnow(),
                run_id="run1"
            )
            
            logger.log_prediction(result)
            logger.close()
            
            # Verify connection is closed by checking conn is None
            assert logger.conn is None
