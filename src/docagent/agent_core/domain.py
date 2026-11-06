"""Task Domain Models for DocAgent Agent Core.

Defines strongly-typed, validated Pydantic models for the entire task lifecycle,
including objectives, contexts, plans, steps, execution records, results,
checkpoints, events, and state transition validation.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    """Lifecycle status states for an autonomous task."""

    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    PLANNING = "PLANNING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class StepStatus(StrEnum):
    """Execution status states for an individual plan step."""

    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class TaskPriority(StrEnum):
    """Priority level for task scheduling and dispatch."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal task or step state transition is attempted."""

    def __init__(self, from_status: str, to_status: str, entity: str = "Task") -> None:
        super().__init__(f"Invalid {entity} state transition from '{from_status}' to '{to_status}'")
        self.from_status = from_status
        self.to_status = to_status
        self.entity = entity


# Legitimate task state transitions
VALID_TASK_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.CREATED: {TaskStatus.ACCEPTED, TaskStatus.CANCELLED},
    TaskStatus.ACCEPTED: {TaskStatus.PLANNING, TaskStatus.CANCELLED},
    TaskStatus.PLANNING: {TaskStatus.READY, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.READY: {TaskStatus.RUNNING, TaskStatus.PAUSED, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.WAITING_FOR_APPROVAL,
        TaskStatus.PAUSED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.WAITING_FOR_APPROVAL: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.PAUSED: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.FAILED: set(),  # Terminal state (ADR-0016)
    TaskStatus.COMPLETED: set(),  # Terminal state
    TaskStatus.CANCELLED: set(),  # Terminal state
}

# Legitimate step state transitions
VALID_STEP_TRANSITIONS: dict[StepStatus, set[StepStatus]] = {
    StepStatus.PENDING: {StepStatus.READY, StepStatus.SKIPPED, StepStatus.CANCELLED},
    StepStatus.READY: {StepStatus.RUNNING, StepStatus.SKIPPED, StepStatus.CANCELLED},
    StepStatus.RUNNING: {
        StepStatus.COMPLETED,
        StepStatus.FAILED,
        StepStatus.READY,
        StepStatus.SKIPPED,
        StepStatus.CANCELLED,
    },
    StepStatus.FAILED: {StepStatus.READY, StepStatus.RUNNING, StepStatus.CANCELLED},  # Retry
    StepStatus.COMPLETED: set(),  # Terminal
    StepStatus.SKIPPED: set(),  # Terminal
    StepStatus.CANCELLED: set(),  # Terminal
}


def utc_now() -> datetime:
    """Return current UTC timestamp with timezone information."""
    return datetime.now(UTC)


def generate_uuid() -> str:
    """Generate a standard UUID4 string."""
    return str(uuid.uuid4())


class TaskObjective(BaseModel):
    """User-specified objective and completion expectations."""

    model_config = ConfigDict(frozen=True)

    description: str = Field(..., min_length=1, description="Primary task objective description")
    deliverable_format: str | None = Field(default=None, description="Expected deliverable format")
    constraints: list[str] = Field(default_factory=list, description="Execution constraints")
    success_criteria: list[str] = Field(default_factory=list, description="Success criteria")


class TaskContext(BaseModel):
    """Contextual metadata, document references, and session parameters."""

    document_ids: list[str] = Field(default_factory=list, description="Referenced document IDs")
    session_id: str | None = Field(default=None, description="Associated user session ID")
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Arbitrary structured metadata"
    )
    user_preferences: dict[str, Any] = Field(default_factory=dict, description="User preferences")


class TaskError(BaseModel):
    """Structured record of an operational failure or error."""

    error_id: str = Field(default_factory=generate_uuid)
    code: str = Field(..., description="Machine-readable error code")
    message: str = Field(..., description="Human-readable error description")
    details: dict[str, Any] = Field(default_factory=dict, description="Additional context")
    step_id: str | None = Field(default=None, description="Plan step ID where failure occurred")
    retryable: bool = Field(default=False, description="Whether failure is eligible for retry")
    timestamp: datetime = Field(default_factory=utc_now)


class StepExecution(BaseModel):
    """Record of an individual attempt to execute a plan step."""

    execution_id: str = Field(default_factory=generate_uuid)
    step_id: str = Field(..., description="ID of the plan step executed")
    attempt_number: int = Field(default=1, ge=1)
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    status: StepStatus = StepStatus.RUNNING
    output: dict[str, Any] | None = None
    error: TaskError | None = None
    duration_ms: float | None = None


class PlanStep(BaseModel):
    """Individual unit of work in an executable task plan."""

    step_id: str = Field(default_factory=generate_uuid)
    name: str = Field(..., min_length=1, description="Human-readable step name")
    operation: str = Field(..., min_length=1, description="Operation or tool identifier")
    parameters: dict[str, Any] = Field(default_factory=dict, description="Operation parameters")
    dependencies: list[str] = Field(default_factory=list, description="IDs of prerequisite steps")
    expected_output: str | None = Field(
        default=None, description="Expected deliverable description"
    )
    status: StepStatus = Field(default=StepStatus.PENDING)
    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=2, ge=0)
    execution_history: list[StepExecution] = Field(default_factory=list)

    def transition_to(self, new_status: StepStatus) -> None:
        """Validate and transition the step status."""
        if new_status == self.status:
            return
        allowed = VALID_STEP_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(self.status.value, new_status.value, entity="Step")
        self.status = new_status


class TaskPlan(BaseModel):
    """Validated, executable plan generated for a task."""

    plan_id: str = Field(default_factory=generate_uuid)
    task_id: str = Field(..., description="Associated Task ID")
    created_at: datetime = Field(default_factory=utc_now)
    steps: list[PlanStep] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def get_step(self, step_id: str) -> PlanStep | None:
        """Retrieve a plan step by ID."""
        for step in self.steps:
            if step.step_id == step_id:
                return step
        return None


class TaskResult(BaseModel):
    """Final verified outcome and deliverables of a completed task."""

    task_id: str
    status: TaskStatus
    output: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
    artifacts: list[str] = Field(default_factory=list)
    completed_at: datetime = Field(default_factory=utc_now)


class TaskCheckpoint(BaseModel):
    """Durable state snapshot for task recovery and resumption."""

    checkpoint_id: str = Field(default_factory=generate_uuid)
    task_id: str
    timestamp: datetime = Field(default_factory=utc_now)
    step_id: str | None = None
    state_snapshot: dict[str, Any] = Field(default_factory=dict)
    description: str = Field(..., min_length=1)


class TaskEvent(BaseModel):
    """Append-only audit event capturing a lifecycle occurrence."""

    event_id: str = Field(default_factory=generate_uuid)
    task_id: str
    sequence: int = Field(default=1, ge=1)
    timestamp: datetime = Field(default_factory=utc_now)
    event_type: str = Field(..., min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = None


class Task(BaseModel):
    """Core autonomous task aggregate."""

    task_id: str = Field(default_factory=generate_uuid)
    objective: TaskObjective
    context: TaskContext = Field(default_factory=TaskContext)
    status: TaskStatus = Field(default=TaskStatus.CREATED)
    priority: TaskPriority = Field(default=TaskPriority.NORMAL)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    plan: TaskPlan | None = None
    result: TaskResult | None = None
    errors: list[TaskError] = Field(default_factory=list)
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)

    def transition_to(self, new_status: TaskStatus) -> None:
        """Validate and apply a lifecycle state transition."""
        if new_status == self.status:
            return
        allowed = VALID_TASK_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(self.status.value, new_status.value, entity="Task")
        self.status = new_status
        self.updated_at = utc_now()
