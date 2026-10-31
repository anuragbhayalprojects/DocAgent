"""DocAgent Capability Models.

Defines independent, extensible capability specifications and requirement models
for capability-aware model selection.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ModelCapability(StrEnum):
    """Authoritative capability categories recognized by DocAgent."""

    GENERAL_REASONING = "general_reasoning"
    CLASSIFICATION = "classification"
    SUMMARISATION = "summarisation"
    STRUCTURED_EXTRACTION = "structured_extraction"
    QUESTION_ANSWERING = "question_answering"
    TEXT_GENERATION = "text_generation"
    CODE_GENERATION = "code_generation"
    VISION = "vision"
    EMBEDDINGS = "embeddings"

    # Alias / backward-compatible canonical mappings
    REASONING_GENERAL = "general_reasoning"
    FAST_EXTRACTION = "structured_extraction"
    VISION_LAYOUT = "vision"

    @classmethod
    def from_str(cls, value: str) -> ModelCapability:
        """Parse capability string with alias tolerance."""
        normalized = value.strip().lower()
        if normalized in {"reasoning_general", "general_reasoning", "reasoning"}:
            return cls.GENERAL_REASONING
        if normalized in {"fast_extraction", "structured_extraction", "extraction"}:
            return cls.STRUCTURED_EXTRACTION
        if normalized in {"vision_layout", "vision", "vision_understanding"}:
            return cls.VISION
        for member in cls:
            if member.value == normalized:
                return member
        # Fallback to general reasoning if unrecognized but loggable
        raise ValueError(f"Unrecognized capability: '{value}'")


class PreferredModelSpec(BaseModel):
    """Specification of a preferred model for a capability."""

    provider: str
    model: str
    priority: int = 1


class CapabilitySpec(BaseModel):
    """Specification of a system capability, required features, and preferences."""

    name: str
    capability: ModelCapability
    description: str
    min_context_window: int = 4096
    required_features: list[str] = Field(default_factory=list)
    preferred_models: list[PreferredModelSpec] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CapabilityRequirements(BaseModel):
    """Runtime requirements demanded by a specific invocation or task."""

    capability: ModelCapability
    min_context_window: int = 4096
    requires_structured_output: bool = False
    requires_vision: bool = False
    requires_streaming: bool = False
    max_latency_ms: float | None = None
