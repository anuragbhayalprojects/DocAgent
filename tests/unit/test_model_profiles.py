"""Unit tests for Unified Model Profiles, Alias Resolution, and Resource Governance.

Validates that:
1. Model profiles and aliases load correctly from config/ directory.
2. The default profile is 'local_balanced' with primary LLM 'qwen2.5:7b-instruct'.
3. Inactive models are correctly identified and skipped during default routing.
4. Profiles can be switched dynamically ('local_lightweight', 'local_multimodal').
5. Model tag aliases resolve canonical model IDs.
6. Resource policy loads correctly and enforces concurrency limits for Apple Silicon M5.
7. PipelineAPIService endpoints correctly expose profiles and dynamic switching.
"""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from docagent.api.models import SwitchModelProfileRequest
from docagent.api.service import PipelineAPIService
from docagent.models.capabilities.models import ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelRequest
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.gateway.router import ModelRouter
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.models import (
    ModelActivationStatus,
    ModelInstallationStatus,
    ModelLifecycleState,
)
from docagent.models.registry.registry import ModelRegistry


@pytest.fixture
def model_registry() -> ModelRegistry:
    """Fixture initializing ModelRegistry with project config."""
    reg = ModelRegistry()
    reg.load_from_yaml(Path("config/models/registry.yaml"))
    return reg


@pytest.fixture
def capability_registry() -> CapabilityRegistry:
    """Fixture initializing CapabilityRegistry with project config."""
    reg = CapabilityRegistry()
    reg.load_from_yaml(Path("config/models/registry.yaml"))
    return reg


def test_model_profiles_and_aliases_loaded(model_registry: ModelRegistry) -> None:
    """Verify profiles and aliases are automatically loaded from config/."""
    profiles = model_registry.list_profiles()
    profile_ids = [p.profile_id for p in profiles]
    assert "local_balanced" in profile_ids
    assert "local_lightweight" in profile_ids
    assert "local_multimodal" in profile_ids

    # Default profile is local_balanced
    active = model_registry.get_active_profile()
    assert active is not None
    assert active.profile_id == "local_balanced"
    assert active.primary_llm == "qwen2.5:7b-instruct"

    # Alias resolution
    assert model_registry.resolve_alias("qwen-7b") == "qwen2.5:7b-instruct"
    assert model_registry.resolve_alias("qwen2.5:7b") == "qwen2.5:7b-instruct"
    assert model_registry.resolve_alias("qwen2.5:7b-instruct-q4_K_M") == "qwen2.5:7b-instruct"
    assert model_registry.resolve_alias("qwen-3b") == "qwen2.5:3b-instruct"
    assert model_registry.resolve_alias("gemma-4b") == "gemma3:4b"


def test_default_profile_activation_states(model_registry: ModelRegistry) -> None:
    """Verify default activation states in 'local_balanced' profile."""
    # qwen2.5:7b-instruct should be ACTIVE
    meta_7b = model_registry.get("qwen2.5:7b-instruct", "ollama")
    assert meta_7b is not None
    assert meta_7b.is_active is True
    assert meta_7b.lifecycle_state == ModelLifecycleState.ACTIVE

    # qwen2.5:3b-instruct should be INACTIVE
    meta_3b = model_registry.get("qwen2.5:3b-instruct", "ollama")
    assert meta_3b is not None
    assert meta_3b.is_active is False
    assert meta_3b.lifecycle_state == ModelLifecycleState.INACTIVE

    # gemma3:4b should be INACTIVE
    meta_gemma = model_registry.get("gemma3:4b", "ollama")
    assert meta_gemma is not None
    assert meta_gemma.is_active is False
    assert meta_gemma.lifecycle_state == ModelLifecycleState.INACTIVE

    # chandra should be NOT_INSTALLED, DISABLED, UNAVAILABLE
    meta_chandra = model_registry.get("datalab-to/chandra-ocr-2")
    assert meta_chandra is not None
    assert meta_chandra.is_active is False
    assert meta_chandra.lifecycle_state == ModelLifecycleState.UNAVAILABLE
    assert meta_chandra.installation_status == ModelInstallationStatus.NOT_INSTALLED
    assert meta_chandra.activation_status == ModelActivationStatus.DISABLED


def test_switch_to_lightweight_profile(model_registry: ModelRegistry) -> None:
    """Test switching active profile to 'local_lightweight'."""
    switched = model_registry.set_active_profile("local_lightweight")
    assert switched.profile_id == "local_lightweight"
    assert switched.primary_llm == "qwen2.5:3b-instruct"

    # 3B model is now ACTIVE
    meta_3b = model_registry.get("qwen2.5:3b-instruct", "ollama")
    assert meta_3b is not None
    assert meta_3b.is_active is True
    assert meta_3b.lifecycle_state == ModelLifecycleState.ACTIVE

    # 7B model is now INACTIVE
    meta_7b = model_registry.get("qwen2.5:7b-instruct", "ollama")
    assert meta_7b is not None
    assert meta_7b.is_active is False
    assert meta_7b.lifecycle_state == ModelLifecycleState.INACTIVE


def test_switch_to_multimodal_profile(model_registry: ModelRegistry) -> None:
    """Test switching active profile to 'local_multimodal'."""
    switched = model_registry.set_active_profile("local_multimodal")
    assert switched.profile_id == "local_multimodal"
    assert switched.primary_llm == "qwen2.5:7b-instruct"

    meta_gemma = model_registry.get("gemma3:4b", "ollama")
    assert meta_gemma is not None
    assert meta_gemma.is_active is True
    assert meta_gemma.lifecycle_state == ModelLifecycleState.ACTIVE

    meta_7b = model_registry.get("qwen2.5:7b-instruct", "ollama")
    assert meta_7b is not None
    assert meta_7b.is_active is True
    assert meta_7b.lifecycle_state == ModelLifecycleState.ACTIVE


def test_switch_to_unknown_profile_raises(model_registry: ModelRegistry) -> None:
    """Attempting to activate an unknown profile raises ValueError."""
    with pytest.raises(ValueError, match="not found in registry"):
        model_registry.set_active_profile("non_existent_profile")


def test_router_prioritizes_active_models(
    model_registry: ModelRegistry, capability_registry: CapabilityRegistry
) -> None:
    """Verify ModelRouter routes to active model and skips inactive ones."""
    ollama_mock = MagicMock(spec=OllamaProviderAdapter)
    ollama_mock.provider_name = "ollama"

    router = ModelRouter(
        capability_registry=capability_registry,
        model_registry=model_registry,
        provider_adapters={"ollama": ollama_mock},
    )

    # In local_balanced, general_reasoning routes to qwen2.5:7b-instruct
    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Hello")
    meta, adapter, decision = router.route(req)
    assert meta.model_id == "qwen2.5:7b-instruct"
    assert adapter == ollama_mock

    # Switch to local_lightweight
    model_registry.set_active_profile("local_lightweight")
    meta_light, _, _ = router.route(req)
    assert meta_light.model_id == "qwen2.5:3b-instruct"


def test_resource_manager_from_yaml() -> None:
    """Verify ResourceManager loads conservative policy for Apple Silicon M5."""
    rm = ResourceManager.from_yaml("config/resources/resource_policy.yaml")
    assert rm.max_concurrent_requests == 1
    assert rm.max_memory_threshold_mb == 12288
    assert rm.enforce_single_heavy_model is True

    # System memory pressure check does not raise
    rm.check_system_memory_pressure()

    metrics = rm.get_metrics()
    assert "system_total_ram_mb" in metrics
    assert "system_available_ram_mb" in metrics
    assert "max_concurrent_requests" in metrics


def test_pipeline_api_service_profile_lifecycle() -> None:
    """Test PipelineAPIService list_models and switch_model_profile integration."""
    cap_reg = CapabilityRegistry()
    cap_reg.load_from_yaml("config/models/registry.yaml")
    model_reg = ModelRegistry()
    model_reg.load_from_yaml("config/models/registry.yaml")

    mock_ollama = MagicMock(spec=OllamaProviderAdapter)
    mock_ollama.provider_name = "ollama"
    mock_ollama.list_running_models.return_value = [{"model": "qwen2.5:7b-instruct"}]
    mock_ollama.unload_model.return_value = True

    gateway = ModelGateway(
        capability_registry=cap_reg,
        model_registry=model_reg,
        provider_adapters={"ollama": mock_ollama},
    )

    service = PipelineAPIService(model_gateway=gateway)

    # 1. list_models returns active profile, loaded state
    resp = service.list_models()
    assert resp.active_profile == "local_balanced"
    assert resp.primary_llm == "qwen2.5:7b-instruct"
    assert "local_lightweight" in resp.available_profiles

    # Check 7b shows LOADED since mock_ollama reported it running
    meta_7b_item = next(m for m in resp.models if m.model_id == "qwen2.5:7b-instruct")
    assert meta_7b_item.lifecycle_state == ModelLifecycleState.LOADED.value

    # Check 3b shows INACTIVE
    meta_3b_item = next(m for m in resp.models if m.model_id == "qwen2.5:3b-instruct")
    assert meta_3b_item.lifecycle_state == ModelLifecycleState.INACTIVE.value

    # 2. switch_model_profile to local_lightweight
    switch_res = service.switch_model_profile(
        SwitchModelProfileRequest(profile_id="local_lightweight")
    )
    assert switch_res.success is True
    assert switch_res.active_profile == "local_lightweight"
    assert switch_res.primary_llm == "qwen2.5:3b-instruct"
    assert "qwen2.5:3b-instruct" in switch_res.active_models
    assert "qwen2.5:7b-instruct" in switch_res.inactive_models

    # Verify mock_ollama.unload_model was invoked for inactive models
    mock_ollama.unload_model.assert_any_call("qwen2.5:7b-instruct")
