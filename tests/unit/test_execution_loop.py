"""Unit tests for Agent Core Runtime, Bounded Execution Loop, and Error Handling."""

import tempfile
from pathlib import Path
from typing import Any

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


def test_runtime_enforces_task_timeout(temp_repo: SQLiteTaskRepository) -> None:
    """Verify task terminates with TIMEOUT_EXCEEDED when task_timeout_seconds is breached."""
    task_manager = TaskManager(temp_repo)
    # 2 steps with delays
    steps: list[dict[str, Any]] = [
        {
            "step_id": "step-1",
            "name": "Step 1 Delay",
            "operation": "simulate_delay",
            "parameters": {"delay_seconds": 0.05},
        },
        {
            "step_id": "step-2",
            "name": "Step 2 Should Not Run",
            "operation": "return_predefined",
            "dependencies": ["step-1"],
        },
    ]
    planner = DeterministicPlanner(default_steps=steps)
    executor = DeterministicStepExecutor()
    # Very short task timeout
    limits = RuntimeLimits(task_timeout_seconds=0.03, step_timeout_seconds=1.0)
    runtime = AgentRuntime(
        task_manager=task_manager, planner=planner, executor=executor, limits=limits
    )

    task = task_manager.create_task(objective=TaskObjective(description="Task timeout test"))
    failed_task = runtime.run_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert any(err.code == "TIMEOUT_EXCEEDED" for err in failed_task.errors)

    # Verify second step never ran and remains PENDING
    assert failed_task.plan is not None
    step2 = failed_task.plan.get_step("step-2")
    assert step2 is not None
    assert step2.status == StepStatus.PENDING

    # Verify event recording
    events = temp_repo.get_events(task.task_id)
    event_types = [e.event_type for e in events]
    assert "TASK_FAILED" in event_types


def test_runtime_enforces_consecutive_failure_limit(temp_repo: SQLiteTaskRepository) -> None:
    """Verify task terminates when consecutive failure threshold is breached."""
    task_manager = TaskManager(temp_repo)
    steps = [
        {
            "step_id": "failing-step",
            "name": "Failing Step",
            "operation": "simulate_failure",
            "parameters": {"fail_times": 10, "retryable": True},
            "max_retries": 5,
        }
    ]
    planner = DeterministicPlanner(default_steps=steps)
    executor = DeterministicStepExecutor()
    limits = RuntimeLimits(consecutive_failures_before_pause=2, max_retries_per_step=5)
    runtime = AgentRuntime(
        task_manager=task_manager, planner=planner, executor=executor, limits=limits
    )

    task = task_manager.create_task(objective=TaskObjective(description="Consecutive failure test"))
    failed_task = runtime.run_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert any(err.code == "CONSECUTIVE_FAILURES_EXCEEDED" for err in failed_task.errors)


def test_runtime_enforces_step_deadline(temp_repo: SQLiteTaskRepository) -> None:
    """Verify cooperative step execution aborts with STEP_TIMEOUT when step deadline is exceeded."""
    task_manager = TaskManager(temp_repo)
    steps = [
        {
            "step_id": "step-slow",
            "name": "Slow Step",
            "operation": "simulate_delay",
            "parameters": {"delay_seconds": 0.1},
            "max_retries": 0,
        }
    ]
    planner = DeterministicPlanner(default_steps=steps)
    executor = DeterministicStepExecutor()
    # Step timeout is smaller than delay
    limits = RuntimeLimits(
        task_timeout_seconds=5.0, step_timeout_seconds=0.02, max_retries_per_step=0
    )
    runtime = AgentRuntime(
        task_manager=task_manager, planner=planner, executor=executor, limits=limits
    )

    task = task_manager.create_task(objective=TaskObjective(description="Step deadline test"))
    failed_task = runtime.run_task(task.task_id)

    assert failed_task.status == TaskStatus.FAILED
    assert failed_task.plan is not None
    step = failed_task.plan.get_step("step-slow")
    assert step is not None
    assert step.status == StepStatus.FAILED
    assert any(
        exec_rec.error and exec_rec.error.code == "STEP_TIMEOUT"
        for exec_rec in step.execution_history
    )


def test_runtime_timeout_recovery_behavior(temp_repo: SQLiteTaskRepository) -> None:
    """Verify calling resume_task on a timed-out (FAILED) task does not re-execute steps."""
    task_manager = TaskManager(temp_repo)
    steps: list[dict[str, Any]] = [
        {
            "step_id": "step-1",
            "name": "Step 1 Delay",
            "operation": "simulate_delay",
            "parameters": {"delay_seconds": 0.05},
        },
        {
            "step_id": "step-2",
            "name": "Step 2 Never Runs",
            "operation": "return_predefined",
            "dependencies": ["step-1"],
        },
    ]
    planner = DeterministicPlanner(default_steps=steps)
    executor = DeterministicStepExecutor()
    limits = RuntimeLimits(task_timeout_seconds=0.03)
    runtime = AgentRuntime(
        task_manager=task_manager, planner=planner, executor=executor, limits=limits
    )

    task = task_manager.create_task(objective=TaskObjective(description="Timeout recovery test"))
    failed_task = runtime.run_task(task.task_id)
    assert failed_task.status == TaskStatus.FAILED

    # Reset invocation count and try to resume
    executor.invocation_counts.clear()
    resumed_task = runtime.resume_task(task.task_id)

    # Must remain FAILED and not re-execute step 2
    assert resumed_task.status == TaskStatus.FAILED
    assert "step-2" not in executor.invocation_counts
