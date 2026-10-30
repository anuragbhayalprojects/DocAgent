"""Structured Observability and Event Recording for DocAgent.

Emits structured task events, ensures audit logging without leaking confidential
document contents, raw payloads, secrets, or private chain-of-thought.
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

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


class EventRecorder:
    """Records structured events to the persistent repository and logging subsystem."""

    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def record(
        self,
        task_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> TaskEvent:
        """Create, log, and persist a structured task event."""
        sanitized_payload = self._sanitize_payload(payload or {})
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

        # 2. Structured log emission (action summary, no confidential payload)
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
        sanitized: dict[str, Any] = {}
        prohibited_keys = {
            "secret",
            "api_key",
            "password",
            "token",
            "raw_content",
            "chain_of_thought",
        }
        for k, v in payload.items():
            if any(pk in k.lower() for pk in prohibited_keys):
                sanitized[k] = "[REDACTED]"
            elif isinstance(v, dict):
                sanitized[k] = self._sanitize_payload(v)
            else:
                sanitized[k] = v
        return sanitized
