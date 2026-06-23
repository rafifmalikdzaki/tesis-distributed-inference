"""CSV ingester for RustiFlow output and external IDS dataset files.

Normalizes all column names to canonical snake_case via the shared
column_normalizer, so "Src IP", "srcip", "source_ip" all become "src_ip"
and "Protocol", "protocol_type" both become "proto".
"""

import csv
import logging
from typing import Dict, List, Any
from modular_inference.core.interfaces import Ingester
from modular_inference.utils.column_normalizer import normalize_keys

logger = logging.getLogger(__name__)


class CSVIngester(Ingester):
    """Reads flows from a CSV file in batches with canonical column normalization.

    Accepts RustiFlow output, CIC-IDS CSVs, UNSW-NB15, or any CSV whose
    column names are covered by the shared alias table.

    When tail=True the ingester behaves like `tail -f`: it waits for the file
    to appear, reads rows as RustiFlow appends them, and only returns an empty
    batch after `poll_interval` seconds of no new data (the pipeline can then
    decide to keep waiting or stop).
    """

    def __init__(
        self,
        file_path: str,
        batch_size: int = 32,
        tail: bool = False,
        poll_interval: float = 0.5,
    ):
        self.file_path = file_path
        self.batch_size = batch_size
        self.tail = tail
        self.poll_interval = poll_interval
        self.file_handle = None
        self.reader = None
        self.total_read = 0

    def connect(self) -> None:
        """Open CSV file for reading, waiting for it to appear in tail mode."""
        import time
        if self.tail:
            logger.info(f"CSVIngester (tail) waiting for {self.file_path} …")
            while not __import__("os").path.exists(self.file_path):
                time.sleep(self.poll_interval)
        try:
            self.file_handle = open(self.file_path, "r", newline="")
            self.reader = csv.DictReader(self.file_handle)
            logger.info(f"CSVIngester connected to {self.file_path} (tail={self.tail})")
        except FileNotFoundError:
            logger.warning(f"CSV file not found: {self.file_path}")
            self.file_handle = None
            self.reader = None

    def get_batch(self, timeout_seconds: float = 1.0) -> List[Dict[str, Any]]:
        """Read next batch of rows, normalizing all keys to canonical snake_case.

        In tail mode: if no rows are available, sleeps poll_interval and retries
        once before returning an empty list (the pipeline loop will call again).
        """
        if self.reader is None:
            return []

        batch = []
        try:
            for _ in range(self.batch_size):
                row = next(self.reader, None)
                if row is None:
                    if self.tail and not batch:
                        # No new lines yet — sleep briefly and retry once
                        import time
                        time.sleep(self.poll_interval)
                        row = next(self.reader, None)
                    if row is None:
                        break
                batch.append(normalize_keys(row))
                self.total_read += 1
        except Exception as e:
            logger.error(f"Error reading CSV batch: {e}")

        return batch

    def close(self) -> None:
        """Close file handle."""
        if self.file_handle:
            self.file_handle.close()
            logger.info(f"CSVIngester closed. Total flows read: {self.total_read}")

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "type": "csv",
            "file_path": self.file_path,
            "tail": self.tail,
            "total_read": self.total_read,
        }
