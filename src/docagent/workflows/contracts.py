"""
Workflow Domain Models, Policies, and Declarative Schema Contracts for DocAgent (Phase 2A).

Follows strict Pydantic typing (ConfigDict(extra="forbid")) and architectural principles:
- Declarative, versioned workflow definitions.
- Explicit step inputs, outputs, and dependencies.
- Strict policy enforcement (timeout, retry, failure, execution).
- Immutable configuration hashes for reproducibility and provenance.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StepHandler(Protocol):
    """Protocol for a registered workflow step execution handler."""

    def __call__(
        self,
        inputs: dict[str, Any],
        context: Any,
    ) -> dict[str, Any]:
        """Execute step logic with validated inputs and cumulative execution context."""
        ...


class StepRegistration(BaseModel):
    """Metadata and execution contract for an approved step implementation."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    step_type: str = Field(..., min_length=1, description="Registered unique step type identifier")
    version: str = Field(default="1.0.0", description="Semantic version of the step handler")
    description: str = Field(default="", description="Detailed handler documentation")
    capability: CapabilityClassification = Field(..., description="Functional capability classification")
    side_effect: SideEffectClassification = Field(..., description="Side-effect classification")
    idempotent: bool = Field(default=True, description="Whether executing multiple times with same inputs yields same result")
    retry_safe: bool = Field(default=True, description="Whether the step is safe to automatically retry on failure")
    default_timeout_seconds: float = Field(default=60.0, gt=0.0, description="Default execution timeout")
    input_schema: dict[str, Any] = Field(default_factory=dict, description="JSON Schema or specification of accepted inputs")
    output_schema: dict[str, Any] = Field(default_factory=dict, description="JSON Schema or specification of emitted outputs")
    handler: Any = Field(..., description="Callable executing the step contract")


class WorkflowStatus(StrEnum):
    """Lifecycle status states for a compiled and executing workflow."""

    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    PAUSED = "PAUSED"


class WorkflowStepStatus(StrEnum):
    """Execution status states for an individual workflow step."""

    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RETRYING = "RETRYING"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class FailureAction(StrEnum):
    """Action to take when a step execution fails."""

    FAIL_WORKFLOW = "FAIL_WORKFLOW"
    CONTINUE = "CONTINUE"
    RETRY = "RETRY"
    SKIP_DEPENDENTS = "SKIP_DEPENDENTS"


class SideEffectClassification(StrEnum):
    """Side effect classification for step idempotency and governance."""

    READ_ONLY = "READ_ONLY"
    IDEMPOTENT_WRITE = "IDEMPOTENT_WRITE"
    STATEFUL_WRITE = "STATEFUL_WRITE"


class CapabilityClassification(StrEnum):
    """Functional capability category of a step implementation."""

    INSPECTION = "INSPECTION"
    VALIDATION = "VALIDATION"
    TRANSFORMATION = "TRANSFORMATION"
    RECONSTRUCTION = "RECONSTRUCTION"
    EXPORT = "EXPORT"
    REASONING = "REASONING"


# Valid state transitions for workflow lifecycle
VALID_WORKFLOW_TRANSITIONS: dict[WorkflowStatus, set[WorkflowStatus]] = {
    WorkflowStatus.CREATED: {WorkflowStatus.VALIDATING, WorkflowStatus.CANCELLED},
    WorkflowStatus.VALIDATING: {WorkflowStatus.READY, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED},
    WorkflowStatus.READY: {WorkflowStatus.RUNNING, WorkflowStatus.PAUSED, WorkflowStatus.CANCELLED},
    WorkflowStatus.RUNNING: {
        WorkflowStatus.COMPLETED,
        WorkflowStatus.FAILED,
        WorkflowStatus.PAUSED,
        WorkflowStatus.CANCELLED,
    },
    WorkflowStatus.PAUSED: {WorkflowStatus.RUNNING, WorkflowStatus.CANCELLED},
    WorkflowStatus.COMPLETED: set(),
    WorkflowStatus.FAILED: set(),
    WorkflowStatus.CANCELLED: set(),
}

# Valid step state transitions
VALID_WORKFLOW_STEP_TRANSITIONS: dict[WorkflowStepStatus, set[WorkflowStepStatus]] = {
    WorkflowStepStatus.PENDING: {WorkflowStepStatus.READY, WorkflowStepStatus.SKIPPED, WorkflowStepStatus.CANCELLED},
    WorkflowStepStatus.READY: {WorkflowStepStatus.RUNNING, WorkflowStepStatus.SKIPPED, WorkflowStepStatus.CANCELLED},
    WorkflowStepStatus.RUNNING: {
        WorkflowStepStatus.COMPLETED,
        WorkflowStepStatus.FAILED,
        WorkflowStepStatus.RETRYING,
        WorkflowStepStatus.CANCELLED,
    },
    WorkflowStepStatus.RETRYING: {WorkflowStepStatus.RUNNING, WorkflowStepStatus.FAILED, WorkflowStepStatus.CANCELLED},
    WorkflowStepStatus.FAILED: {WorkflowStepStatus.RETRYING, WorkflowStepStatus.SKIPPED, WorkflowStepStatus.CANCELLED},
    WorkflowStepStatus.COMPLETED: set(),
    WorkflowStepStatus.SKIPPED: set(),
    WorkflowStepStatus.CANCELLED: set(),
}


class RetryPolicy(BaseModel):
    """Configuration for automatic step execution retries."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_retries: int = Field(default=2, ge=0, description="Maximum retry attempts on retryable failure")
    backoff_factor: float = Field(default=2.0, ge=1.0, description="Multiplier for exponential backoff")
    initial_delay_seconds: float = Field(default=1.0, ge=0.0, description="Initial delay before first retry")
    max_delay_seconds: float = Field(default=30.0, ge=0.0, description="Upper bound for backoff delay")


class TimeoutPolicy(BaseModel):
    """Configuration for step and workflow execution deadlines."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_timeout_seconds: float = Field(default=60.0, gt=0.0, description="Maximum execution seconds per step")
    workflow_timeout_seconds: float = Field(
        default=3600.0, gt=0.0, description="Maximum end-to-end execution seconds for workflow"
    )


class FailurePolicy(BaseModel):
    """Policy for workflow failure propagation and tolerance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    default_action: FailureAction = Field(
        default=FailureAction.FAIL_WORKFLOW, description="Default action when an unhandled step failure occurs"
    )
    allow_partial_completion: bool = Field(
        default=False, description="Whether workflow can succeed if optional steps fail"
    )


class ExecutionPolicy(BaseModel):
    """Comprehensive governance policy for workflow execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    failure_policy: FailurePolicy = Field(default_factory=FailurePolicy)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    timeout_policy: TimeoutPolicy = Field(default_factory=TimeoutPolicy)
    max_concurrency: int = Field(
        default=1, ge=1, le=8, description="Maximum concurrent step executions (sequential default=1)"
    )


STEP_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]+$")


class StepDefinition(BaseModel):
    """Declarative specification of an individual workflow step."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_id: str = Field(..., min_length=1, max_length=64, description="Unique identifier for the step")
    step_type: str = Field(..., min_length=1, description="Registered step capability/tool identifier")
    name: str = Field(default="", description="Human-readable step name")
    description: str = Field(default="", description="Detailed step documentation")
    inputs: dict[str, Any] = Field(default_factory=dict, description="Input parameters and mapping expressions")
    outputs: dict[str, Any] = Field(default_factory=dict, description="Expected output key mappings")
    dependencies: list[str] = Field(default_factory=list, description="List of prerequisite step IDs")
    retry_policy: RetryPolicy | None = Field(default=None, description="Step-specific retry override")
    timeout_seconds: float | None = Field(default=None, gt=0.0, description="Step-specific timeout override")
    on_failure: FailureAction = Field(
        default=FailureAction.FAIL_WORKFLOW, description="Action to take if step fails"
    )
    condition: str | None = Field(
        default=None, description="Optional declarative boolean condition expression for execution"
    )

    @field_validator("step_id")
    @classmethod
    def validate_step_id(cls, v: str) -> str:
        if not STEP_ID_REGEX.match(v):
            raise ValueError(f"Step ID '{v}' contains invalid characters (must match alphanumeric, _, -)")
        return v


class WorkflowDefinition(BaseModel):
    """Declarative, versioned workflow schema for DocAgent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str = Field(..., min_length=1, max_length=64, description="Unique workflow identifier")
    name: str = Field(..., min_length=1, description="Human-readable workflow name")
    description: str = Field(default="", description="Comprehensive workflow description")
    version: str = Field(default="1.0.0", description="Semantic version of the workflow definition")
    input_schema: dict[str, Any] = Field(default_factory=dict, description="JSON Schema for workflow inputs")
    output_schema: dict[str, Any] = Field(default_factory=dict, description="JSON Schema for workflow outputs")
    config: dict[str, Any] = Field(default_factory=dict, description="Workflow-level static configuration")
    steps: list[StepDefinition] = Field(default_factory=list, description="Ordered step definitions")
    execution_policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    metadata: dict[str, Any] = Field(default_factory=dict, description="Arbitrary provenance and author metadata")

    @field_validator("workflow_id")
    @classmethod
    def validate_workflow_id(cls, v: str) -> str:
        if not STEP_ID_REGEX.match(v):
            raise ValueError(f"Workflow ID '{v}' contains invalid characters (must match alphanumeric, _, -)")
        return v

    def compute_hash(self) -> str:
        """Compute deterministic SHA-256 content hash of the workflow definition."""
        serialized = self.model_dump_json(exclude={"metadata"})
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
