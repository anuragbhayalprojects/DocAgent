"""Domain Models for the DocAgent Declarative Skill Engine (Milestone 2F.2).

Defines schema-validated, versioned declarative skill models, execution plans,
and structured execution results conforming to Milestone 2F.2 requirements.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.models import FrozenDict

SKILL_ID_REGEX = re.compile(r"^[a-zA-Z0-9_.-]+$")
STEP_ID_REGEX = re.compile(r"^[a-zA-Z0-9_.-]+$")
SEMVER_REGEX = re.compile(r"^\d+\.\d+\.\d+")

ALLOWED_INPUT_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object"})


class StepExecutionStatus(StrEnum):
    """Runtime execution status of an individual skill step."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class SkillExecutionStatus(StrEnum):
    """Overall status of a skill workflow execution."""

    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SkillInputDefinition(BaseModel):
    """Declarative specification of a single input required or accepted by a skill."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: str = Field(description="Data type: string, integer, number, boolean, array, object")
    required: bool = Field(
        default=True, description="Whether this input must be provided by caller"
    )
    default: Any | None = Field(default=None, description="Default value if input is omitted")
    description: str = Field(default="", description="Functional purpose of input")
    enum: tuple[Any, ...] = Field(default_factory=tuple, description="Allowed values constraint")

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        lowered = v.lower()
        if lowered not in ALLOWED_INPUT_TYPES:
            raise ValueError(
                f"Invalid input type '{v}'. Allowed types: {sorted(ALLOWED_INPUT_TYPES)}"
            )
        return lowered

    @field_validator("enum", mode="after")
    @classmethod
    def freeze_enum(cls, v: Any) -> Any:
        if isinstance(v, (list, tuple, set)):
            return tuple(v)
        return v


class SkillApplicability(BaseModel):
    """Domain and format metadata indicating when a skill is suitable."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domains: tuple[str, ...] = Field(
        default_factory=tuple, description="Document domains, e.g. ('financial', 'legal')"
    )
    document_formats: tuple[str, ...] = Field(
        default_factory=tuple, description="Supported file formats/extensions, e.g. ('pdf', 'xlsx')"
    )
    document_types: tuple[str, ...] = Field(
        default_factory=tuple, description="Classification types, e.g. ('annual_report', '10-k')"
    )

    @field_validator("domains", "document_formats", "document_types", mode="after")
    @classmethod
    def freeze_sequences(cls, v: Any) -> Any:
        if isinstance(v, (list, tuple, set)):
            return tuple(str(x) for x in v)
        return v


class SkillStep(BaseModel):
    """Declarative definition of a single step within a skill procedure."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_id: str = Field(description="Unique identifier for step within skill")
    capability_id: str = Field(
        description="Target registered capability ID (tool, pipeline, recipe, model)"
    )
    name: str = Field(default="", description="Human-readable step name")
    description: str = Field(default="", description="Step purpose summary")
    depends_on: tuple[str, ...] = Field(
        default_factory=tuple, description="Step IDs that must complete before this step"
    )
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Parameter mapping or static arguments"
    )
    optional: bool = Field(
        default=False, description="If True, failure does not stop the skill execution"
    )
    timeout_seconds: float | None = Field(
        default=None, ge=1.0, le=600.0, description="Step execution timeout in seconds"
    )
    max_retries: int = Field(
        default=0, ge=0, le=5, description="Maximum retry attempts on retryable failure"
    )

    @field_validator("step_id")
    @classmethod
    def validate_step_id(cls, v: str) -> str:
        trimmed = v.strip()
        if not STEP_ID_REGEX.match(trimmed):
            raise ValueError(f"Invalid step_id '{v}'. Must match pattern '^[a-zA-Z0-9_.-]+$'")
        return trimmed

    @field_validator("depends_on", mode="after")
    @classmethod
    def freeze_depends(cls, v: Any) -> Any:
        if isinstance(v, (list, tuple, set)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("parameters", mode="after")
    @classmethod
    def freeze_params(cls, v: Any) -> Any:
        if isinstance(v, dict) and not isinstance(v, FrozenDict):
            return FrozenDict(v)
        return v


class SkillOutputDefinition(BaseModel):
    """Specification of an exported output artifact from a skill."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str = Field(description="Expression referencing output (e.g. '${steps.report.output}')")
    description: str = Field(default="", description="Description of exported output deliverable")


class SkillDefinition(BaseModel):
    """Canonical declarative specification of a reusable skill procedure.

    Conforms to Milestone 2F.2 schema requirements, strictly forbidding unknown fields
    and arbitrary dynamic code execution.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str = Field(
        description="Unique identifier for skill, e.g. 'financial_document_analysis'"
    )
    name: str = Field(description="Human-readable skill name")
    version: str = Field(default="1.0.0", description="Semantic version string (e.g. '1.0.0')")
    schema_version: str = Field(default="1.0.0", description="Skill schema version")
    description: str = Field(description="Comprehensive summary of skill functionality")
    status: str = Field(
        default="active", description="Lifecycle status: 'draft', 'active', 'deprecated'"
    )
    autonomy_level: AutonomyLevel = Field(
        default=AutonomyLevel.LEVEL_1,
        description="Declared minimum autonomy level required to execute skill",
    )
    applicability: SkillApplicability = Field(default_factory=SkillApplicability)
    inputs: dict[str, SkillInputDefinition] = Field(default_factory=dict)
    steps: tuple[SkillStep, ...] = Field(default_factory=tuple)
    outputs: dict[str, SkillOutputDefinition] = Field(default_factory=dict)
    verification_requirements: tuple[str, ...] = Field(
        default_factory=tuple, description="Verification criteria for output deliverable grounding"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = Field(default=True)

    @field_validator("autonomy_level", mode="before")
    @classmethod
    def parse_autonomy_level(cls, v: Any) -> Any:
        if isinstance(v, str):
            normalized = v.strip().lower()
            if normalized in ("1", "level_1", "level 1", "level1"):
                return AutonomyLevel.LEVEL_1
            if normalized in ("2", "level_2", "level 2", "level2"):
                return AutonomyLevel.LEVEL_2
            if normalized in ("3", "level_3", "level 3", "level3"):
                return AutonomyLevel.LEVEL_3
            try:
                return AutonomyLevel[v.upper()]
            except KeyError:
                pass
        elif isinstance(v, int):
            return AutonomyLevel(v)
        return v

    @field_validator("skill_id")
    @classmethod
    def validate_skill_id(cls, v: str) -> str:
        trimmed = v.strip()
        if not SKILL_ID_REGEX.match(trimmed):
            raise ValueError(f"Invalid skill_id '{v}'. Must match pattern '^[a-zA-Z0-9_.-]+$'")
        return trimmed

    @field_validator("version", "schema_version")
    @classmethod
    def validate_version(cls, v: str) -> str:
        trimmed = v.strip()
        if not SEMVER_REGEX.match(trimmed):
            raise ValueError(f"Invalid version string '{v}'. Must follow SemVer (e.g. '1.0.0')")
        return trimmed

    @field_validator("steps", "verification_requirements", mode="after")
    @classmethod
    def freeze_sequences(cls, v: Any) -> Any:
        if isinstance(v, (list, tuple, set)):
            return tuple(v)
        return v

    @field_validator("inputs", "outputs", "metadata", mode="after")
    @classmethod
    def freeze_mappings(cls, v: Any) -> Any:
        if isinstance(v, dict) and not isinstance(v, FrozenDict):
            return FrozenDict(v)
        return v


class SkillExecutionPlan(BaseModel):
    """Static pre-flight execution plan produced by dry_run and validator."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str
    version: str
    ordered_step_ids: tuple[str, ...]
    ordered_steps: tuple[SkillStep, ...]
    dependency_graph: dict[str, list[str]]
    resolved_inputs: dict[str, Any]
    bound_parameters: dict[str, dict[str, Any]]
    required_capabilities: tuple[str, ...]
    required_permissions: tuple[str, ...]
    autonomy_level: AutonomyLevel
    potential_approval_required: bool
    estimated_timeout_seconds: float
    warnings: tuple[str, ...] = Field(default_factory=tuple)
    errors: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("autonomy_level", mode="before")
    @classmethod
    def parse_autonomy_level(cls, v: Any) -> Any:
        if isinstance(v, str):
            normalized = v.strip().lower()
            if normalized in ("1", "level_1", "level 1", "level1"):
                return AutonomyLevel.LEVEL_1
            if normalized in ("2", "level_2", "level 2", "level2"):
                return AutonomyLevel.LEVEL_2
            if normalized in ("3", "level_3", "level 3", "level3"):
                return AutonomyLevel.LEVEL_3
            try:
                return AutonomyLevel[v.upper()]
            except KeyError:
                pass
        elif isinstance(v, int):
            return AutonomyLevel(v)
        return v


class StepExecutionResult(BaseModel):
    """Runtime result of executing a single step."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    step_id: str
    capability_id: str
    status: StepExecutionStatus
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: float = 0.0
    output: Any | None = None
    error: str | None = None
    retry_count: int = 0
    permission_decision: str | None = None
    executed: bool = False


class SkillExecutionResult(BaseModel):
    """Consolidated outcome of an end-to-end skill execution."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    execution_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    skill_id: str
    version: str
    task_id: str
    status: SkillExecutionStatus
    step_results: dict[str, StepExecutionResult] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    errors: tuple[str, ...] = Field(default_factory=tuple)
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: float = 0.0
