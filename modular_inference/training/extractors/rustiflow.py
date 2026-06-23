"""RustiFlow feature extractor — wraps the rustiflow binary for all feature sets."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional

from modular_inference.training.interfaces import Extractor

# All feature sets supported by the current RustiFlow binary (from args.rs FlowType enum)
SUPPORTED_FEATURE_SETS = {"basic", "cic", "cidds", "nfstream", "rustiflow", "custom"}


class RustiFlowExtractor(Extractor):
    """Extract flow features from a PCAP file using the rustiflow binary.

    Produces a CSV with column headers using the requested feature set.
    The CSV is written to output_csv and the path is returned.

    Command format (rustiflow >=0.5, matching args.rs):
        rustiflow --features <set> --output csv --export-path <csv>
                  --packet-graph --header pcap <pcap_path>
    """

    def __init__(
        self,
        feature_set: str,
        rustiflow_bin: str = "rustiflow",
        active_timeout: int = 3600,
        idle_timeout: int = 120,
        threads: Optional[int] = None,
        skip_if_exists: bool = False,
        timeout_sec: Optional[int] = None,
    ) -> None:
        fs = feature_set.strip().lower()
        if fs not in SUPPORTED_FEATURE_SETS:
            raise ValueError(
                f"feature_set '{fs}' not supported. Choose from: {sorted(SUPPORTED_FEATURE_SETS)}"
            )
        self._feature_set = fs
        self._bin = rustiflow_bin
        self._active_timeout = active_timeout
        self._idle_timeout = idle_timeout
        self._threads = threads
        self._skip_if_exists = skip_if_exists
        self._timeout_sec = timeout_sec

    @property
    def feature_set(self) -> str:
        return self._feature_set

    def build_command(self, pcap_path: str, output_csv: str) -> List[str]:
        cmd: List[str] = [
            self._bin,
            "--features", self._feature_set,
            "--output", "csv",
            "--export-path", output_csv,
            "--packet-graph",
            "--header",
            "--active-timeout", str(self._active_timeout),
            "--idle-timeout", str(self._idle_timeout),
        ]
        if self._threads is not None:
            cmd += ["--threads", str(self._threads)]
        cmd += ["pcap", pcap_path]
        return cmd

    def extract(self, pcap_path: str, output_csv: str) -> str:
        """Run rustiflow on pcap_path, write CSV to output_csv, return output_csv."""
        out = Path(output_csv)
        out.parent.mkdir(parents=True, exist_ok=True)

        if self._skip_if_exists and out.exists():
            return str(out)

        if not Path(pcap_path).exists():
            raise FileNotFoundError(f"PCAP not found: {pcap_path}")

        cmd = self.build_command(pcap_path, str(out))
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=self._timeout_sec,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"RustiFlow extraction failed (feature_set={self._feature_set}):\n"
                f"  cmd: {' '.join(cmd)}\n"
                f"  stderr: {result.stderr.strip()}"
            )
        if not out.exists():
            raise FileNotFoundError(
                f"Expected output CSV not produced by rustiflow: {out}"
            )
        return str(out)
