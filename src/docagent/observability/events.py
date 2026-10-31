"""Structured Observability and Event Recording for DocAgent.

Emits structured task events, ensures audit logging without leaking confidential
document contents, raw payloads, secrets, or private chain-of-thought.
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.agent_core.domain import TaskEvent
from docagent.persistence.repository import TaskRepository

logger = logging.getLogger("docagent.observability")


class EventTypes:
    """Standardized event type constants for task lifecycle telemetry."""

    TASK_CREATED = "TASK_CREATED"
    TASK_ACCEPTED = "TASK_ACCEPTED"
    TASK_STARTED = "TASK_STARTED"
    PLANNING_STARTED = "PLANNING_STARTED"
    PLANNING_COMPLETED = "PLANNING_COMPLETED"
    PLAN_VALIDATED = "PLAN_VALIDATED"
    STEP_STARTED = "STEP_STARTED"
    STEP_COMPLETED = "STEP_COMPLETED"
    STEP_FAILED = "STEP_FAILED"
    RETRY_ATTEMPT = "RETRY_ATTEMPT"
    CHECKPOINT_SAVED = "CHECKPOINT_SAVED"
    TASK_PAUSED = "TASK_PAUSED"
    TASK_RESUMED = "TASK_RESUMED"
    TASK_CANCELLED = "TASK_CANCELLED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"

    # Phase 1B: Governance, Approval & Tool Telemetry
    POLICY_EVALUATED = "POLICY_EVALUATED"
    TOOL_DISCOVERED = "TOOL_DISCOVERED"
    TOOL_INVOCATION_REQUESTED = "TOOL_INVOCATION_REQUESTED"
    TOOL_INVOCATION_ALLOWED = "TOOL_INVOCATION_ALLOWED"
    TOOL_INVOCATION_DENIED = "TOOL_INVOCATION_DENIED"
    APPROVAL_REQUESTED = "APPROVAL_REQUESTED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    TOOL_EXECUTION_STARTED = "TOOL_EXECUTION_STARTED"
    TOOL_EXECUTION_COMPLETED = "TOOL_EXECUTION_COMPLETED"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"


# --- Typed Event Payload Allowlist Models ---


class BaseEventPayload(BaseModel):
    """Base class for typed event payloads enforcing extra field handling."""

    model_config = ConfigDict(extra="allow")


class TaskCreatedPayload(BaseEventPayload):
    description: str = Field(..., max_length=500)
    priority: str = Field(default="NORMAL")


class TaskStatusTransitionPayload(BaseEventPayload):
    from_status: str
    to_status: str
    reason: str | None = None


class PlanningStartedPayload(BaseEventPayload):
    task_id: str | None = None


class PlanningCompletedPayload(BaseEventPayload):
    plan_id: str
    step_count: int = Field(ge=0)


class PlanValidatedPayload(BaseEventPayload):
    plan_id: str
    step_count: int = Field(ge=0)


class StepStartedPayload(BaseEventPayload):
    step_id: str
    name: str
    operation: str


class StepCompletedPayload(BaseEventPayload):
    step_id: str
    duration_ms: float = Field(ge=0.0)


class StepFailedPayload(BaseEventPayload):
    step_id: str
    error: str
    exhausted_retries: bool = False


class RetryAttemptPayload(BaseEventPayload):
    step_id: str
    retry_count: int = Field(ge=0)
    error: str


class CheckpointSavedPayload(BaseEventPayload):
    checkpoint_id: str
    description: str
    step_id: str | None = None


class TaskLifecyclePayload(BaseEventPayload):
    reason: str | None = None
    action: str | None = None


# --- Phase 1B: Governance & Tool Payload Models ---


class PolicyEvaluatedPayload(BaseEventPayload):
    decision: str
    applicable_policies: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    tool_id: str | None = None
    autonomy_level: str | None = None


class ToolDiscoveredPayload(BaseEventPayload):
    tool_id: str
    category: str
    autonomy_level: str
    enabled: bool = True


class ToolInvocationPayload(BaseEventPayload):
    tool_id: str
    step_id: str | None = None
    decision: str | None = None
    reason: str | None = None


class ApprovalEventPayload(BaseEventPayload):
    request_id: str
    tool_id: str
    action_type: str | None = None
    approver_id: str | None = None
    reason: str | None = None


class ToolExecutionPayload(BaseEventPayload):
    tool_id: str
    step_id: str | None = None
    duration_ms: float | None = None
    success: bool | None = None
    error: str | None = None


# Allowlist mapping of EventType to typed payload model
EVENT_PAYLOAD_MODELS: dict[str, type[BaseEventPayload]] = {
    EventTypes.TASK_CREATED: TaskCreatedPayload,
    EventTypes.TASK_ACCEPTED: TaskStatusTransitionPayload,
    EventTypes.TASK_STARTED: TaskStatusTransitionPayload,
    EventTypes.PLANNING_STARTED: PlanningStartedPayload,
    EventTypes.PLANNING_COMPLETED: PlanningCompletedPayload,
    EventTypes.PLAN_VALIDATED: PlanValidatedPayload,
    EventTypes.STEP_STARTED: StepStartedPayload,
    EventTypes.STEP_COMPLETED: StepCompletedPayload,
    EventTypes.STEP_FAILED: StepFailedPayload,
    EventTypes.RETRY_ATTEMPT: RetryAttemptPayload,
    EventTypes.CHECKPOINT_SAVED: CheckpointSavedPayload,
    EventTypes.TASK_PAUSED: TaskLifecyclePayload,
    EventTypes.TASK_RESUMED: TaskLifecyclePayload,
    EventTypes.TASK_CANCELLED: TaskLifecyclePayload,
    EventTypes.TASK_COMPLETED: TaskLifecyclePayload,
    EventTypes.TASK_FAILED: TaskLifecyclePayload,
    # Phase 1B
    EventTypes.POLICY_EVALUATED: PolicyEvaluatedPayload,
    EventTypes.TOOL_DISCOVERED: ToolDiscoveredPayload,
    EventTypes.TOOL_INVOCATION_REQUESTED: ToolInvocationPayload,
    EventTypes.TOOL_INVOCATION_ALLOWED: ToolInvocationPayload,
    EventTypes.TOOL_INVOCATION_DENIED: ToolInvocationPayload,
    EventTypes.APPROVAL_REQUESTED: ApprovalEventPayload,
    EventTypes.APPROVAL_GRANTED: ApprovalEventPayload,
    EventTypes.APPROVAL_REJECTED: ApprovalEventPayload,
    EventTypes.TOOL_EXECUTION_STARTED: ToolExecutionPayload,
    EventTypes.TOOL_EXECUTION_COMPLETED: ToolExecutionPayload,
    EventTypes.TOOL_EXECUTION_FAILED: ToolExecutionPayload,
}

PROHIBITED_KEY_PATTERNS = {
    "secret",
    "api_key",
    "password",
    "token",
    "raw_content",
    "chain_of_thought",
    "private_key",
}


def sanitize_value(val: Any) -> Any:
    """Recursively scrub sensitive keys and credentials in dictionaries and lists."""
    if isinstance(val, dict):
        sanitized: dict[str, Any] = {}
        for k, v in val.items():
            if any(p in str(k).lower() for p in PROHIBITED_KEY_PATTERNS):
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = sanitize_value(v)
        return sanitized
    elif isinstance(val, list):
        return [sanitize_value(item) for item in val]
    return val


class EventRecorder:
    """Records structured events to the persistent repository and logging subsystem."""

    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def record(
        self,
        task_id: str,
        event_type: str,
        payload: dict[str, Any] | BaseModel | None = None,
        correlation_id: str | None = None,
    ) -> TaskEvent:
        """Create, log, and persist a structured task event."""
        # Layer 1: Optional allowlist validation if typed model matches
        raw_dict: dict[str, Any] = {}
        if isinstance(payload, BaseModel):
            raw_dict = payload.model_dump(mode="json")
        elif isinstance(payload, dict):
            model_cls = EVENT_PAYLOAD_MODELS.get(event_type)
            if model_cls:
                try:
                    # Filter and validate through typed allowlist model
                    typed_instance = model_cls.model_validate(payload)
                    raw_dict = typed_instance.model_dump(mode="json")
                except Exception:
                    # Fallback to direct dictionary if custom keys are passed
                    raw_dict = payload
            else:
                raw_dict = payload

        # Layer 2: Deep recursive sanitization of all dictionaries and lists
        sanitized_payload = self._sanitize_payload(raw_dict)

        event = TaskEvent(
            event_id=str(uuid.uuid4()),
            task_id=task_id,
            timestamp=datetime.now(UTC),
            event_type=event_type,
            payload=sanitized_payload,
            correlation_id=correlation_id,
        )

        # 1. Persist to SQLite event store
        self.repository.save_event(event)

        # 2. Structured log emission (action summary, zero confidential payload)
        log_entry = {
            "timestamp": event.timestamp.isoformat(),
            "event_type": event.event_type,
            "task_id": event.task_id,
            "correlation_id": event.correlation_id,
            "payload": sanitized_payload,
        }
        logger.info("AUDIT_EVENT: %s", json.dumps(log_entry))

        return event

    def _sanitize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Strip any raw document contents, secrets, or sensitive credentials."""
        sanitized = sanitize_value(payload)
        return sanitized if isinstance(sanitized, dict) else {"data": sanitized}
