"""DocAgent Model Gateway Models.

Common request and response contracts, token usage, and routing metadata
for provider-independent model execution.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.models.capabilities.models import ModelCapability


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class ModelMessage(BaseModel):
    """A single chat message in a conversation sequence."""

    role: str = Field(description="Role identifier: system, user, assistant")
    content: str = Field(description="Message text content")
    name: str | None = Field(default=None, description="Optional name of author or tool")


class TokenUsage(BaseModel):
    """Token consumption accounting for request and response."""

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class RoutingDecision(BaseModel):
    """Operational explainability metadata recording why a model was chosen."""

    selected_model_id: str
    selected_provider: str
    capability_matched: ModelCapability
    reason: str
    fallback_occurred: bool = False
    fallback_reason: str | None = None
    alternatives_considered: list[str] = Field(default_factory=list)


class ModelRequest(BaseModel):
    """Provider-independent model invocation request."""

    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    capability: ModelCapability | str = Field(
        description="Requested capability (e.g. general_reasoning, structured_extraction)"
    )
    prompt: str = Field(default="", description="Main user prompt or query")
    system_prompt: str | None = Field(default=None, description="Optional system instruction")
    messages: list[ModelMessage] = Field(
        default_factory=list, description="Optional structured message list"
    )
    response_schema: type[BaseModel] | None = Field(
        default=None, description="Optional Pydantic model class for structured output"
    )
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1)
    stop_sequences: list[str] = Field(default_factory=list)
    timeout_seconds: float | None = Field(default=None, ge=1.0)
    max_retries: int = Field(default=2, ge=0, le=5)
    preferred_provider: str | None = Field(default=None)
    preferred_model: str | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(arbitrary_types_allowed=True)


class ModelResponse(BaseModel):
    """Provider-independent model invocation response."""

    response_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str
    model_id: str
    provider: str
    content: str = Field(description="Raw generated response string")
    structured_data: Any | None = Field(
        default=None, description="Parsed & validated Pydantic model or structured data"
    )
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = Field(default=0.0, ge=0.0)
    finish_reason: str = Field(default="stop")
    timestamp: datetime = Field(default_factory=utc_now)
    routing_decision: RoutingDecision | None = Field(default=None)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(arbitrary_types_allowed=True)
