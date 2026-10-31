"""Model gateway contracts, routing, resource management, and exceptions."""

from docagent.models.gateway.exceptions import (
    CapabilityNotSupportedError,
    ModelGatewayError,
    ModelNotFoundError,
    ModelRateLimitError,
    ModelTimeoutError,
    ProviderConnectionError,
    ProviderUnavailableError,
    ResourceExhaustionError,
    StructuredOutputValidationError,
)
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RoutingDecision,
    TokenUsage,
)
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.gateway.router import ModelRouter
from docagent.models.gateway.structured import StructuredOutputValidator

__all__ = [
    "CapabilityNotSupportedError",
    "ModelGateway",
    "ModelGatewayError",
    "ModelMessage",
    "ModelNotFoundError",
    "ModelRateLimitError",
    "ModelRequest",
    "ModelResponse",
    "ModelRouter",
    "ModelTimeoutError",
    "ProviderConnectionError",
    "ProviderUnavailableError",
    "ResourceExhaustionError",
    "ResourceManager",
    "RoutingDecision",
    "StructuredOutputValidationError",
    "StructuredOutputValidator",
    "TokenUsage",
]
