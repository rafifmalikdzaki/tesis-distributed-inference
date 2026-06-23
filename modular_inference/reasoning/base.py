"""Base reasoning module implementations."""

from typing import Dict, Any
from modular_inference.core.interfaces import ReasoningModule
from modular_inference.metrics.schema import ReasoningOutput, ReasoningAction


class NoOpReasoningModule(ReasoningModule):
    """No-operation reasoning module that passes all flows to inference."""

    def reason(self, flow: Dict[str, Any]) -> ReasoningOutput:
        """Pass all flows to inference."""
        return ReasoningOutput(
            action=ReasoningAction.PASS_TO_INFERENCE,
            confidence=1.0,
            reasoning_trace="noop: pass through"
        )
