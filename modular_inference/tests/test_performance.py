"""Performance benchmarks for the inference pipeline."""

import pytest
import json
import tempfile
import time
import csv
from pathlib import Path
from modular_inference.core.pipeline import InferencePipeline
from modular_inference.config import (
    PipelineConfig, IngesterConfig, PreprocessorConfig,
    ReasoningConfig, InferenceModelConfig, PostprocessorConfig, LoggerConfig,
    IngesterType, PreprocessorType, ReasoningType, InferenceModelType,
    PostprocessorType, LoggerType
)

@pytest.fixture
def large_flows_file(tmp_path):
    """Create large test dataset."""
    flows_file = tmp_path / "flows_large.jsonl"
    with open(flows_file, 'w') as f:
        for i in range(1000):
            flow = {
                "flow_id": f"flow_{i:05d}",
                "src_ip": f"192.168.1.{i % 255}",
                "dst_ip": f"10.0.0.{i % 255}",
                "f1": float(i % 100),
                "f2": float((i * 2) % 100),
                "f3": float((i * 3) % 100),
            }
            f.write(json.dumps(flow) + '\n')
    return str(flows_file)

def test_throughput_xgboost(tmp_path, large_flows_file):
    """Benchmark throughput with XGBoost model."""
    json_output = tmp_path / "bench_xgb.jsonl"
    
    config = PipelineConfig(
        name="bench_xgboost",
        run_id="bench_xgb_001",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=large_flows_file,
            batch_size=64
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[LoggerConfig(type=LoggerType.JSON, output_path=str(json_output))]
    )
    
    pipeline = InferencePipeline(config)
    
    start = time.time()
    stats = pipeline.run(duration_seconds=10.0)
    elapsed = time.time() - start
    
    throughput_pps = stats['total_flows_processed'] / elapsed if elapsed > 0 else 0
    
    print(f"\nXGBoost Throughput: {throughput_pps:.2f} flows/sec")
    print(f"Total flows: {stats['total_flows_processed']}")
    print(f"Total predictions: {stats['total_predictions']}")
    
    assert stats['total_flows_processed'] > 0
    assert throughput_pps > 0

def test_throughput_random_forest(tmp_path, large_flows_file):
    """Benchmark throughput with RandomForest model."""
    json_output = tmp_path / "bench_rf.jsonl"
    
    config = PipelineConfig(
        name="bench_randomforest",
        run_id="bench_rf_001",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=large_flows_file,
            batch_size=64
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.RANDOM_FOREST,
            model_path="/tmp/nonexistent.joblib",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[LoggerConfig(type=LoggerType.JSON, output_path=str(json_output))]
    )
    
    pipeline = InferencePipeline(config)
    
    start = time.time()
    stats = pipeline.run(duration_seconds=10.0)
    elapsed = time.time() - start
    
    throughput_pps = stats['total_flows_processed'] / elapsed if elapsed > 0 else 0
    
    print(f"\nRandomForest Throughput: {throughput_pps:.2f} flows/sec")
    print(f"Total flows: {stats['total_flows_processed']}")
    
    assert stats['total_flows_processed'] > 0

def test_latency_measurement(tmp_path, large_flows_file):
    """Measure per-flow latencies from JSON output."""
    json_output = tmp_path / "latency_test.jsonl"
    
    config = PipelineConfig(
        name="latency_test",
        run_id="latency_001",
        ingester=IngesterConfig(
            type=IngesterType.FILE,
            file_path=large_flows_file,
            batch_size=32
        ),
        preprocessor=PreprocessorConfig(
            type=PreprocessorType.VALIDATOR,
            feature_schema="test"
        ),
        reasoning=ReasoningConfig(type=ReasoningType.NOOP),
        inference_model=InferenceModelConfig(
            type=InferenceModelType.XGBOOST,
            model_path="/tmp/nonexistent.pkl",
            feature_schema="test"
        ),
        postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
        loggers=[LoggerConfig(type=LoggerType.JSON, output_path=str(json_output))]
    )
    
    pipeline = InferencePipeline(config)
    stats = pipeline.run(duration_seconds=5.0)
    
    # Read latencies from JSON output
    latencies = []
    with open(json_output, 'r') as f:
        for line in f:
            try:
                record = json.loads(line)
                if 'latency_ms' in record:
                    latencies.append(record['latency_ms'])
            except json.JSONDecodeError:
                pass
    
    if latencies:
        import statistics
        avg_latency = statistics.mean(latencies)
        min_latency = min(latencies)
        max_latency = max(latencies)
        stdev_latency = statistics.stdev(latencies) if len(latencies) > 1 else 0
        
        print(f"\nLatency Statistics:")
        print(f"  Count: {len(latencies)}")
        print(f"  Min: {min_latency:.3f}ms")
        print(f"  Max: {max_latency:.3f}ms")
        print(f"  Avg: {avg_latency:.3f}ms")
        print(f"  StdDev: {stdev_latency:.3f}ms")
        
        assert avg_latency > 0

def test_generate_benchmark_report(tmp_path, large_flows_file):
    """Generate CSV report comparing models."""
    report_path = tmp_path / "benchmark_report.csv"
    
    models = [
        ("xgboost", InferenceModelType.XGBOOST, "/tmp/nonexistent.pkl"),
        ("random_forest", InferenceModelType.RANDOM_FOREST, "/tmp/nonexistent.joblib"),
    ]
    
    results = []
    
    for model_name, model_type, model_path in models:
        json_output = tmp_path / f"bench_{model_name}.jsonl"
        
        config = PipelineConfig(
            name=f"bench_{model_name}",
            run_id=f"bench_{model_name}_001",
            ingester=IngesterConfig(
                type=IngesterType.FILE,
                file_path=large_flows_file,
                batch_size=64
            ),
            preprocessor=PreprocessorConfig(
                type=PreprocessorType.VALIDATOR,
                feature_schema="test"
            ),
            reasoning=ReasoningConfig(type=ReasoningType.NOOP),
            inference_model=InferenceModelConfig(
                type=model_type,
                model_path=model_path,
                feature_schema="test"
            ),
            postprocessor=PostprocessorConfig(type=PostprocessorType.PASSTHROUGH),
            loggers=[LoggerConfig(type=LoggerType.JSON, output_path=str(json_output))]
        )
        
        pipeline = InferencePipeline(config)
        
        start = time.time()
        stats = pipeline.run(duration_seconds=5.0)
        elapsed = time.time() - start
        
        throughput = stats['total_flows_processed'] / elapsed if elapsed > 0 else 0
        
        results.append({
            'model': model_name,
            'flows_processed': stats['total_flows_processed'],
            'predictions': stats['total_predictions'],
            'errors': stats['total_errors'],
            'elapsed_seconds': round(elapsed, 2),
            'throughput_pps': round(throughput, 2),
        })
    
    # Write CSV report
    if results:
        with open(report_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        
        print(f"\nBenchmark Report: {report_path}")
        for result in results:
            print(f"  {result['model']}: {result['throughput_pps']} flows/sec")
        
        assert report_path.exists()
