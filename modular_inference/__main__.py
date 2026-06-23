"""Command-line entry point for modular_inference pipeline."""

import sys
import argparse
import logging
from pathlib import Path

from modular_inference.core import InferencePipeline
from modular_inference.config import load_pipeline_config


def main():
    """CLI entry point for the inference pipeline."""
    parser = argparse.ArgumentParser(
        description="Run modular ML inference pipeline from configuration file"
    )
    parser.add_argument(
        "config_path",
        type=str,
        help="Path to YAML configuration file"
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)"
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=float("inf"),
        help="Run duration in seconds. Default: run forever (suited for Docker services)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Load config and validate without running pipeline"
    )

    args = parser.parse_args()
    
    # Configure logging
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    logger = logging.getLogger(__name__)
    
    try:
        # Resolve config path
        config_path = Path(args.config_path).resolve()
        if not config_path.exists():
            logger.error(f"Config file not found: {config_path}")
            return 1
        
        logger.info(f"Loading configuration from {config_path}")
        
        # Load and validate config
        config = load_pipeline_config(str(config_path))
        logger.info(f"Configuration loaded successfully")
        logger.debug(f"Config: {config}")
        
        if args.dry_run:
            logger.info("Dry-run mode: Configuration validated. Exiting.")
            return 0
        
        # Create and run pipeline
        logger.info("Creating inference pipeline...")
        pipeline = InferencePipeline(config)
        
        logger.info("Starting pipeline execution...")
        stats = pipeline.run(duration_seconds=args.duration)
        
        logger.info(f"Pipeline execution completed successfully")
        logger.info(f"Statistics: {stats}")
        return 0
        
    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user")
        return 130
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
