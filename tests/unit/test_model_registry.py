"""Unit tests for DocAgent Model Registry."""

from pathlib import Path

import pytest

from docagent.models.capabilities.models import ModelCapability
from docagent.models.registry.models import (
    ModelExecutionLimits,
    ModelMetadata,
    ModelStatus,
    ResourceRequirements,
)
from docagent.models.registry.registry import ModelRegistry

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def test_model_registry_registration_and_lookup() -> None:
    """Verify programmatic registration, lookup, and case-insensitivity for providers."""
    reg = ModelRegistry()

    meta = ModelMetadata(
        model_id="test-model-7b",
        provider="ollama",
        capabilities=[ModelCapability.GENERAL_REASONING, ModelCapability.STRUCTURED_EXTRACTION],
        context_window_tokens=8192,
        supports_structured_output=True,
        resource_requirements=ResourceRequirements(estimated_vram_mb=4000),
        status=ModelStatus.AVAILABLE,
        execution_limits=ModelExecutionLimits(max_concurrent_requests=2),
        priority_rank=10,
    )
    reg.register(meta)

    # Lookup with exact provider
    res1 = reg.get("test-model-7b", "ollama")
    assert res1 is not None
    assert res1.model_id == "test-model-7b"
    assert res1.priority_rank == 10

    # Lookup with uppercase provider (case-insensitive)
    res2 = reg.get("test-model-7b", "OLLAMA")
    assert res2 is not None

    # Lookup without provider
    res3 = reg.get("test-model-7b")
    assert res3 is not None

    # Lookup missing model
    assert reg.get("nonexistent-model") is None


def test_model_registry_find_by_capability_and_status() -> None:
    """Verify finding models by capability with status filtering and priority sorting."""
    reg = ModelRegistry()

    m1 = ModelMetadata(
        model_id="model-fast",
        provider="ollama",
        capabilities=[ModelCapability.CLASSIFICATION],
        status=ModelStatus.AVAILABLE,
        priority_rank=20,
    )
    m2 = ModelMetadata(
        model_id="model-primary",
        provider="ollama",
        capabilities=[ModelCapability.CLASSIFICATION],
        status=ModelStatus.AVAILABLE,
        priority_rank=10,
    )
    m3 = ModelMetadata(
        model_id="model-offline",
        provider="mlx",
        capabilities=[ModelCapability.CLASSIFICATION],
        status=ModelStatus.UNAVAILABLE,
        priority_rank=5,
    )

    reg.register(m1)
    reg.register(m2)
    reg.register(m3)

    # Find all regardless of status
    all_class = reg.find_by_capability(ModelCapability.CLASSIFICATION)
    assert len(all_class) == 3
    # Sorted by priority_rank (5, 10, 20)
    assert [m.model_id for m in all_class] == ["model-offline", "model-primary", "model-fast"]

    # Filter by AVAILABLE status
    available_class = reg.find_by_capability(
        ModelCapability.CLASSIFICATION, status=ModelStatus.AVAILABLE
    )
    assert len(available_class) == 2
    assert [m.model_id for m in available_class] == ["model-primary", "model-fast"]

    # Missing capability
    assert reg.find_by_capability(ModelCapability.VISION) == []


def test_model_registry_update_status() -> None:
    """Verify updating operational status of a registered model."""
    reg = ModelRegistry()

    meta = ModelMetadata(
        model_id="m1",
        provider="ollama",
        capabilities=[ModelCapability.GENERAL_REASONING],
        status=ModelStatus.AVAILABLE,
    )
    reg.register(meta)

    assert reg.get("m1") is not None
    assert reg.get("m1").status == ModelStatus.AVAILABLE  # type: ignore[union-attr]

    # Update to DEGRADED
    updated = reg.update_status("m1", "ollama", ModelStatus.DEGRADED)
    assert updated
    assert reg.get("m1").status == ModelStatus.DEGRADED  # type: ignore[union-attr]

    # Update non-existent model
    assert not reg.update_status("unknown", "ollama", ModelStatus.AVAILABLE)


def test_model_registry_load_from_yaml() -> None:
    """Verify loading registry from config/models/registry.yaml."""
    reg = ModelRegistry()
    config_path = PROJECT_ROOT / "config" / "models" / "registry.yaml"
    reg.load_from_yaml(config_path)

    models = reg.list_models()
    assert len(models) >= 5

    # Check that qwen2.5:7b-instruct-q4_K_M is registered
    qwen7b = reg.get("qwen2.5:7b-instruct-q4_K_M", "ollama")
    assert qwen7b is not None
    assert qwen7b.is_local
    assert ModelCapability.GENERAL_REASONING in qwen7b.capabilities
    assert qwen7b.supports_structured_output
    assert qwen7b.context_window_tokens >= 8192

    # Check that qwen2.5:7b-instruct and qwen2.5:3b-instruct are registered
    qwen7b_clean = reg.get("qwen2.5:7b-instruct", "ollama")
    assert qwen7b_clean is not None
    assert qwen7b_clean.context_window_tokens == 32768
    assert ModelCapability.GENERAL_REASONING in qwen7b_clean.capabilities

    qwen3b_clean = reg.get("qwen2.5:3b-instruct", "ollama")
    assert qwen3b_clean is not None
    assert qwen3b_clean.context_window_tokens == 32768
    assert ModelCapability.FAST_EXTRACTION in qwen3b_clean.capabilities

    # Check that gemma3:4b is registered with vision and 131k context window
    gemma4b = reg.get("gemma3:4b", "ollama")
    assert gemma4b is not None
    assert gemma4b.supports_vision is True
    assert gemma4b.context_window_tokens == 131072
    assert ModelCapability.VISION in gemma4b.capabilities
    assert ModelCapability.GENERAL_REASONING in gemma4b.capabilities

    # Check non-existent config path
    with pytest.raises(FileNotFoundError):
        reg.load_from_yaml("nonexistent/config.yaml")
