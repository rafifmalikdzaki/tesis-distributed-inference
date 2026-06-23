"""ZMQ-based ingester for real-time flow streams."""

import json
import logging
from typing import Dict, List, Any, Optional
import zmq
import pickle

from modular_inference.core.interfaces import Ingester
from modular_inference.utils.column_normalizer import normalize_keys
from modular_inference.utils.errors import InferencePipelineError

logger = logging.getLogger(__name__)


class ZMQIngester(Ingester):
    """Receives flows from ZMQ socket (SUB pattern for real-time streams)."""
    
    def __init__(
        self,
        endpoint: str,
        batch_size: int = 32,
        timeout_seconds: float = 1.0,
        format: str = "json"  # "json" or "pickle"
    ):
        """
        Initialize ZMQ ingester.
        
        Args:
            endpoint: ZMQ endpoint (e.g., "tcp://127.0.0.1:5555")
            batch_size: Max flows per batch
            timeout_seconds: Socket timeout
            format: Message format ("json" or "pickle")
        """
        self.endpoint = endpoint
        self.batch_size = batch_size
        self.timeout_seconds = timeout_seconds
        self.format = format
        self.context = None
        self.socket = None
        self.message_count = 0
    
    def connect(self) -> None:
        """Establish ZMQ connection."""
        try:
            self.context = zmq.Context()
            self.socket = self.context.socket(zmq.SUB)
            self.socket.connect(self.endpoint)
            self.socket.subscribe(b"")  # Subscribe to all messages
            
            # Set timeout in milliseconds
            self.socket.setsockopt(zmq.RCVTIMEO, int(self.timeout_seconds * 1000))
            # Unlimited receive HWM — surge buffering at the SUB side prevents
            # silent drops when the inference loop momentarily falls behind.
            self.socket.setsockopt(zmq.RCVHWM, 0)

            logger.info(f"ZMQIngester connected to {self.endpoint}")
        except Exception as e:
            raise InferencePipelineError(f"Failed to connect ZMQ: {e}") from e
    
    def get_batch(self, timeout_seconds: float = 1.0) -> List[Dict[str, Any]]:
        """
        Retrieve batch of flows from ZMQ socket.
        
        Returns:
            List of flow dicts. Empty list if timeout without data.
        """
        if self.socket is None:
            return []
        
        batch = []
        
        try:
            for _ in range(self.batch_size):
                try:
                    message = self.socket.recv()
                    flow = self._deserialize_message(message)
                    if flow:
                        batch.append(flow)
                        self.message_count += 1
                except zmq.error.Again:
                    # Timeout - return partial batch
                    break
        except Exception as e:
            logger.error(f"Error receiving from ZMQ: {e}")
        
        return batch
    
    def _deserialize_message(self, message: bytes) -> Optional[Dict[str, Any]]:
        """Parse message based on configured format."""
        try:
            if self.format == "json":
                return normalize_keys(json.loads(message.decode('utf-8')))
            elif self.format == "pickle":
                return pickle.loads(message)
            else:
                logger.warning(f"Unknown format: {self.format}")
                return None
        except Exception as e:
            logger.error(f"Failed to deserialize message: {e}")
            return None
    
    def close(self) -> None:
        """Close ZMQ connection."""
        if self.socket:
            self.socket.close()
        if self.context:
            self.context.term()
        logger.info("ZMQIngester closed")
    
    def get_metadata(self) -> Dict[str, Any]:
        """Return metadata about the source."""
        return {
            "type": "zmq",
            "endpoint": self.endpoint,
            "format": self.format,
            "message_count": self.message_count,
            "batch_size": self.batch_size,
        }
