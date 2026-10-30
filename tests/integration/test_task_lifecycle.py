"""Integration tests for DocAgent Task Lifecycle, Persistence, Recovery, and Cancellation."""

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from docagent.agent_core.domain import StepStatus, TaskObjective, TaskStatus
from docagent.agent_core.execution_loop.executor import DeterministicStepExecutor
from docagent.agent_core.planning.planner import DeterministicPlanner
from docagent.agent_core.runtime.runtime import AgentRuntime
from docagent.agent_core.task_manager.manager import TaskManager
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
