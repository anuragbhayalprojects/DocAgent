"""Unit tests for Observability, Event Telemetry, and Payload Sanitization."""

import tempfile
from pathlib import Path

from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def test_sanitize_payload_recursive_nested_lists_and_dicts() -> None:
    """Verify recursive redaction scrubs sensitive keys in nested dictionaries and lists."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    recorder = EventRecorder(repo)

    payload = {
        "task_name": "Audit Task",
        "records": [
            {"api_key": "sk-12345", "name": "service_a"},
            {"nested_list": [{"token": "jwt-token-val", "id": 1}]},
        ],
        "data": [
            {
                "credentials": {
                    "token": "secret-token",
                    "password": "super-secret-password",
                    "safe_user": "analyst",
                }
            }
        ],
        "documents": [
            {"raw_content": "CONFIDENTIAL FINANCIAL REPORT", "page": 1},
            {"public_title": "Q3 Report", "page": 2},
        ],
        "chain_of_thought": "Private reasoning steps",
        "normal_metric": 42.5,
    }

    sanitized = recorder._sanitize_payload(payload)

    # Verify sensitive fields are redacted across all nesting depths
    assert sanitized["task_name"] == "Audit Task"
    assert sanitized["records"][0]["api_key"] == "[REDACTED]"
    assert sanitized["records"][0]["name"] == "service_a"
    assert sanitized["records"][1]["nested_list"][0]["token"] == "[REDACTED]"
    assert sanitized["records"][1]["nested_list"][0]["id"] == 1
    assert sanitized["data"][0]["credentials"]["token"] == "[REDACTED]"
    assert sanitized["data"][0]["credentials"]["password"] == "[REDACTED]"
    assert sanitized["data"][0]["credentials"]["safe_user"] == "analyst"
    assert sanitized["documents"][0]["raw_content"] == "[REDACTED]"
    assert sanitized["documents"][0]["page"] == 1
    assert sanitized["documents"][1]["public_title"] == "Q3 Report"
    assert sanitized["chain_of_thought"] == "[REDACTED]"
    assert sanitized["normal_metric"] == 42.5


def test_event_recorder_persists_and_emits_event() -> None:
    """Verify recording an event persists to SQLite and retains operational payload."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    recorder = EventRecorder(repo)

    # Create task first to satisfy foreign key constraint
    from docagent.agent_core.domain import Task, TaskObjective

    task = Task(task_id="task-123", objective=TaskObjective(description="Observability test"))
    repo.save_task(task)

    event = recorder.record(
        task_id="task-123",
        event_type=EventTypes.STEP_COMPLETED,
        payload={"step_id": "step-1", "duration_ms": 150.2, "auth_token": "secret"},
    )

    assert event.event_type == EventTypes.STEP_COMPLETED
    assert event.task_id == "task-123"
    assert event.payload["step_id"] == "step-1"
    assert event.payload["duration_ms"] == 150.2
    assert event.payload["auth_token"] == "[REDACTED]"

    # Verify retrieval from repo
    events = repo.get_events("task-123")
    assert len(events) == 1
    assert events[0].payload["auth_token"] == "[REDACTED]"


def test_governance_and_tool_event_telemetry() -> None:
    """Verify Phase 1B governance, approval, and tool execution event types and payloads."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    recorder = EventRecorder(repo)

    from docagent.agent_core.domain import Task, TaskObjective

    task = Task(task_id="gov-task-1", objective=TaskObjective(description="Governance test"))
    repo.save_task(task)

    # 1. Policy Evaluated Event
    e1 = recorder.record(
        task_id="gov-task-1",
        event_type=EventTypes.POLICY_EVALUATED,
        payload={
            "decision": "ALLOW",
            "applicable_policies": ["SEC-001", "ORG-002"],
            "reason_codes": ["POLICY_ALLOW"],
            "tool_id": "calculate_ratios",
            "secret_token": "leak-attempt",
        },
    )
    assert e1.payload["decision"] == "ALLOW"
    assert e1.payload["applicable_policies"] == ["SEC-001", "ORG-002"]
    assert e1.payload["secret_token"] == "[REDACTED]"

    # 2. Tool Invocation & Approval Events
    e2 = recorder.record(
        task_id="gov-task-1",
        event_type=EventTypes.APPROVAL_REQUESTED,
        payload={
            "request_id": "req-999",
            "tool_id": "write_artifact_file",
            "action_type": "workspace_write",
            "reason": "Level 2 file write outside default sandbox",
        },
    )
    assert e2.payload["request_id"] == "req-999"
    assert e2.payload["tool_id"] == "write_artifact_file"

    # 3. Tool Execution Event
    e3 = recorder.record(
        task_id="gov-task-1",
        event_type=EventTypes.TOOL_EXECUTION_COMPLETED,
        payload={
            "tool_id": "calculate_ratios",
            "step_id": "step-calc",
            "duration_ms": 12.5,
            "success": True,
        },
    )
    assert e3.payload["duration_ms"] == 12.5
    assert e3.payload["success"] is True
