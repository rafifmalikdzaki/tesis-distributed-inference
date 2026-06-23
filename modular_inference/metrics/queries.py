"""SQL queries for thesis metrics extraction."""

import sqlite3
from typing import Dict, List, Tuple, Any
from pathlib import Path


class ThesisMetricsExtractor:
    """Extract thesis-relevant metrics from SQLite database."""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
    
    def close(self):
        """Close database connection."""
        self.conn.close()
    
    def __enter__(self):
        return self
    
    def __exit__(self, *args):
        self.close()
    
    def precision_recall_f1(self, model_name: str = None) -> Dict[str, float]:
        """Compute Precision (3.5), Recall (3.6), F1-Score (3.7).

        Confusion matrix is built on the binary attack(=1) vs benign(=0) axis,
        matching XGBoost's string-int output (``predicted_label`` ∈ {'0','1'})
        and the biflow labeler's ``true_label`` written by
        ``label_predictions_db``.

        Args:
            model_name: Filter by model (e.g., 'xgboost'). None = all models.

        Returns:
            Dict with precision, recall, f1_score, accuracy, confusion-matrix
            cells, plus ``error`` field when ground-truth labels are absent.
        """
        # Guard: bail early with a clear message when ground-truth is missing,
        # rather than silently returning zeros that look like a model collapse.
        cursor = self.conn.cursor()
        guard_q = "SELECT COUNT(*) AS n_labeled FROM predictions WHERE true_label IS NOT NULL"
        guard_params: list = []
        if model_name:
            guard_q += " AND model_used = ?"
            guard_params.append(model_name)
        cursor.execute(guard_q, guard_params)
        labeled_count = cursor.fetchone()['n_labeled']
        if labeled_count == 0:
            return {
                'precision': 0.0,
                'recall': 0.0,
                'f1_score': 0.0,
                'accuracy': 0.0,
                'total_predictions': 0,
                'error': (
                    "No rows have true_label set. Run "
                    "`python -m modular_inference.metrics.label_predictions "
                    "<db> <biflow_csv>` to populate ground truth, then retry."
                ),
            }

        query = """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN predicted_label = '1' AND true_label = '1' THEN 1 ELSE 0 END) AS tp,
                SUM(CASE WHEN predicted_label = '1' AND true_label = '0' THEN 1 ELSE 0 END) AS fp,
                SUM(CASE WHEN predicted_label = '0' AND true_label = '1' THEN 1 ELSE 0 END) AS fn,
                SUM(CASE WHEN predicted_label = '0' AND true_label = '0' THEN 1 ELSE 0 END) AS tn
            FROM predictions
            WHERE true_label IS NOT NULL
        """
        params = []
        if model_name:
            query += " AND model_used = ?"
            params.append(model_name)

        cursor.execute(query, params)
        row = cursor.fetchone()

        if not row or row['total'] == 0:
            return {
                'precision': 0.0, 'recall': 0.0, 'f1_score': 0.0,
                'accuracy': 0.0, 'total_predictions': 0,
            }

        tp = row['tp'] or 0
        fp = row['fp'] or 0
        fn = row['fn'] or 0
        tn = row['tn'] or 0
        total = tp + fp + fn + tn

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1        = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        accuracy  = (tp + tn) / total if total > 0 else 0.0

        return {
            'precision': round(precision, 4),
            'recall': round(recall, 4),
            'f1_score': round(f1, 4),
            'accuracy': round(accuracy, 4),
            'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'total_predictions': total,
        }
    
    def total_time_detection(self) -> Dict[str, float]:
        """Calculate TTD (Total Time to Detection) statistics.
        
        Returns:
            Dict with TTD stats (min, max, avg, p50, p95, p99)
        """
        query = """
            SELECT 
                MIN(total_latency_ms) as min_ttd,
                MAX(total_latency_ms) as max_ttd,
                AVG(total_latency_ms) as avg_ttd
            FROM predictions
            WHERE total_latency_ms > 0
        """
        
        cursor = self.conn.cursor()
        cursor.execute(query)
        row = cursor.fetchone()
        
        result = {
            'min_ttd_ms': row['min_ttd'] if row['min_ttd'] else 0.0,
            'max_ttd_ms': row['max_ttd'] if row['max_ttd'] else 0.0,
            'avg_ttd_ms': round(row['avg_ttd'], 3) if row['avg_ttd'] else 0.0,
        }
        
        # SQLite doesn't support PERCENTILE_CONT natively, use approximate
        # Calculate percentiles using LIMIT offset approach
        percentile_queries = [
            ("p50", 0.5),
            ("p95", 0.95),
            ("p99", 0.99),
        ]
        
        cursor.execute("SELECT COUNT(*) as cnt FROM predictions WHERE total_latency_ms > 0")
        count_row = cursor.fetchone()
        total_count = count_row['cnt'] if count_row else 0
        
        for percentile_name, percentile_value in percentile_queries:
            if total_count > 0:
                offset = int(total_count * percentile_value)
                percentile_query = f"""
                    SELECT total_latency_ms
                    FROM predictions
                    WHERE total_latency_ms > 0
                    ORDER BY total_latency_ms
                    LIMIT 1 OFFSET {offset}
                """
                try:
                    cursor.execute(percentile_query)
                    p_row = cursor.fetchone()
                    result[f'{percentile_name}_ttd_ms'] = round(p_row['total_latency_ms'], 3) if p_row else 0.0
                except Exception:
                    result[f'{percentile_name}_ttd_ms'] = 0.0
            else:
                result[f'{percentile_name}_ttd_ms'] = 0.0
        
        return result
    
    def latency_breakdown(self, model_name: str = None) -> Dict[str, float]:
        """Breakdown latency by component.
        
        Args:
            model_name: Filter by model. None = average across models.
        
        Returns:
            Dict with component timing averages
        """
        query = """
            SELECT 
                AVG(ingestion_ms) as avg_ingestion,
                AVG(preprocessing_ms) as avg_preprocessing,
                AVG(reasoning_ms) as avg_reasoning,
                AVG(inference_ms) as avg_inference,
                AVG(postprocessing_ms) as avg_postprocessing,
                AVG(total_latency_ms) as avg_total
            FROM predictions
        """
        params = []
        if model_name:
            query += " WHERE model_used = ?"
            params.append(model_name)
        
        cursor = self.conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()
        
        if not row:
            return {
                'ingestion_ms': 0.0,
                'preprocessing_ms': 0.0,
                'reasoning_ms': 0.0,
                'inference_ms': 0.0,
                'postprocessing_ms': 0.0,
                'total_ms': 0.0
            }
        
        return {
            'ingestion_ms': round(row['avg_ingestion'] or 0.0, 3),
            'preprocessing_ms': round(row['avg_preprocessing'] or 0.0, 3),
            'reasoning_ms': round(row['avg_reasoning'] or 0.0, 3),
            'inference_ms': round(row['avg_inference'] or 0.0, 3),
            'postprocessing_ms': round(row['avg_postprocessing'] or 0.0, 3),
            'total_ms': round(row['avg_total'] or 0.0, 3),
        }
    
    def model_comparison(self) -> List[Dict[str, Any]]:
        """Compare metrics across all models.
        
        Returns:
            List of dicts with model comparison data
        """
        query = """
            SELECT 
                model_used,
                COUNT(*) as num_predictions,
                AVG(total_latency_ms) as avg_latency_ms,
                MIN(total_latency_ms) as min_latency_ms,
                MAX(total_latency_ms) as max_latency_ms,
                AVG(confidence_score) as avg_confidence
            FROM predictions
            GROUP BY model_used
            ORDER BY avg_latency_ms ASC
        """
        
        cursor = self.conn.cursor()
        cursor.execute(query)
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            results.append({
                'model': row['model_used'],
                'predictions': row['num_predictions'],
                'avg_latency_ms': round(row['avg_latency_ms'], 3),
                'min_latency_ms': round(row['min_latency_ms'], 3),
                'max_latency_ms': round(row['max_latency_ms'], 3),
                'avg_confidence': round(row['avg_confidence'] or 0.0, 4),
            })
        
        return results
    
    def export_to_csv(self, output_path: str):
        """Export full predictions table to CSV.
        
        Args:
            output_path: Path to write CSV file
        """
        import csv
        
        query = "SELECT * FROM predictions ORDER BY run_id, flow_id"
        cursor = self.conn.cursor()
        cursor.execute(query)
        rows = cursor.fetchall()
        
        if not rows:
            return
        
        # Get column names
        columns = [description[0] for description in cursor.description]
        
        with open(output_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow(dict(row))
