"""Case-based reasoning module."""

import logging
from typing import Dict, List, Any, Optional
from modular_inference.core.interfaces import ReasoningModule
from modular_inference.metrics.schema import ReasoningOutput, ReasoningAction

logger = logging.getLogger(__name__)


class CBRModule(ReasoningModule):
    """Case-Based Reasoning for anomaly detection."""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        Initialize CBR module.
        
        Args:
            config: Optional CBR-specific configuration
        """
        self.config = config or {}
        self.case_base = []
        self._init_default_cases()
    
    def _init_default_cases(self) -> None:
        """Initialize with common attack signatures."""
        self.case_base = [
            {
                "name": "port_scan",
                "signature": {"protocol": "TCP", "low_packet_ratio": True},
                "label": "scan"
            },
            {
                "name": "ddos_pattern",
                "signature": {"high_packet_count": True, "low_bytes": True},
                "label": "ddos"
            },
            {
                "name": "data_exfiltration",
                "signature": {"high_bytes": True, "unusual_port": True},
                "label": "exfiltration"
            },
        ]
    
    def reason(self, flow: Dict[str, Any]) -> ReasoningOutput:
        """
        Apply CBR reasoning to flow.
        
        Returns:
            ReasoningOutput indicating action and confidence
        """
        best_match = None
        best_confidence = 0.0
        
        for case in self.case_base:
            confidence = self._match_case(flow, case["signature"])
            if confidence > best_confidence:
                best_confidence = confidence
                best_match = case
        
        if best_match and best_confidence > 0.7:
            return ReasoningOutput(
                action=ReasoningAction.PASS_TO_INFERENCE,
                confidence=best_confidence,
                reasoning_trace=f"CBR matched case: {best_match['name']}"
            )
        
        return ReasoningOutput(
            action=ReasoningAction.PASS_TO_INFERENCE,
            confidence=0.5,
            reasoning_trace="CBR: no strong match, deferring to inference"
        )
    
    def _match_case(self, flow: Dict[str, Any], signature: Dict[str, Any]) -> float:
        """Calculate confidence that flow matches a case signature."""
        if not signature:
            return 0.0
        
        matches = 0
        total = len(signature)
        
        for key, expected_value in signature.items():
            if key == "low_packet_ratio":
                packets_sent = flow.get("packets_sent", 0)
                packets_recv = flow.get("packets_received", 0)
                total_packets = packets_sent + packets_recv
                if total_packets > 0:
                    ratio = packets_sent / total_packets
                    if expected_value and (ratio < 0.2 or ratio > 0.8):
                        matches += 1
            elif key == "high_packet_count":
                if flow.get("packets_sent", 0) + flow.get("packets_received", 0) > 100:
                    matches += 1
            elif key == "low_bytes":
                if flow.get("bytes_sent", 0) + flow.get("bytes_received", 0) < 1000:
                    matches += 1
            elif key == "high_bytes":
                if flow.get("bytes_sent", 0) + flow.get("bytes_received", 0) > 1000000:
                    matches += 1
            elif key == "unusual_port":
                port = flow.get("dst_port", 0)
                if port not in [80, 443, 22, 21, 25, 53]:
                    matches += 1
            elif key in flow and flow[key] == expected_value:
                matches += 1
        
        return matches / total if total > 0 else 0.0
