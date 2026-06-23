"""File-based ingester for reading JSONL data."""

import json
import logging
from typing import Dict, List, Any, Optional
from pathlib import Path
from modular_inference.core.interfaces import Ingester

logger = logging.getLogger(__name__)


class FileIngester(Ingester):
    """Reads flows from JSONL file in batches."""
    
    def __init__(self, file_path: str, batch_size: int = 32):
        self.file_path = file_path
        self.batch_size = batch_size
        self.file_handle = None
        self.total_read = 0
    
    def connect(self) -> None:
        """Open file for reading."""
        try:
            self.file_handle = open(self.file_path, 'r')
            logger.info(f"FileIngester connected to {self.file_path}")
        except FileNotFoundError:
            logger.warning(f"File not found: {self.file_path}")
            self.file_handle = None
    
    def get_batch(self, timeout_seconds: float = 1.0) -> List[Dict[str, Any]]:
        """Read next batch of flows from file."""
        if self.file_handle is None:
            return []
        
        batch = []
        try:
            for _ in range(self.batch_size):
                line = self.file_handle.readline()
                if not line:
                    break
                try:
                    flow = json.loads(line)
                    batch.append(flow)
                    self.total_read += 1
                except json.JSONDecodeError as e:
                    logger.warning(f"Failed to parse JSON line: {e}")
        except Exception as e:
            logger.error(f"Error reading batch: {e}")
        
        return batch
    
    def close(self) -> None:
        """Close file handle."""
        if self.file_handle:
            self.file_handle.close()
            logger.info(f"FileIngester closed. Total flows read: {self.total_read}")
    
    def get_metadata(self) -> Dict[str, Any]:
        return {
            "type": "file",
            "file_path": self.file_path,
            "total_read": self.total_read,
        }
