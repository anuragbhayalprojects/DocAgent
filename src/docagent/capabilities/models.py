"""Domain Models and Standardized Contracts for the DocAgent Capability Catalog."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from docagent.agent_governance.autonomy import AutonomyLevel

CAPABILITY_ID_REGEX = re.compile(r"^[a-zA-Z0-9_.:-]+$")
SEMVER_REGEX = re.compile(r"^\d+\.\d+\.\d+")


class CapabilityCategory(StrEnum):
    """Functional classification taxonomy for registered capabilities."""

    DOCUMENT_TOOL = "document_tool"
    DOCUMENT_PIPELINE = "document_pipeline"
    TASK_RECIPE = "task_recipe"
    MODEL = "model"
    SKILL = "skill"


class CapabilityDescriptor(BaseModel):
    """Standardized, versioned capability descriptor adhering to Milestone 2F.1.

    Provides a clean, declarative discovery contract without leaking internal execution details
    or holding arbitrary Python object instances.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    capability_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Unique identifier for the capability (e.g. 'extract_table_data')",
    )
    name: str = Field(..., min_length=1, max_length=128, description="Human-readable name")
    version: str = Field(default="1.0.0", description="Semantic version string (e.g. '1.0.0')")
    category: CapabilityCategory = Field(
        ..., description="Taxonomy category (tool, pipeline, recipe, model, skill)"
    )
    description: str = Field(..., min_length=1, description="Concise functional summary")
    purpose: str = Field(default="", description="Target objective or problem solved")
    applicability: list[str] = Field(
        default_factory=list,
        description="Applicable document domains (e.g. ['financial', 'legal', 'general'])",
    )
    input_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema specifying input parameter requirements and types",
    )
    output_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema specifying expected return structure and fields",
    )
    prerequisites: list[str] = Field(
        default_factory=list,
        description="Prerequisite conditions required before execution",
    )
    dependencies: list[str] = Field(
        default_factory=list,
        description="IDs of prerequisite capabilities or tools",
    )
    supported_formats: list[str] = Field(
        default_factory=list,
        description="Supported MIME types or file extensions (e.g. ['pdf', 'application/pdf'])",
    )
    supported_document_types: list[str] = Field(
        default_factory=list,
        description="Supported document classification types (e.g. ['invoice', '10-k'])",
    )
    required_permissions: list[str] = Field(
        default_factory=list,
        description="Permission identifiers required by PermissionBroker",
    )
    autonomy_level: AutonomyLevel = Field(
        default=AutonomyLevel.LEVEL_1,
        description="Authoritative autonomy tier: LEVEL_1, LEVEL_2, or LEVEL_3",
    )
    resource_requirements: dict[str, Any] = Field(
        default_factory=dict,
        description="Execution profile (e.g. max_memory_mb, timeout_seconds, concurrency)",
    )
    expected_outputs: list[str] = Field(
        default_factory=list,
        description="Key output artifacts or data structures produced",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="Known boundary conditions, exclusions, or unhandled edge cases",
    )
    failure_modes: list[str] = Field(
        default_factory=list,
        description="Common error scenarios and degradation behaviors",
    )
    verification_requirements: list[str] = Field(
        default_factory=list,
        description="Evidence validation rules needed to ground outputs",
    )
    implementation_reference: str = Field(
        default="",
        description="Reference to underlying implementation class or config path",
    )
    enabled: bool = Field(default=True, description="Whether capability is currently active")
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Supplementary structured metadata (must be JSON-serializable)",
    )

    @field_validator("capability_id")
    @classmethod
    def validate_capability_id(cls, v: str) -> str:
        trimmed = v.strip()
        if not CAPABILITY_ID_REGEX.match(trimmed):
            raise ValueError(
                f"Capability ID '{v}' contains invalid characters. "
                f"Must match {CAPABILITY_ID_REGEX.pattern}"
            )
        return trimmed

    @field_validator("version")
    @classmethod
    def validate_version(cls, v: str) -> str:
        trimmed = v.strip()
        if not SEMVER_REGEX.match(trimmed):
            raise ValueError(f"Version '{v}' must begin with semver digits (e.g. '1.0.0')")
        return trimmed

    @field_validator("implementation_reference")
    @classmethod
    def validate_implementation_reference(cls, v: str) -> str:
        trimmed = v.strip()
        if not trimmed:
            return ""
        if ".." in trimmed or trimmed.startswith(("/", "\\")):
            raise ValueError(
                f"Security violation: implementation reference '{v}' contains "
                f"directory traversal or absolute path"
            )
        lowered = trimmed.lower()
        prohibited = ["os.system", "subprocess", "eval", "exec", "__import__", "shutil"]
        if any(p in lowered for p in prohibited):
            raise ValueError(
                f"Security violation: implementation reference '{v}' "
                f"references prohibited execution module"
            )
        if not re.match(r"^[a-zA-Z0-9_./-]+$", trimmed):
            raise ValueError(f"Implementation reference '{v}' contains invalid characters")
        return trimmed

    @field_validator("metadata")
    @classmethod
    def validate_metadata_security(cls, v: dict[str, Any]) -> dict[str, Any]:
        """Verify metadata contains no dangerous executable strings or arbitrary code."""
        dangerous_patterns = [
            "<script",
            "os.system",
            "subprocess.popen",
            "__import__",
            "eval(",
            "exec(",
        ]
        for _key, val in v.items():
            val_str = str(val).lower()
            for pattern in dangerous_patterns:
                if pattern in val_str:
                    raise ValueError(
                        f"Security violation: metadata contains prohibited pattern '{pattern}'"
                    )
        return v


class CapabilityCandidate(BaseModel):
    """Concise representation of a candidate capability returned in Stage A Coarse Discovery.

    Keeps token footprint minimal (typically <= 150 tokens) for local LLM planning.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    capability_id: str
    name: str
    version: str
    category: CapabilityCategory
    description: str
    autonomy_level: AutonomyLevel
    supported_formats: list[str]
    suitability_reason: str
    is_match: bool = True
    relevance_score: float = Field(default=1.0, ge=0.0, le=1.0)


class CapabilityQuery(BaseModel):
    """Query specification for discovering capabilities in Stage A."""

    model_config = ConfigDict(extra="forbid")

    objective: str | None = None
    category: CapabilityCategory | str | None = None
    domain: str | None = None
    format: str | None = None
    document_type: str | None = None
    operations: list[str] = Field(default_factory=list)
    max_autonomy_level: AutonomyLevel = Field(default=AutonomyLevel.LEVEL_2)
    only_enabled: bool = True
    max_candidates: int | None = Field(
        default=None, ge=1, description="Maximum number of candidate summaries to return"
    )
    token_budget: int | None = Field(
        default=None,
        ge=50,
        description="Maximum estimated token budget for all returned candidates",
    )


class ParameterBindingResult(BaseModel):
    """Result of Stage C Parameter Binding and schema validation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    capability_id: str
    is_valid: bool
    bound_parameters: dict[str, Any] = Field(default_factory=dict)
    validation_errors: list[str] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)
    unknown_parameters: list[str] = Field(default_factory=list)
