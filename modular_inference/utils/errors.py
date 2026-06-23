"""Custom exceptions for modular inference pipeline."""


class InferencePipelineError(Exception):
    """Base exception for pipeline errors."""
    pass


class ComponentLoadError(InferencePipelineError):
    """Raised when a component cannot be loaded."""
    pass


class ValidationError(InferencePipelineError):
    """Raised when validation fails."""
    pass


class CircuitBreakerOpen(InferencePipelineError):
    """Raised when circuit breaker is open."""
    pass


class ConfigError(InferencePipelineError):
    """Raised when configuration is invalid."""
    pass
