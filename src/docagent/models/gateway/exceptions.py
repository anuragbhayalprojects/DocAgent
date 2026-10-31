"""DocAgent Model Gateway Exceptions.

Normalized exception hierarchy for all model invocations, routing failures,
and provider interactions.
"""

from __future__ import annotations


class ModelGatewayError(Exception):
    """Base exception for all model gateway operations."""

    def __init__(self, message: str, error_code: str = "MODEL_GATEWAY_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class ModelNotFoundError(ModelGatewayError):
    """Requested model is not found in registry or provider."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="MODEL_NOT_FOUND")


class CapabilityNotSupportedError(ModelGatewayError):
    """No available model supports the requested capability."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="CAPABILITY_NOT_SUPPORTED")


class ProviderUnavailableError(ModelGatewayError):
    """Provider is offline, unreachable, or unhealthy."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="PROVIDER_UNAVAILABLE")


class ProviderConnectionError(ModelGatewayError):
    """Network or connection error communicating with provider endpoint."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="PROVIDER_CONNECTION_ERROR")


class ModelTimeoutError(ModelGatewayError):
    """Model execution exceeded the allotted deadline or timeout seconds."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="MODEL_TIMEOUT")


class StructuredOutputValidationError(ModelGatewayError):
    """Model response failed schema validation or could not be parsed as valid JSON."""

    def __init__(self, message: str, raw_content: str | None = None) -> None:
        super().__init__(message, error_code="STRUCTURED_OUTPUT_VALIDATION_ERROR")
        self.raw_content = raw_content


class ModelRateLimitError(ModelGatewayError):
    """Concurrency limit or provider rate limit exceeded."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="MODEL_RATE_LIMIT_EXCEEDED")


class ResourceExhaustionError(ModelGatewayError):
    """System memory or resource bounds prevent executing model request."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="RESOURCE_EXHAUSTION")
