"""Unit tests for DocAgent Model Router."""

import pytest

from docagent.models.capabilities.models import (
    CapabilitySpec,
    ModelCapability,
    PreferredModelSpec,
)
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.exceptions import (
    CapabilityNotSupportedError,
    ProviderUnavailableError,
)
from docagent.models.gateway.models import ModelRequest
from docagent.models.gateway.router import ModelRouter
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.registry.models import (
    ModelMetadata,
)
from docagent.models.registry.registry import ModelRegistry


@pytest.fixture
def routing_environment() -> tuple[
    CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]
]:
    cap_reg = CapabilityRegistry()
    model_reg = ModelRegistry()

    # Capabilities
    cap_reg.register(
        CapabilitySpec(
            name="general_reasoning",
            capability=ModelCapability.GENERAL_REASONING,
            description="Reasoning",
            min_context_window=8192,
            preferred_models=[
                PreferredModelSpec(provider="ollama", model="qwen-7b", priority=1),
                PreferredModelSpec(provider="mlx", model="mlx-7b", priority=2),
            ],
        )
    )

    cap_reg.register(
        CapabilitySpec(
            name="classification",
            capability=ModelCapability.CLASSIFICATION,
            description="Fast classification",
            min_context_window=4096,
            preferred_models=[
                PreferredModelSpec(provider="ollama", model="qwen-3b", priority=1),
            ],
        )
    )

    # Models
    model_reg.register(
        ModelMetadata(
            model_id="qwen-7b",
            provider="ollama",
            capabilities=[ModelCapability.GENERAL_REASONING],
            context_window_tokens=8192,
            supports_structured_output=True,
            priority_rank=10,
        )
    )
    model_reg.register(
        ModelMetadata(
            model_id="mlx-7b",
            provider="mlx",
            capabilities=[ModelCapability.GENERAL_REASONING],
            context_window_tokens=8192,
            supports_structured_output=True,
            priority_rank=20,
        )
    )
    model_reg.register(
        ModelMetadata(
            model_id="qwen-3b",
            provider="ollama",
            capabilities=[ModelCapability.CLASSIFICATION],
            context_window_tokens=4096,
            priority_rank=10,
        )
    )

    # Providers
    providers = {
        "ollama": MockProviderAdapter(provider_name="ollama", is_healthy=True),
        "mlx": MockProviderAdapter(provider_name="mlx", is_healthy=True),
    }

    return cap_reg, model_reg, providers


def test_router_selects_primary_preferred_model(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify router selects primary preferred model when available."""
    cap_reg, model_reg, providers = routing_environment
    router = ModelRouter(cap_reg, model_reg, providers)

    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test prompt")
    model, adapter, decision = router.route(req)

    assert model.model_id == "qwen-7b"
    assert adapter.provider_name == "ollama"
    assert not decision.fallback_occurred
    assert decision.fallback_reason is None
    assert decision.selected_model_id == "qwen-7b"


def test_router_falls_back_when_primary_provider_offline(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify router falls back to secondary model when primary provider is offline."""
    cap_reg, model_reg, providers = routing_environment
    # Set Ollama provider to unhealthy
    providers["ollama"].set_healthy(False)

    router = ModelRouter(cap_reg, model_reg, providers)

    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test prompt")
    model, adapter, decision = router.route(req)

    assert model.model_id == "mlx-7b"
    assert adapter.provider_name == "mlx"
    assert decision.fallback_occurred
    assert decision.fallback_reason is not None
    assert "qwen-7b" in decision.fallback_reason
    assert "fell back to 'mlx/mlx-7b'" in decision.fallback_reason


def test_router_honors_caller_preference(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify router selects caller's preferred model if specified and compatible."""
    cap_reg, model_reg, providers = routing_environment
    router = ModelRouter(cap_reg, model_reg, providers)

    # Caller requests mlx-7b specifically
    req = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        preferred_model="mlx-7b",
        preferred_provider="mlx",
        prompt="Test prompt",
    )
    model, adapter, decision = router.route(req)

    assert model.model_id == "mlx-7b"
    assert adapter.provider_name == "mlx"


def test_router_raises_when_capability_not_supported(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify CapabilityNotSupportedError when no model supports the capability."""
    cap_reg, model_reg, providers = routing_environment
    router = ModelRouter(cap_reg, model_reg, providers)

    req = ModelRequest(capability=ModelCapability.EMBEDDINGS, prompt="Generate embedding")
    with pytest.raises(CapabilityNotSupportedError, match="No registered models"):
        router.route(req)


def test_router_raises_when_all_providers_unavailable(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify ProviderUnavailableError when all candidate models' providers are offline."""
    cap_reg, model_reg, providers = routing_environment
    providers["ollama"].set_healthy(False)
    providers["mlx"].set_healthy(False)

    router = ModelRouter(cap_reg, model_reg, providers)

    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test prompt")
    with pytest.raises(ProviderUnavailableError, match="No available provider or model"):
        router.route(req)


def test_router_filters_out_models_with_insufficient_context(
    routing_environment: tuple[CapabilityRegistry, ModelRegistry, dict[str, MockProviderAdapter]],
) -> None:
    """Verify router skips models that do not meet min context window."""
    cap_reg, model_reg, providers = routing_environment
    # Add a model with small context window
    model_reg.register(
        ModelMetadata(
            model_id="tiny-model",
            provider="ollama",
            capabilities=[ModelCapability.GENERAL_REASONING],
            context_window_tokens=2048,  # requires 8192
            priority_rank=1,  # highest rank
        )
    )

    router = ModelRouter(cap_reg, model_reg, providers)
    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test")
    model, _, _ = router.route(req)

    # tiny-model is skipped because context window 2048 < 8192
    assert model.model_id == "qwen-7b"
