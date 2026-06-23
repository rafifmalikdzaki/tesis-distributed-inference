"""Tests for thesis metrics extraction."""

import pytest
import sqlite3
import json
from pathlib import Path
from modular_inference.metrics.queries import ThesisMetricsExtractor


@pytest.fixture
def populated_db(tmp_path):
    """Create a test database with sample predictions."""
    db_path = tmp_path / "test_metrics.db"
    conn = sqlite3.connect(str(db_path))
    
    # Create schema
    conn.execute("""
        CREATE TABLE predictions (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            flow_id TEXT,
            model_used TEXT,
            predicted_label TEXT,
            true_label TEXT,
            confidence_score REAL,
            ingestion_ms REAL,
            preprocessing_ms REAL,
            reasoning_ms REAL,
            inference_ms REAL,
            postprocessing_ms REAL,
            total_latency_ms REAL
        )
    """)
    
    # Insert test data — labels follow XGBoost real output: '0'=benign, '1'=attack.
    test_data = [
        ("run1", "f1", "xgboost",       "0", "0", 0.95, 1.0, 0.5, 0.2, 2.0, 0.3, 4.0),
        ("run1", "f2", "xgboost",       "1", "1", 0.92, 1.0, 0.5, 0.2, 2.1, 0.3, 4.1),
        ("run1", "f3", "random_forest", "0", "0", 0.87, 1.0, 0.5, 0.2, 2.5, 0.3, 4.5),
        ("run1", "f4", "random_forest", "1", "1", 0.91, 1.0, 0.5, 0.2, 2.4, 0.3, 4.4),
    ]
    
    for run_id, flow_id, model, pred, true, conf, ing, prep, reas, inf, post, total in test_data:
        conn.execute("""
            INSERT INTO predictions VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (run_id, flow_id, model, pred, true, conf, ing, prep, reas, inf, post, total))
    
    conn.commit()
    conn.close()
    
    return str(db_path)


def test_precision_recall_f1(populated_db):
    """Test classification metrics."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        metrics = extractor.precision_recall_f1()
        
        assert 'precision' in metrics
        assert 'recall' in metrics
        assert 'f1_score' in metrics
        assert 'accuracy' in metrics
        assert metrics['total_predictions'] == 4
        assert metrics['precision'] > 0
        assert metrics['recall'] > 0


def test_ttd_metrics(populated_db):
    """Test TTD calculation."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        ttd = extractor.total_time_detection()
        
        assert 'min_ttd_ms' in ttd
        assert 'avg_ttd_ms' in ttd
        assert 'max_ttd_ms' in ttd
        assert ttd['min_ttd_ms'] > 0
        assert ttd['avg_ttd_ms'] > 0
        assert 'p50_ttd_ms' in ttd
        assert 'p95_ttd_ms' in ttd
        assert 'p99_ttd_ms' in ttd


def test_latency_breakdown(populated_db):
    """Test latency component breakdown."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        breakdown = extractor.latency_breakdown()
        
        assert breakdown['ingestion_ms'] > 0
        assert breakdown['inference_ms'] > 0
        assert breakdown['total_ms'] > 0
        assert 'preprocessing_ms' in breakdown
        assert 'reasoning_ms' in breakdown
        assert 'postprocessing_ms' in breakdown


def test_model_comparison(populated_db):
    """Test model comparison metrics."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        comparison = extractor.model_comparison()
        
        assert len(comparison) >= 2
        assert all('model' in m for m in comparison)
        assert all('predictions' in m for m in comparison)
        assert all('avg_latency_ms' in m for m in comparison)
        assert all('avg_confidence' in m for m in comparison)


def test_export_to_csv(populated_db, tmp_path):
    """Test CSV export."""
    csv_path = tmp_path / "export.csv"
    
    with ThesisMetricsExtractor(populated_db) as extractor:
        extractor.export_to_csv(str(csv_path))
    
    assert csv_path.exists()
    
    # Verify CSV content
    with open(csv_path, 'r') as f:
        lines = f.readlines()
        assert len(lines) > 1  # Header + data
        # Check header
        header = lines[0].strip()
        assert 'model_used' in header
        assert 'predicted_label' in header


def test_model_filtering(populated_db):
    """Test filtering metrics by model."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        metrics_all = extractor.precision_recall_f1()
        metrics_xgb = extractor.precision_recall_f1('xgboost')
        metrics_rf = extractor.precision_recall_f1('random_forest')
        
        # Total should be sum of individual models
        assert metrics_xgb['total_predictions'] == 2
        assert metrics_rf['total_predictions'] == 2
        assert metrics_all['total_predictions'] == 4


def test_context_manager(populated_db):
    """Test context manager protocol."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        assert extractor.db_path == populated_db
        metrics = extractor.precision_recall_f1()
        assert metrics['total_predictions'] == 4


def test_empty_database(tmp_path):
    """Test handling of empty database."""
    db_path = tmp_path / "empty.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE predictions (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            flow_id TEXT,
            model_used TEXT,
            predicted_label TEXT,
            true_label TEXT,
            confidence_score REAL,
            ingestion_ms REAL,
            preprocessing_ms REAL,
            reasoning_ms REAL,
            inference_ms REAL,
            postprocessing_ms REAL,
            total_latency_ms REAL
        )
    """)
    conn.close()
    
    with ThesisMetricsExtractor(str(db_path)) as extractor:
        metrics = extractor.precision_recall_f1()
        assert metrics['precision'] == 0.0
        assert metrics['total_predictions'] == 0
        
        ttd = extractor.total_time_detection()
        assert ttd['avg_ttd_ms'] == 0.0
        
        breakdown = extractor.latency_breakdown()
        assert breakdown['total_ms'] == 0.0


def test_latency_breakdown_by_model(populated_db):
    """Test latency breakdown filtered by model."""
    with ThesisMetricsExtractor(populated_db) as extractor:
        breakdown_all = extractor.latency_breakdown()
        breakdown_xgb = extractor.latency_breakdown('xgboost')
        breakdown_rf = extractor.latency_breakdown('random_forest')
        
        assert breakdown_all['total_ms'] > 0
        assert breakdown_xgb['total_ms'] > 0
        assert breakdown_rf['total_ms'] > 0
