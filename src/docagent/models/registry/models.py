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


class ModelLifecycleState(StrEnum):
    """Detailed lifecycle state distinguishing availability, activation, and memory loading."""

    INSTALLED = "INSTALLED"
    AVAILABLE = "AVAILABLE"
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    LOADED = "LOADED"
    EXECUTING = "EXECUTING"
    UNAVAILABLE = "UNAVAILABLE"


class ModelInstallationStatus(StrEnum):
    """Whether model weights and assets exist locally on disk."""

    INSTALLED = "INSTALLED"
    NOT_INSTALLED = "NOT_INSTALLED"


class ModelCompatibilityStatus(StrEnum):
    """Compatibility of the model with the current runtime engine and hardware."""

    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    NOT_VERIFIED = "NOT_VERIFIED"


class ModelActivationStatus(StrEnum):
    """Whether model is active/enabled in the current profile."""

    ENABLED = "ENABLED"
    DISABLED = "DISABLED"


class ModelRuntimeStatus(StrEnum):
    """Memory residency in Apple Silicon unified memory / Ollama VRAM."""

    LOADED = "LOADED"
    UNLOADED = "UNLOADED"
    UNKNOWN = "UNKNOWN"


class ModelExecutionStatus(StrEnum):
    """Current computational execution state."""

    IDLE = "IDLE"
    EXECUTING = "EXECUTING"


class CapabilityValidationStatus(StrEnum):
    """Validation confidence level for a specific capability.

    Three non-overlapping operational validation levels:
    - SMOKE_TESTED: Single successful representative execution demonstrating technical connectivity
      and functional invocation without runtime failure.
    - BENCHMARKED: Evaluated against a defined test dataset with documented expected ground truth
      and scoring metrics (field-level precision/recall, exact match, hallucination check, latency).
    - PRODUCTION_APPROVED: Meets documented acceptance thresholds on a sufficiently representative
      and independently verified dataset, approved for production routing.

    Pre-validation & structural statuses:
    - NOT_VERIFIED: Declared capability not yet validated.
    - SUPPORTED: Viable on runtime architecture but not yet empirically benchmarked.
    - UNSUPPORTED: Capability incompatible with model architecture.
    """

    NOT_VERIFIED = "NOT_VERIFIED"
    SUPPORTED = "SUPPORTED"
    SMOKE_TESTED = "SMOKE_TESTED"
    BENCHMARKED = "BENCHMARKED"
    PRODUCTION_APPROVED = "PRODUCTION_APPROVED"
    UNSUPPORTED = "UNSUPPORTED"
    TESTED = "SMOKE_TESTED"  # Backward-compatibility alias


class ModelProfile(BaseModel):
    """Configuration-driven AI model activation profile."""

    profile_id: str
    name: str
    description: str = ""
    primary_llm: str
    active_models: list[str] = Field(default_factory=list)
    inactive_models: list[str] = Field(default_factory=list)
    active_processors: list[str] = Field(default_factory=list)
    inactive_processors: list[str] = Field(default_factory=list)
    max_concurrent_inferences: int = Field(default=1, ge=1, le=8)
    idle_unload_timeout_seconds: int = Field(default=300, ge=0)
    keep_alive: str = Field(default="5m")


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
    installation_status: ModelInstallationStatus = Field(
        default=ModelInstallationStatus.INSTALLED,
        description="Physical presence on local disk: INSTALLED vs NOT_INSTALLED",
    )
    compatibility_status: ModelCompatibilityStatus = Field(
        default=ModelCompatibilityStatus.SUPPORTED,
        description="Runtime compatibility: SUPPORTED, UNSUPPORTED, NOT_VERIFIED",
    )
    activation_status: ModelActivationStatus = Field(
        default=ModelActivationStatus.ENABLED,
        description="Profile activation status: ENABLED vs DISABLED",
    )
    runtime_status: ModelRuntimeStatus = Field(
        default=ModelRuntimeStatus.UNLOADED,
        description="Memory residency: LOADED, UNLOADED, UNKNOWN",
    )
    execution_status: ModelExecutionStatus = Field(
        default=ModelExecutionStatus.IDLE,
        description="Compute state: IDLE vs EXECUTING",
    )
    is_active: bool = Field(
        default=True, description="Whether model is active in the current profile"
    )
    lifecycle_state: ModelLifecycleState = Field(
        default=ModelLifecycleState.AVAILABLE,
        description="Detailed lifecycle state: INSTALLED, AVAILABLE, ACTIVE, INACTIVE, LOADED, EXECUTING",
    )
    capability_evaluations: dict[str, str] = Field(
        default_factory=dict,
        description="Validation status per capability: SUPPORTED, TESTED, PRODUCTION_APPROVED",
    )
    aliases: list[str] = Field(
        default_factory=list, description="Registered aliases resolving to this model"
    )
    execution_limits: ModelExecutionLimits = Field(default_factory=ModelExecutionLimits)
    priority_rank: int = Field(
        default=100, ge=1, description="Priority rank for routing (lower is higher priority)"
    )
    description: str = Field(default="")
    metadata: dict[str, Any] = Field(default_factory=dict)
