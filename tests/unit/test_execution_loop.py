"""Unit tests for Agent Core Runtime, Bounded Execution Loop, and Error Handling."""

import tempfile
from pathlib import Path

import pytest

from docagent.agent_core.domain import (
    StepStatus,
    TaskObjective,
    TaskStatus,
)
from docagent.agent_core.execution_loop.executor import (
    DeterministicStepExecutor,
)
from docagent.agent_core.planning.planner import DeterministicPlanner
from docagent.agent_core.runtime.runtime import AgentRuntime, RuntimeLimits
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


@pytest.fixture
def temp_repo() -> SQLiteTaskRepository:
    """Provide an isolated temporary SQLite repository."""
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    return repo


def test_runtime_successful_execution(temp_repo: SQLiteTaskRepository) -> None:
    """Verify complete end-to-end task execution in the bounded runtime."""
    task_manager = TaskManager(temp_repo)
    planner = DeterministicPlanner()
    executor = DeterministicStepExecutor()
    runtime = AgentRuntime(task_manager=task_manager, planner=planner, executor=executor)

    task = task_manager.create_task(
        objective=TaskObjective(
            description="Extract and summarize metrics",
            deliverable_format="json",
        )
    )
    assert task.status == TaskStatus.CREATED

    completed_task = runtime.run_task(task.task_id)

    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.progress_percent == 100.0
    assert completed_task.result is not None
    assert completed_task.result.status == TaskStatus.COMPLETED
    assert completed_task.plan is not None
    assert all(s.status == StepStatus.COMPLETED for s in completed_task.plan.steps)

    # Verify audit events were recorded
    events = task_manager.get_task_events(task.task_id)
    event_types = [e.event_type for e in events]
    assert "TASK_CREATED" in event_types
    assert "TASK_ACCEPTED" in event_types
    assert "PLANNING_STARTED" in event_types
    assert "PLANNING_COMPLETED" in event_types
    assert "TASK_COMPLETED" in event_types


def test_runtime_retry_and_recovery_on_step_failure(temp_repo: SQLiteTaskRepository) -> None:
    """Verify runtime retries a failing step when retryable, and succeeds after recovery."""
    task_manager = TaskManager(temp_repo)
    executor = DeterministicStepExecutor()

    # Step that fails once then succeeds
    custom_steps = [
        {
            "step_id": "step-fail-then-succeed",
            "name": "Simulated Retryable Step",
            "operation": "simulate_failure",
            "parameters": {"fail_times": 1, "retryable": True},
            "max_retries": 2,
        }
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    runtime = AgentRuntime(task_manager=task_manager, planner=planner, executor=executor)

    task = task_manager.create_task(objective=TaskObjective(description="Test retry"))
    completed_task = runtime.run_task(task.task_id)

    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.plan is not None
    step = completed_task.plan.steps[0]
    assert step.status == StepStatus.COMPLETED
    assert step.retry_count == 1
    assert len(step.execution_history) == 2  # 1 failed attempt + 1 successful attempt


def test_runtime_fails_when_retries_exhausted(temp_repo: SQLiteTaskRepository) -> None:
    """Verify runtime marks task as FAILED when retries are exhausted."""
    task_manager = TaskManager(temp_repo)
    executor = DeterministicStepExecutor()

    # Step that fails 3 times, with max_retries=1
    custom_steps = [
        {
            "step_id": "step-always-fails",
            "name": "Always Failing Step",
            "operation": "simulate_failure",
            "parameters": {"fail_times": 5, "retryable": True},
            "max_retries": 1,
        }
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    limits = RuntimeLimits(max_retries_per_step=1)
    runtime = AgentRuntime(
        task_manager=task_manager, planner=planner, executor=executor, limits=limits
    )

    task = task_manager.create_task(objective=TaskObjective(description="Test retry exhaustion"))
    failed_task = runtime.run_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert len(failed_task.errors) > 0
    assert failed_task.plan is not None
    assert failed_task.plan.steps[0].status == StepStatus.FAILED


def test_runtime_enforces_max_execution_steps(temp_repo: SQLiteTaskRepository) -> None:
    """Verify loop terminates if max_execution_steps is breached."""
    task_manager = TaskManager(temp_repo)
    # 5 steps, but max_execution_steps = 2
    steps = [
        {"step_id": f"s-{i}", "name": f"Step {i}", "operation": "return_predefined"}
        for i in range(5)
    ]
    planner = DeterministicPlanner(default_steps=steps)
    limits = RuntimeLimits(max_execution_steps=2)
    runtime = AgentRuntime(task_manager=task_manager, planner=planner, limits=limits)

    task = task_manager.create_task(objective=TaskObjective(description="Step limit test"))
    failed_task = runtime.run_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert any(err.code == "MAX_STEPS_EXCEEDED" for err in failed_task.errors)


def test_runtime_cancellation_during_execution(temp_repo: SQLiteTaskRepository) -> None:
    """Verify task cancellation is respected by task manager."""
    task_manager = TaskManager(temp_repo)
    task = task_manager.create_task(objective=TaskObjective(description="Cancel test"))
    task_manager.accept_task(task.task_id)

    cancelled_task = task_manager.cancel_task(task.task_id, reason="User abort")
    assert cancelled_task.status == TaskStatus.CANCELLED

    # Running a cancelled task should return immediately without executing
    runtime = AgentRuntime(task_manager=task_manager)
    res = runtime.run_task(task.task_id)
    assert res.status == TaskStatus.CANCELLED
