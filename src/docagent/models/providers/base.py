"""DocAgent Base Provider Adapter.

Defines the abstract interface that all local and remote model provider adapters must satisfy.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from docagent.models.gateway.models import ModelRequest, ModelResponse
from docagent.models.registry.models import ModelMetadata


class ProviderHealth(BaseModel):
    """Health check status and connectivity details for a provider."""

    provider_name: str
    is_healthy: bool
    latency_ms: float = 0.0
    available_models: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class BaseProviderAdapter(ABC):
    """Abstract interface for provider adapters (e.g. Ollama, MLX)."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name

    @abstractmethod
    def check_health(self) -> ProviderHealth:
        """Perform a live health and connectivity check on the provider."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is currently reachable and ready."""
        ...

    @abstractmethod
    def generate(self, request: ModelRequest, model_metadata: ModelMetadata) -> ModelResponse:
        """Execute a model invocation request against this provider."""
        ...
