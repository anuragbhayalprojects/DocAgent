"""Unit tests for DocAgent Capability Registry and requirements matching."""

from pathlib import Path

import pytest

from docagent.models.capabilities.models import (
    CapabilityRequirements,
    CapabilitySpec,
    ModelCapability,
    PreferredModelSpec,
)
from docagent.models.capabilities.registry import CapabilityRegistry

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def test_capability_enum_aliases() -> None:
    """Verify string parsing and canonical aliases for capabilities."""
    assert ModelCapability.from_str("general_reasoning") == ModelCapability.GENERAL_REASONING
    assert ModelCapability.from_str("reasoning_general") == ModelCapability.GENERAL_REASONING
    assert (
        ModelCapability.from_str("structured_extraction") == ModelCapability.STRUCTURED_EXTRACTION
    )
    assert ModelCapability.from_str("fast_extraction") == ModelCapability.STRUCTURED_EXTRACTION
    assert ModelCapability.from_str("classification") == ModelCapability.CLASSIFICATION
    assert ModelCapability.from_str("summarisation") == ModelCapability.SUMMARISATION
    assert ModelCapability.from_str("question_answering") == ModelCapability.QUESTION_ANSWERING
    assert ModelCapability.from_str("text_generation") == ModelCapability.TEXT_GENERATION
    assert ModelCapability.from_str("code_generation") == ModelCapability.CODE_GENERATION
    assert ModelCapability.from_str("vision") == ModelCapability.VISION
    assert ModelCapability.from_str("vision_layout") == ModelCapability.VISION
    assert ModelCapability.from_str("embeddings") == ModelCapability.EMBEDDINGS

    with pytest.raises(ValueError, match="Unrecognized capability"):
        ModelCapability.from_str("unsupported_telepathy")


def test_capability_registry_registration_and_lookup() -> None:
    """Verify programmatic capability registration, retrieval, and presence checking."""
    reg = CapabilityRegistry()
    assert len(reg.list_capabilities()) == 0

    spec = CapabilitySpec(
        name="custom_extraction",
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        description="Extract structured financial metrics",
        min_context_window=8192,
        required_features=["structured_json"],
        preferred_models=[
            PreferredModelSpec(provider="ollama", model="qwen2.5:7b", priority=1),
        ],
    )
    reg.register(spec)

    assert reg.has_capability(ModelCapability.STRUCTURED_EXTRACTION)
    assert reg.has_capability("structured_extraction")
    assert reg.has_capability("fast_extraction")
    assert not reg.has_capability("unknown_cap")

    retrieved = reg.get("structured_extraction")
    assert retrieved is not None
    assert retrieved.name == "custom_extraction"
    assert retrieved.min_context_window == 8192
    assert len(retrieved.preferred_models) == 1


def test_capability_requirements_satisfaction() -> None:
    """Verify model requirements checking against capability constraints."""
    reg = CapabilityRegistry()

    reqs = CapabilityRequirements(
        capability=ModelCapability.GENERAL_REASONING,
        min_context_window=8192,
        requires_structured_output=True,
        requires_vision=False,
    )

    # 1. Model with insufficient context window
    satisfied, reason = reg.satisfies_requirements(
        requirements=reqs,
        model_context_window=4096,
        supports_structured_output=True,
        supports_vision=False,
    )
    assert not satisfied
    assert "below required minimum" in reason

    # 2. Model lacking structured output support
    satisfied, reason = reg.satisfies_requirements(
        requirements=reqs,
        model_context_window=8192,
        supports_structured_output=False,
        supports_vision=False,
    )
    assert not satisfied
    assert "structured output" in reason

    # 3. Model satisfying all requirements
    satisfied, reason = reg.satisfies_requirements(
        requirements=reqs,
        model_context_window=16384,
        supports_structured_output=True,
        supports_vision=False,
    )
    assert satisfied
    assert "satisfied" in reason.lower()

    # 4. Vision requirement unsatisfied
    vision_reqs = CapabilityRequirements(
        capability=ModelCapability.VISION,
        min_context_window=4096,
        requires_vision=True,
    )
    satisfied, reason = reg.satisfies_requirements(
        requirements=vision_reqs,
        model_context_window=8192,
        supports_structured_output=True,
        supports_vision=False,
    )
    assert not satisfied
    assert "vision" in reason


def test_capability_registry_load_from_yaml() -> None:
    """Verify loading capability registry from config/models/registry.yaml."""
    reg = CapabilityRegistry()
    config_path = PROJECT_ROOT / "config" / "models" / "registry.yaml"
    reg.load_from_yaml(config_path)

    all_caps = reg.list_capabilities()
    assert len(all_caps) >= 8

    # Verify key capabilities
    assert reg.has_capability(ModelCapability.GENERAL_REASONING)
    assert reg.has_capability(ModelCapability.CLASSIFICATION)
    assert reg.has_capability(ModelCapability.SUMMARISATION)
    assert reg.has_capability(ModelCapability.STRUCTURED_EXTRACTION)
    assert reg.has_capability(ModelCapability.QUESTION_ANSWERING)
    assert reg.has_capability(ModelCapability.TEXT_GENERATION)
    assert reg.has_capability(ModelCapability.CODE_GENERATION)
    assert reg.has_capability(ModelCapability.VISION)
    assert reg.has_capability(ModelCapability.EMBEDDINGS)

    # Verify non-existent file handling
    with pytest.raises(FileNotFoundError):
        reg.load_from_yaml("nonexistent/config.yaml")
