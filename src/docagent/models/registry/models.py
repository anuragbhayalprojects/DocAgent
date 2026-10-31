"""DocAgent Model Registry Models.

Defines typed metadata, resource requirements, status, and execution limits
for registered models.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from docagent.models.capabilities.models import ModelCapability


class ModelStatus(StrEnum):
    """Operational status of a registered model."""

    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"
    DEGRADED = "DEGRADED"
    UNKNOWN = "UNKNOWN"


class ResourceRequirements(BaseModel):
    """Resource estimation and device requirements for model execution."""

    estimated_vram_mb: int = Field(default=0, description="Estimated VRAM usage in MB")
    min_ram_mb: int = Field(default=4096, description="Minimum unified/host RAM in MB")
    device: str = Field(default="apple_silicon_gpu", description="Target execution device")


class ModelExecutionLimits(BaseModel):
    """Execution bounds and concurrency controls for a model."""

    max_concurrent_requests: int = Field(default=1, ge=1, le=8)
    default_timeout_seconds: float = Field(default=60.0, ge=1.0)
    max_output_tokens: int = Field(default=4096, ge=128)


class ModelMetadata(BaseModel):
    """Authoritative metadata describing a registered model."""

    model_id: str = Field(description="Unique model identifier (e.g. qwen2.5:7b-instruct-q4_K_M)")
    provider: str = Field(description="Provider name (e.g. ollama, mlx)")
    model_version: str = Field(default="latest", description="Quantization or release version tag")
    is_local: bool = Field(default=True, description="True if executes locally on device")
    capabilities: list[ModelCapability] = Field(
        default_factory=list, description="List of supported capabilities"
    )
    context_window_tokens: int = Field(
        default=8192, ge=512, description="Maximum context window in tokens"
    )
    supports_structured_output: bool = Field(
        default=True, description="Whether JSON schema mode is supported"
    )
    supports_vision: bool = Field(
        default=False, description="Whether image/visual input is supported"
    )
    supports_streaming: bool = Field(
        default=True, description="Whether token streaming is supported"
    )
    resource_requirements: ResourceRequirements = Field(default_factory=ResourceRequirements)
    status: ModelStatus = Field(default=ModelStatus.AVAILABLE)
    execution_limits: ModelExecutionLimits = Field(default_factory=ModelExecutionLimits)
    priority_rank: int = Field(
        default=100, ge=1, description="Priority rank for routing (lower is higher priority)"
    )
    description: str = Field(default="")
    metadata: dict[str, Any] = Field(default_factory=dict)
