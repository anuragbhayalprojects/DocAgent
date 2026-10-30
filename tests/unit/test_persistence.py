"""Unit tests for SQLite WAL TaskRepository implementation."""

import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from docagent.agent_core.domain import (
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskContext,
    TaskEvent,
    TaskObjective,
    TaskPlan,
    TaskPriority,
    TaskStatus,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


@pytest.fixture
def repo_path() -> Iterator[Path]:
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        path = Path(tmp.name)
    yield path
    if path.exists():
        path.unlink()
    wal = path.with_name(path.name + "-wal")
    shm = path.with_name(path.name + "-shm")
    if wal.exists():
        wal.unlink()
    if shm.exists():
        shm.unlink()


def test_sqlite_task_crud(repo_path: Path) -> None:
    """Verify task creation, retrieval, update, and listing."""
    repo = SQLiteTaskRepository(repo_path)

    task = Task(
        task_id="t-1",
        objective=TaskObjective(description="Analyze financial disclosure"),
        context=TaskContext(document_ids=["doc-1"]),
        status=TaskStatus.CREATED,
        priority=TaskPriority.HIGH,
    )
    repo.save_task(task)

    retrieved = repo.get_task("t-1")
    assert retrieved is not None
    assert retrieved.task_id == "t-1"
    assert retrieved.objective.description == "Analyze financial disclosure"
    assert retrieved.priority == TaskPriority.HIGH
    assert retrieved.status == TaskStatus.CREATED

    # Update status and progress
    task.transition_to(TaskStatus.ACCEPTED)
    task.progress_percent = 25.0
    repo.save_task(task)

    updated = repo.get_task("t-1")
    assert updated is not None
    assert updated.status == TaskStatus.ACCEPTED
    assert updated.progress_percent == 25.0


def test_sqlite_plan_and_steps_persistence(repo_path: Path) -> None:
    """Verify plan, steps, and step execution history persistence."""
    repo = SQLiteTaskRepository(repo_path)
    task = Task(task_id="t-plan", objective=TaskObjective(description="Plan test"))
    repo.save_task(task)

    step1 = PlanStep(
        step_id="step-1",
        name="Extract",
        operation="extract_data",
        parameters={"table": "balance_sheet"},
    )
    plan = TaskPlan(
        plan_id="p-1",
        task_id="t-plan",
        steps=[step1],
        completion_criteria=["Extraction complete"],
    )
    repo.save_plan(plan)

    retrieved_plan = repo.get_plan_by_task_id("t-plan")
    assert retrieved_plan is not None
    assert retrieved_plan.plan_id == "p-1"
    assert len(retrieved_plan.steps) == 1
    assert retrieved_plan.steps[0].name == "Extract"

    # Add step execution history
    exec_record = StepExecution(
        step_id="step-1",
        attempt_number=1,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        status=StepStatus.COMPLETED,
        output={"rows": 42},
        duration_ms=12.5,
    )
    repo.save_step_execution(exec_record)

    history = repo.get_step_executions("step-1")
    assert len(history) == 1
    assert history[0].output == {"rows": 42}
    assert history[0].duration_ms == 12.5


def test_sqlite_checkpoints_and_events(repo_path: Path) -> None:
    """Verify checkpoints and append-only event log persistence."""
    repo = SQLiteTaskRepository(repo_path)
    task = Task(task_id="t-events", objective=TaskObjective(description="Events test"))
    repo.save_task(task)

    # Save events
    e1 = TaskEvent(task_id="t-events", event_type="TASK_CREATED", payload={"info": "started"})
    e2 = TaskEvent(task_id="t-events", event_type="STEP_COMPLETED", payload={"step": 1})
    repo.save_event(e1)
    repo.save_event(e2)

    events = repo.get_events("t-events")
    assert len(events) == 2
    assert events[0].event_type == "TASK_CREATED"
    assert events[1].event_type == "STEP_COMPLETED"

    # Save checkpoints
    chk1 = TaskCheckpoint(
        task_id="t-events", description="Checkpoint 1", state_snapshot={"pct": 50}
    )
    chk2 = TaskCheckpoint(
        task_id="t-events", description="Checkpoint 2", state_snapshot={"pct": 100}
    )
    repo.save_checkpoint(chk1)
    repo.save_checkpoint(chk2)

    checkpoints = repo.get_checkpoints("t-events")
    assert len(checkpoints) == 2

    latest = repo.get_latest_checkpoint("t-events")
    assert latest is not None
    assert latest.description == "Checkpoint 2"


def test_sqlite_transaction_rollback(repo_path: Path) -> None:
    """Verify transaction rolls back on exception without partial corrupt writes."""
    repo = SQLiteTaskRepository(repo_path)

    with pytest.raises(RuntimeError), repo.transaction() as conn:
        conn.execute(
            "INSERT INTO tasks (task_id, status, priority, objective_json, "
            "context_json, created_at, updated_at) "
            "VALUES ('fail-task', 'CREATED', 'NORMAL', '{}', '{}', '2026-10-30', '2026-10-30');"
        )
        raise RuntimeError("Forced simulation error")

    # Verify task was rolled back
    assert repo.get_task("fail-task") is None


def test_sqlite_state_survives_restart(repo_path: Path) -> None:
    """Verify task state is safely recovered across new repository instances."""
    repo1 = SQLiteTaskRepository(repo_path)
    task = Task(
        task_id="t-persist",
        objective=TaskObjective(description="Persistent task"),
        status=TaskStatus.READY,
    )
    repo1.save_task(task)

    # Instantiate brand new repository pointing to the same file
    repo2 = SQLiteTaskRepository(repo_path)
    restored = repo2.get_task("t-persist")

    assert restored is not None
    assert restored.task_id == "t-persist"
    assert restored.status == TaskStatus.READY


def test_sqlite_pragmas_and_configuration(repo_path: Path) -> None:
    """Verify WAL journal mode, foreign keys, and busy timeout pragmas are active."""
    repo = SQLiteTaskRepository(repo_path)
    with repo.connection() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert journal_mode.lower() == "wal"

        foreign_keys = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert foreign_keys == 1

        busy_timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
        assert busy_timeout == 30000


def test_sqlite_connection_context_manager_closed_on_error(repo_path: Path) -> None:
    """Verify connection context manager closes connection even when exception is raised."""
    repo = SQLiteTaskRepository(repo_path)
    captured_conn = None
    with pytest.raises(ValueError), repo.connection() as conn:
        captured_conn = conn
        raise ValueError("Forced error inside connection context")

    assert captured_conn is not None
    # Connection should be closed; executing on it raises ProgrammingError
    import sqlite3

    with pytest.raises(sqlite3.ProgrammingError):
        captured_conn.execute("SELECT 1;")


def test_task_events_sequence_and_unique_constraint(repo_path: Path) -> None:
    """Verify event sequences are assigned and UNIQUE(task_id, sequence) is enforced."""
    import sqlite3

    repo = SQLiteTaskRepository(repo_path)
    task = Task(task_id="t-seq", objective=TaskObjective(description="Sequence test"))
    repo.save_task(task)

    e1 = TaskEvent(task_id="t-seq", event_type="E1", payload={"step": 1})
    e2 = TaskEvent(task_id="t-seq", event_type="E2", payload={"step": 2})
    repo.save_event(e1)
    repo.save_event(e2)

    events = repo.get_events("t-seq")
    assert len(events) == 2
    assert events[0].sequence == 1
    assert events[1].sequence == 2

    # Directly attempt inserting duplicate (t-seq, 1) to test UNIQUE constraint
    with pytest.raises(sqlite3.IntegrityError), repo.transaction() as conn:
        conn.execute(
            "INSERT INTO task_events (event_id, task_id, sequence, timestamp, "
            "event_type, payload_json) "
            "VALUES ('e-dup', 't-seq', 1, '2026-10-30T00:00:00Z', 'DUP', '{}');"
        )
