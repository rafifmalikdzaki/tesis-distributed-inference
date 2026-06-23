"""Main inference pipeline orchestrator."""

import time
import logging
from typing import Dict, Any, List
from datetime import datetime
from pathlib import Path
import json

from modular_inference.config import PipelineConfig, load_pipeline_config
from modular_inference.config import (
    IngesterType, PreprocessorType, ReasoningType,
    InferenceModelType, PostprocessorType, LoggerType
)
from modular_inference.core.interfaces import (
    Ingester, Preprocessor, ReasoningModule, InferenceModel, Postprocessor, ResultLogger
)
from modular_inference.metrics.schema import (
    ExecutionMetrics, FeatureSchema, ReasoningAction,
)

logger = logging.getLogger(__name__)


class InferencePipeline:
    """Orchestrates the full inference pipeline."""
    
    def __init__(self, config: PipelineConfig):
        """
        Initialize pipeline with configuration.
        
        Args:
            config: PipelineConfig loaded from YAML
        """
        self.config = config
        self.run_id = config.run_id or datetime.utcnow().isoformat()
        
        # Instantiate components via factory methods
        self.ingester = self._create_ingester(config.ingester)
        self.preprocessor = self._create_preprocessor(config.preprocessor)
        self.reasoning_module = self._create_reasoning_module(config.reasoning)
        self.inference_model = self._create_inference_model(config.inference_model)
        self.postprocessor = self._create_postprocessor(config.postprocessor)
        self.loggers = self._create_loggers(config.loggers)
        
        logger.info(f"Pipeline initialized with run_id={self.run_id}")
    
    def _load_schema(self, schema_name: str, model_path: str = None) -> FeatureSchema:
        """Load feature schema by name, optionally from a model metadata file.

        Fails fast (ConfigError) if a sidecar .features.json is expected but
        missing/empty, unless MODULAR_INFERENCE_ALLOW_DUMMY=1 is set (for tests).
        Empty feature lists silently produce wrong predictions, so this guard
        is critical for production correctness.
        """
        import os
        from modular_inference.utils.errors import ConfigError

        feature_names = []
        feat_file = None
        if model_path:
            p = Path(model_path)
            feat_file = p.parent / (p.stem + ".features.json")
            if feat_file.exists():
                try:
                    data = json.loads(feat_file.read_text())
                    feature_names = data.get("feature_columns", [])
                    logger.info(f"Loaded {len(feature_names)} features from {feat_file}")
                except Exception as e:
                    logger.warning(f"Failed to load features from {feat_file}: {e}")

        allow_empty = os.environ.get("MODULAR_INFERENCE_ALLOW_DUMMY") == "1"
        if not feature_names and not allow_empty:
            raise ConfigError(
                f"Empty feature schema for '{schema_name}'. "
                f"Expected sidecar at: {feat_file or '<no model_path>'}. "
                "Set MODULAR_INFERENCE_ALLOW_DUMMY=1 for tests."
            )

        return FeatureSchema(
            feature_names=feature_names,
            feature_types={name: "float" for name in feature_names},
            required_features=feature_names,
            feature_set_name=schema_name
        )

    def _create_ingester(self, config) -> Ingester:
        """Factory method for ingesters."""
        from modular_inference.ingesters.base import NoOpIngester

        if config.type == IngesterType.FILE:
            from modular_inference.ingesters.file_ingester import FileIngester
            return FileIngester(config.file_path, batch_size=config.batch_size)

        if config.type == IngesterType.CSV:
            from modular_inference.ingesters.csv_ingester import CSVIngester
            return CSVIngester(
                config.file_path,
                batch_size=config.batch_size,
                tail=config.tail,
                poll_interval=config.poll_interval,
            )

        if config.type == IngesterType.ZMQ:
            from modular_inference.ingesters.zmq_ingester import ZMQIngester
            if not config.zmq_endpoint:
                raise ValueError("ingester.zmq_endpoint is required for ZMQ ingester")
            return ZMQIngester(
                endpoint=config.zmq_endpoint,
                batch_size=config.batch_size,
                timeout_seconds=config.timeout_seconds,
            )

        if config.type == IngesterType.NSQ:
            raise NotImplementedError(
                f"Ingester type '{config.type.value}' is not yet implemented. "
                "Use 'file', 'csv', or 'zmq'."
            )

        raise ValueError(f"Unknown ingester type: {config.type}")
    
    def _create_preprocessor(self, config) -> Preprocessor:
        """Factory method for preprocessors."""
        model_path = self.config.inference_model.model_path
        schema = self._load_schema(config.feature_schema, model_path)

        if config.type == PreprocessorType.VALIDATOR:
            from modular_inference.preprocessors.validator import FeatureValidator
            return FeatureValidator(schema)

        if config.type == PreprocessorType.ZSCORE_NORMALIZER:
            from modular_inference.preprocessors.normalizers import ZScoreNormalizer
            return ZScoreNormalizer(schema)

        if config.type == PreprocessorType.MINMAX_NORMALIZER:
            from modular_inference.preprocessors.normalizers import MinMaxNormalizer
            return MinMaxNormalizer(schema)

        raise ValueError(f"Unknown preprocessor type: {config.type}")
    
    def _create_reasoning_module(self, config) -> ReasoningModule:
        """Factory method for reasoning modules."""
        from modular_inference.reasoning.base import NoOpReasoningModule

        if config.type == ReasoningType.NOOP:
            return NoOpReasoningModule()

        if config.type == ReasoningType.CBR:
            from modular_inference.reasoning.cbr_module import CBRModule
            return CBRModule(config.cbr_config)

        if config.type == ReasoningType.RULES:
            from modular_inference.reasoning.rules_module import RulesModule
            rules = config.rules_config.get("rules") if config.rules_config else None
            return RulesModule(rules)

        if config.type == ReasoningType.HYBRID:
            raise NotImplementedError(
                "Reasoning type 'hybrid' is not yet implemented. Use 'noop', 'cbr', or 'rules'."
            )

        raise ValueError(f"Unknown reasoning type: {config.type}")
    
    def _create_inference_model(self, config) -> InferenceModel:
        """Factory method for inference models."""
        schema = self._load_schema(config.feature_schema, config.model_path)

        if config.type == InferenceModelType.XGBOOST:
            from modular_inference.inference_models.xgboost_model import XGBoostModel
            model = XGBoostModel(schema)
            model.load_model(config.model_path)
            return model

        if config.type == InferenceModelType.RANDOM_FOREST:
            from modular_inference.inference_models.random_forest import RandomForestModel
            model = RandomForestModel(schema)
            model.load_model(config.model_path)
            return model

        if config.type in (InferenceModelType.SVM, InferenceModelType.NEURAL_NETWORK):
            raise NotImplementedError(
                f"Inference model type '{config.type.value}' is not yet implemented. "
                "Use 'xgboost' or 'random_forest'."
            )

        raise ValueError(f"Unknown inference model type: {config.type}")
    
    def _create_postprocessor(self, config) -> Postprocessor:
        """Factory method for postprocessors."""
        if config.type == PostprocessorType.PASSTHROUGH:
            from modular_inference.postprocessors.base import PassThruPostprocessor
            return PassThruPostprocessor()

        if config.type == PostprocessorType.THRESHOLD:
            from modular_inference.postprocessors.threshold import ThresholdPostprocessor
            threshold = config.threshold if config.threshold is not None else 0.5
            return ThresholdPostprocessor(threshold=threshold)

        if config.type == PostprocessorType.ENSEMBLE:
            raise NotImplementedError(
                "Postprocessor type 'ensemble' is not yet implemented. "
                "Use 'passthrough' or 'threshold'."
            )

        raise ValueError(f"Unknown postprocessor type: {config.type}")
    
    def _create_loggers(self, configs: List) -> List[ResultLogger]:
        """Factory method for result loggers."""
        from modular_inference.loggers.base import PrintLogger
        from modular_inference.loggers.json_logger import JSONStreamLogger
        from modular_inference.loggers.sqlite_logger import SQLiteResultLogger

        loggers = []
        for cfg in configs:
            if cfg.type == LoggerType.JSON:
                loggers.append(JSONStreamLogger(cfg.output_path))
            elif cfg.type == LoggerType.SQLITE:
                loggers.append(SQLiteResultLogger(cfg.output_path))
            elif cfg.type == LoggerType.TEXT:
                from modular_inference.loggers.text_logger import TextPredictionLogger
                loggers.append(TextPredictionLogger(cfg.output_path))
            elif cfg.type in (LoggerType.PROMETHEUS, LoggerType.COMPOSITE):
                raise NotImplementedError(
                    f"Logger type '{cfg.type.value}' is not yet implemented. "
                    "Use 'json', 'sqlite', or 'text'."
                )
            else:
                raise ValueError(f"Unknown logger type: {cfg.type}")
        return loggers if loggers else [PrintLogger()]
    
    def run(self, duration_seconds: float = 60.0) -> Dict[str, Any]:
        """
        Execute the pipeline for specified duration.
        
        6-Phase Loop:
        1. Ingest: Get batch of flows from source
        2. Preprocess: Validate and normalize features
        3. Reason: Apply reasoning module (pre-inference filtering)
        4. Infer: Run ML model on remaining flows
        5. Postprocess: Apply threshold, ensemble, etc.
        6. Log: Write results and metrics
        
        Args:
            duration_seconds: How long to run (default 60 seconds)
            
        Returns:
            Dict with execution statistics
        """
        logger.info(f"Starting pipeline execution for {duration_seconds} seconds")
        
        start_time = time.time()
        total_flows_processed = 0
        total_predictions = 0
        total_errors = 0
        
        try:
            self.ingester.connect()
            
            while (time.time() - start_time) < duration_seconds:
                try:
                    # Phase 1: Ingest
                    t_ingest_start = time.perf_counter()
                    batch = self.ingester.get_batch(timeout_seconds=1.0)
                    t_after_ingest = time.perf_counter()
                    if not batch:
                        is_file_eof = (
                            self.config.ingester.type == IngesterType.FILE
                            or (self.config.ingester.type == IngesterType.CSV and not self.config.ingester.tail)
                        )
                        if total_flows_processed > 0 and is_file_eof:
                            # Non-tailing file ingester hit EOF — exit cleanly
                            time.sleep(0.1)
                            batch_retry = self.ingester.get_batch(timeout_seconds=0.1)
                            if not batch_retry:
                                break
                        continue

                    total_flows_processed += len(batch)

                    # Phase 2: Preprocess
                    preprocessed = self.preprocessor.transform(batch)
                    t_after_preprocess = time.perf_counter()

                    # Phase 3: Reason
                    flows_to_infer = []
                    for flow in preprocessed:
                        result = self.reasoning_module.reason(flow)
                        if result.action == ReasoningAction.PASS_TO_INFERENCE:
                            flows_to_infer.append(flow)
                    t_after_reason = time.perf_counter()

                    if not flows_to_infer:
                        continue

                    # Phase 4: Infer
                    predictions = self.inference_model.predict(flows_to_infer)
                    total_predictions += predictions.batch_size
                    t_after_infer = time.perf_counter()

                    # Phase 5: Postprocess
                    results = self.postprocessor.process(predictions)
                    t_after_postprocess = time.perf_counter()

                    # Per-batch phase timings (ms). inference_ms stays per-flow
                    # (already captured inside the model), the others are batch-uniform.
                    ingest_ms = (t_after_ingest - t_ingest_start) * 1000.0
                    preprocess_ms = (t_after_preprocess - t_after_ingest) * 1000.0
                    reason_ms = (t_after_reason - t_after_preprocess) * 1000.0
                    postprocess_ms = (t_after_postprocess - t_after_infer) * 1000.0

                    # Phase 6: Log — patch real phase latencies into each result.
                    for result in results:
                        result.run_id = self.run_id
                        prev = result.metrics
                        result.metrics = ExecutionMetrics(
                            ingestion_ms=ingest_ms,
                            preprocessing_ms=preprocess_ms,
                            reasoning_ms=reason_ms,
                            inference_ms=prev.inference_ms,
                            postprocessing_ms=postprocess_ms,
                            total_latency_ms=(
                                ingest_ms + preprocess_ms + reason_ms
                                + prev.inference_ms + postprocess_ms
                            ),
                            timestamp=prev.timestamp,
                        )
                        for log in self.loggers:
                            log.log_prediction(result)
                    
                except Exception as e:
                    total_errors += 1
                    logger.error(f"Error in pipeline loop: {e}", exc_info=True)
                    # Don't spin too fast on error
                    time.sleep(0.5)
        
        finally:
            try:
                self.ingester.close()
            except Exception:
                pass
            
            for log in self.loggers:
                try:
                    log.close()
                except Exception:
                    pass
        
        elapsed = time.time() - start_time
        stats = {
            'run_id': self.run_id,
            'elapsed_seconds': elapsed,
            'total_flows_processed': total_flows_processed,
            'total_predictions': total_predictions,
            'total_errors': total_errors,
            'throughput_pps': total_flows_processed / elapsed if elapsed > 0 else 0,
        }
        
        logger.info(f"Pipeline execution complete. Stats: {stats}")
        return stats

    @staticmethod
    def from_config_file(config_path: str) -> 'InferencePipeline':
        """Load pipeline from YAML configuration file."""
        config = load_pipeline_config(config_path)
        return InferencePipeline(config)
