"""DocAgent Model Gateway & Providers.

Responsibilities:
- Provider-independent model gateway
- Capability registry and routing
- Provider adapters (Ollama, MLX, Mock)
- Structured output validation and schema compliance
- Apple Silicon resource management & bounded execution
"""

from docagent.models.capabilities.models import (
    CapabilityRequirements,
    CapabilitySpec,
    ModelCapability,
    PreferredModelSpec,
)
from docagent.models.capabilities.registry import CapabilityRegistry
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
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.providers.mlx import MLXProviderAdapter
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.models import (
    ModelExecutionLimits,
    ModelMetadata,
    ModelStatus,
    ResourceRequirements,
)
from docagent.models.registry.registry import ModelRegistry

__all__ = [
    "BaseProviderAdapter",
    "CapabilityNotSupportedError",
    "CapabilityRegistry",
    "CapabilityRequirements",
    "CapabilitySpec",
    "MLXProviderAdapter",
    "MockProviderAdapter",
    "ModelCapability",
    "ModelExecutionLimits",
    "ModelGateway",
    "ModelGatewayError",
    "ModelMessage",
    "ModelMetadata",
    "ModelNotFoundError",
    "ModelRateLimitError",
    "ModelRegistry",
    "ModelRequest",
    "ModelResponse",
    "ModelRouter",
    "ModelStatus",
    "ModelTimeoutError",
    "OllamaProviderAdapter",
    "PreferredModelSpec",
    "ProviderConnectionError",
    "ProviderHealth",
    "ProviderUnavailableError",
    "ResourceExhaustionError",
    "ResourceManager",
    "ResourceRequirements",
    "RoutingDecision",
    "StructuredOutputValidationError",
    "StructuredOutputValidator",
    "TokenUsage",
]
