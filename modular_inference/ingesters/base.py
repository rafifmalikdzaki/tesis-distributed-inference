"""Base ingester classes."""

import logging
from typing import Dict, List, Any
from modular_inference.core.interfaces import Ingester

logger = logging.getLogger(__name__)


class NoOpIngester(Ingester):
    """Ingester that returns empty batches (for testing)."""
    
    def connect(self) -> None:
        logger.debug("NoOpIngester.connect()")
    
    def get_batch(self, timeout_seconds: float = 1.0) -> List[Dict[str, Any]]:
        return []
    
    def close(self) -> None:
        logger.debug("NoOpIngester.close()")
    
    def get_metadata(self) -> Dict[str, Any]:
        return {"type": "noop", "status": "idle"}
