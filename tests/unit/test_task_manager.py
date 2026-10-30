"""Unit tests for TaskManager lifecycle management and telemetry events."""

import tempfile
from pathlib import Path

from docagent.agent_core.domain import TaskObjective, TaskStatus
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.observability.events import EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def test_task_transition_to_running_emits_task_started() -> None:
    """Verify transitioning a task to RUNNING emits TASK_STARTED, not STEP_STARTED."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    tm = TaskManager(repo)

    task = tm.create_task(objective=TaskObjective(description="Test task started event"))
    tm.accept_task(task.task_id)
    tm.update_status(task.task_id, TaskStatus.PLANNING)
    tm.update_status(task.task_id, TaskStatus.READY)

    # Transition READY -> RUNNING
    tm.update_status(task.task_id, TaskStatus.RUNNING, reason="Starting task")

    events = tm.get_task_events(task.task_id)
    event_types = [e.event_type for e in events]

    assert hasattr(EventTypes, "TASK_STARTED")
    assert EventTypes.TASK_STARTED == "TASK_STARTED"
    assert "TASK_STARTED" in event_types
    assert "STEP_STARTED" not in event_types

    running_event = next(e for e in events if e.event_type == EventTypes.TASK_STARTED)
    assert running_event.payload.get("from_status") == "READY"
    assert running_event.payload.get("to_status") == "RUNNING"
    assert running_event.payload.get("reason") == "Starting task"


def test_task_transition_from_paused_emits_task_resumed() -> None:
    """Verify transitioning a task from PAUSED to RUNNING emits TASK_RESUMED."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    tm = TaskManager(repo)

    task = tm.create_task(objective=TaskObjective(description="Test paused resume"))
    tm.accept_task(task.task_id)
    tm.update_status(task.task_id, TaskStatus.PLANNING)
    tm.update_status(task.task_id, TaskStatus.READY)
    tm.update_status(task.task_id, TaskStatus.RUNNING)
    tm.update_status(task.task_id, TaskStatus.PAUSED, reason="Pausing task")

    # Transition PAUSED -> RUNNING
    tm.update_status(task.task_id, TaskStatus.RUNNING, reason="Resuming task")

    events = tm.get_task_events(task.task_id)
    resumed_events = [e for e in events if e.event_type == EventTypes.TASK_RESUMED]
    assert len(resumed_events) == 1
    assert resumed_events[0].payload.get("from_status") == "PAUSED"
    assert resumed_events[0].payload.get("to_status") == "RUNNING"
