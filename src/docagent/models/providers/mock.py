"""DocAgent Mock Provider Adapter for testing.

Provides deterministic responses, simulated delays, errors, and custom response handlers
for comprehensive unit testing without network dependencies.
"""

from __future__ import annotations

from collections.abc import Callable

from docagent.models.gateway.exceptions import (
    ModelTimeoutError,
    ProviderUnavailableError,
)
from docagent.models.gateway.models import (
    ModelRequest,
    ModelResponse,
    TokenUsage,
)
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.registry.models import ModelMetadata


class MockProviderAdapter(BaseProviderAdapter):
    """In-memory mock provider for deterministic testing."""

    def __init__(
        self,
        provider_name: str = "mock",
        is_healthy: bool = True,
        latency_ms: float = 1.0,
        default_response: str = "Mock model response",
        custom_handler: Callable[[ModelRequest, ModelMetadata], ModelResponse] | None = None,
        simulate_timeout: bool = False,
        simulate_error: Exception | None = None,
    ) -> None:
        super().__init__(provider_name=provider_name)
        self._is_healthy = is_healthy
        self.latency_ms = latency_ms
        self.default_response = default_response
        self.custom_handler = custom_handler
        self.simulate_timeout = simulate_timeout
        self.simulate_error = simulate_error
        self.invocation_count = 0
        self.invocations: list[tuple[ModelRequest, ModelMetadata]] = []

    def set_healthy(self, healthy: bool) -> None:
        self._is_healthy = healthy

    def check_health(self) -> ProviderHealth:
        return ProviderHealth(
            provider_name=self.provider_name,
            is_healthy=self._is_healthy,
            latency_ms=self.latency_ms,
            available_models=["mock-model-1", "mock-model-2"],
            details={"invocation_count": self.invocation_count},
        )

    def is_available(self) -> bool:
        return self._is_healthy

    def generate(self, request: ModelRequest, model_metadata: ModelMetadata) -> ModelResponse:
        self.invocation_count += 1
        self.invocations.append((request, model_metadata))

        if not self._is_healthy:
            raise ProviderUnavailableError(
                f"Mock provider '{self.provider_name}' is set to unhealthy"
            )

        if self.simulate_timeout:
            raise ModelTimeoutError(f"Simulated timeout on mock provider '{self.provider_name}'")

        if self.simulate_error:
            raise self.simulate_error

        if self.custom_handler:
            return self.custom_handler(request, model_metadata)

        content = self.default_response
        if request.response_schema is not None:
            # If schema requested, content defaults to configured default_response
            content = self.default_response

        return ModelResponse(
            request_id=request.request_id,
            model_id=model_metadata.model_id,
            provider=self.provider_name,
            content=content,
            usage=TokenUsage(
                prompt_tokens=10,
                completion_tokens=20,
                total_tokens=30,
            ),
            latency_ms=self.latency_ms,
            finish_reason="stop",
        )
