"""Integration tests for DocAgent Task Lifecycle, Persistence, Recovery, and Cancellation."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from docagent.agent_core.domain import (
    StepExecution,
    StepStatus,
    TaskEvent,
    TaskObjective,
    TaskStatus,
)
from docagent.agent_core.execution_loop.executor import DeterministicStepExecutor
from docagent.agent_core.planning.planner import DeterministicPlanner
from docagent.agent_core.runtime.runtime import AgentRuntime
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.observability.events import EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


@pytest.fixture
def isolated_db_path() -> Iterator[Path]:
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        path = Path(tmp.name)
    yield path
    if path.exists():
        path.unlink()
    for ext in ("-wal", "-shm"):
        extra = path.with_name(path.name + ext)
        if extra.exists():
            extra.unlink()


def test_complete_end_to_end_task_lifecycle(isolated_db_path: Path) -> None:
    """Verify full task lifecycle from creation through planning, execution, and persistence."""
    repo = SQLiteTaskRepository(isolated_db_path)
    task_manager = TaskManager(repo)
    planner = DeterministicPlanner()
    executor = DeterministicStepExecutor()
    runtime = AgentRuntime(task_manager=task_manager, planner=planner, executor=executor)

    # 1. Create task
    task = task_manager.create_task(
        objective=TaskObjective(
            description="Process annual audit observations",
            deliverable_format="markdown",
        )
    )
    assert task.status == TaskStatus.CREATED

    # 2. Run task through runtime
    completed_task = runtime.run_task(task.task_id)

    # 3. Assertions on completed state
    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.progress_percent == 100.0
    assert completed_task.result is not None
    assert completed_task.result.status == TaskStatus.COMPLETED
    assert completed_task.result.output.get("format") == "markdown"

    # 4. Verify durable persistence across new repository instance
    new_repo = SQLiteTaskRepository(isolated_db_path)
    durable_task = new_repo.get_task(task.task_id)
    assert durable_task is not None
    assert durable_task.status == TaskStatus.COMPLETED
    assert durable_task.plan is not None
    assert len(durable_task.plan.steps) == 3
    assert all(s.status == StepStatus.COMPLETED for s in durable_task.plan.steps)

    # 5. Verify audit event sequence
    events = new_repo.get_events(task.task_id)
    event_types = [e.event_type for e in events]
    assert event_types[0] == "TASK_CREATED"
    assert "TASK_ACCEPTED" in event_types
    assert "PLANNING_STARTED" in event_types
    assert "PLANNING_COMPLETED" in event_types
    assert "TASK_COMPLETED" in event_types


def test_recovery_and_resumption_after_interruption(isolated_db_path: Path) -> None:
    """Verify task recovery resumes incomplete steps without re-executing completed steps."""
    repo1 = SQLiteTaskRepository(isolated_db_path)
    task_manager1 = TaskManager(repo1)

    custom_steps = [
        {
            "step_id": "step-1",
            "name": "Extract Statement",
            "operation": "return_predefined",
            "parameters": {"predefined_result": {"step1": "done"}},
        },
        {
            "step_id": "step-2",
            "name": "Calculate Ratios",
            "operation": "return_predefined",
            "dependencies": ["step-1"],
            "parameters": {"predefined_result": {"step2": "done"}},
        },
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    executor = DeterministicStepExecutor()
    runtime1 = AgentRuntime(task_manager=task_manager1, planner=planner, executor=executor)

    # 1. Create and plan task
    task = task_manager1.create_task(objective=TaskObjective(description="Simulate interruption"))
    task = runtime1.run_task(task.task_id)

    # Now simulate a task that was interrupted halfway through:
    # Mark step 1 COMPLETED, but step 2 RUNNING (as if the server crashed during step 2)
    assert task.plan is not None
    task.plan.steps[0].status = StepStatus.COMPLETED
    task.plan.steps[1].status = StepStatus.RUNNING
    task.status = TaskStatus.RUNNING
    repo1.save_plan(task.plan)
    repo1.save_task(task)

    # Reset executor invocation counts to test whether step 1 gets re-invoked
    executor.invocation_counts.clear()

    # 2. Simulate application restart: instantiate brand new repository and runtime
    repo2 = SQLiteTaskRepository(isolated_db_path)
    task_manager2 = TaskManager(repo2)
    runtime2 = AgentRuntime(task_manager=task_manager2, planner=planner, executor=executor)

    # 3. Resume interrupted task
    resumed_task = runtime2.resume_task(task.task_id)

    # 4. Verify outcomes
    assert resumed_task.status == TaskStatus.COMPLETED
    assert resumed_task.plan is not None
    assert all(s.status == StepStatus.COMPLETED for s in resumed_task.plan.steps)

    # Step 1 was already COMPLETED; it must NOT have been re-invoked!
    assert "step-1" not in executor.invocation_counts
    # Step 2 was re-executed to completion
    assert executor.invocation_counts.get("step-2") == 1


def test_task_cancellation_during_run(isolated_db_path: Path) -> None:
    """Verify task cancellation sets terminal CANCELLED status on task and pending steps."""
    repo = SQLiteTaskRepository(isolated_db_path)
    task_manager = TaskManager(repo)
    planner = DeterministicPlanner()

    task = task_manager.create_task(objective=TaskObjective(description="Will be cancelled"))
    plan = planner.create_plan(task)
    repo.save_plan(plan)
    task.plan = plan
    task.transition_to(TaskStatus.ACCEPTED)
    task.transition_to(TaskStatus.PLANNING)
    task.transition_to(TaskStatus.READY)
    task.transition_to(TaskStatus.RUNNING)
    repo.save_task(task)

    # Cancel task
    cancelled_task = task_manager.cancel_task(task.task_id, reason="User requested abort")

    assert cancelled_task.status == TaskStatus.CANCELLED
    assert cancelled_task.plan is not None
    for step in cancelled_task.plan.steps:
        assert step.status == StepStatus.CANCELLED

    # Check that cancellation audit event was recorded
    events = repo.get_events(task.task_id)
    assert any(e.event_type == "TASK_CANCELLED" for e in events)


def test_atomic_step_completion_crash_injection(isolated_db_path: Path) -> None:
    """Verify that an interrupted or crashed step completion rolls back atomically,

    preventing orphaned executions, and that resumption recovers and executes cleanly.
    """
    repo = SQLiteTaskRepository(isolated_db_path)
    task_manager = TaskManager(repo)
    planner = DeterministicPlanner(
        default_steps=[
            {
                "step_id": "atomic-step-1",
                "name": "Single Critical Operation",
                "operation": "return_predefined",
                "parameters": {"predefined_result": {"status": "ok"}},
            }
        ]
    )
    executor = DeterministicStepExecutor()
    runtime = AgentRuntime(task_manager=task_manager, planner=planner, executor=executor)

    # 1. Initialize task and plan in database
    task = task_manager.create_task(
        objective=TaskObjective(description="Test crash injection during atomic completion")
    )
    plan = planner.create_plan(task)
    repo.save_plan(plan)
    task.plan = plan
    task.transition_to(TaskStatus.ACCEPTED)
    task.transition_to(TaskStatus.PLANNING)
    task.transition_to(TaskStatus.READY)
    task.transition_to(TaskStatus.RUNNING)
    repo.save_task(task)
    step = plan.steps[0]
    step.transition_to(StepStatus.READY)
    step.transition_to(StepStatus.RUNNING)
    repo.update_step_status(step.step_id, StepStatus.RUNNING)

    # 2. Simulate crash injection during save_step_completion
    # Specifically, insert into step_executions succeeds, but UPDATE plan_steps fails
    execution = StepExecution(
        step_id=step.step_id,
        attempt_number=1,
        status=StepStatus.COMPLETED,
        output={"status": "ok"},
    )
    completed_step = step.model_copy(deep=True)
    completed_step.status = StepStatus.COMPLETED
    event = TaskEvent(
        task_id=task.task_id,
        event_type=EventTypes.STEP_COMPLETED,
        payload={"step_id": step.step_id},
    )

    original_connection = repo.connection

    class CrashingConnectionProxy:
        def __init__(self, conn: Any) -> None:
            self._conn = conn

        def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
            if "UPDATE plan_steps" in sql:
                raise RuntimeError(
                    "Simulated crash between step_execution write and plan_steps update"
                )
            return self._conn.execute(sql, *args, **kwargs)

        def cursor(self) -> Any:
            return self._conn.cursor()

        def commit(self) -> None:
            self._conn.commit()

        def rollback(self) -> None:
            self._conn.rollback()

        def close(self) -> None:
            self._conn.close()

        def __getattr__(self, name: str) -> Any:
            return getattr(self._conn, name)

    @contextmanager
    def crashing_connection() -> Iterator[Any]:
        with original_connection() as conn:
            yield CrashingConnectionProxy(conn)

    repo.connection = crashing_connection  # type: ignore[method-assign]

    # 3. Verify that save_step_completion raises the simulated error
    with pytest.raises(RuntimeError, match="Simulated crash"):
        repo.save_step_completion(execution, completed_step, event)

    # Restore healthy connection
    repo.connection = original_connection  # type: ignore[method-assign]

    # 4. Prove atomic rollback occurred:
    # - step_executions table must be EMPTY (the insert was rolled back)
    saved_executions = repo.get_step_executions(step.step_id)
    assert len(saved_executions) == 0, (
        "Uncommitted step_execution leaked across rolled back transaction"
    )

    # - plan_steps table still has status RUNNING (not COMPLETED)
    persisted_plan = repo.get_plan_by_task_id(task.task_id)
    assert persisted_plan is not None
    assert persisted_plan.steps[0].status == StepStatus.RUNNING

    # - task_events table has no STEP_COMPLETED event
    persisted_events = repo.get_events(task.task_id)
    assert not any(e.event_type == EventTypes.STEP_COMPLETED for e in persisted_events)

    # 5. Prove resume handles the RUNNING step cleanly:
    # resume_task resets the uncompleted RUNNING step to READY and executes it to completion
    resumed_task = runtime.resume_task(task.task_id)
    assert resumed_task.status == TaskStatus.COMPLETED

    # Verify no RUNNING orphans remain, and execution count is exactly 1
    final_plan = repo.get_plan_by_task_id(task.task_id)
    assert final_plan is not None
    assert final_plan.steps[0].status == StepStatus.COMPLETED
    final_executions = repo.get_step_executions(step.step_id)
    assert len(final_executions) == 1
    assert final_executions[0].status == StepStatus.COMPLETED
