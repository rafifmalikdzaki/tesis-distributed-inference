"""Rule-based reasoning module."""

import logging
import re
from typing import Dict, List, Any, Optional
from modular_inference.core.interfaces import ReasoningModule
from modular_inference.metrics.schema import ReasoningOutput, ReasoningAction

logger = logging.getLogger(__name__)


class RulesModule(ReasoningModule):
    """Rule-based reasoning using simple if-then rules."""
    
    def __init__(self, rules: Optional[List[Dict[str, Any]]] = None):
        """
        Initialize rules module.
        
        Args:
            rules: List of rule definitions
        """
        self.rules = rules or self._default_rules()
    
    def _default_rules(self) -> List[Dict[str, Any]]:
        """Define default detection rules."""
        return [
            {
                "name": "blacklist_port",
                "condition": "dst_port in [4444, 5555, 9999]",
                "action": ReasoningAction.BLOCK,
                "confidence": 0.9
            },
            {
                "name": "private_to_private",
                "condition": "private_src and private_dst",
                "action": ReasoningAction.PASS_TO_INFERENCE,
                "confidence": 0.5
            },
            {
                "name": "high_velocity",
                "condition": "duration < 0.1 and packets > 100",
                "action": ReasoningAction.PASS_TO_INFERENCE,
                "confidence": 0.7
            },
        ]
    
    def reason(self, flow: Dict[str, Any]) -> ReasoningOutput:
        """
        Apply rule-based reasoning to flow.
        
        Returns:
            ReasoningOutput with action and confidence
        """
        for rule in self.rules:
            if self._evaluate_rule(flow, rule):
                return ReasoningOutput(
                    action=rule["action"],
                    confidence=rule.get("confidence", 0.5),
                    reasoning_trace=f"Rule matched: {rule['name']}"
                )
        
        return ReasoningOutput(
            action=ReasoningAction.PASS_TO_INFERENCE,
            confidence=0.5,
            reasoning_trace="Rules: no match, deferring to inference"
        )
    
    def _evaluate_rule(self, flow: Dict[str, Any], rule: Dict[str, Any]) -> bool:
        """Evaluate if a rule applies to a flow."""
        rule_name = rule.get("name", "")
        
        if "blacklist_port" in rule_name:
            dst_port = flow.get("dst_port", 0)
            return dst_port in [4444, 5555, 9999]
        
        if "private_to_private" in rule_name:
            src_private = self._is_private_ip(flow.get("src_ip", ""))
            dst_private = self._is_private_ip(flow.get("dst_ip", ""))
            return src_private and dst_private
        
        if "high_velocity" in rule_name:
            duration = flow.get("duration", 0)
            packets = flow.get("packets_sent", 0) + flow.get("packets_received", 0)
            return duration < 0.1 and packets > 100
        
        return False
    
    def _is_private_ip(self, ip: str) -> bool:
        """Check if IP is in private range."""
        private_ranges = [
            r"^10\.",
            r"^172\.(1[6-9]|2\d|3[01])\.",
            r"^192\.168\.",
            r"^127\.",
        ]
        return any(re.match(pattern, ip) for pattern in private_ranges)
