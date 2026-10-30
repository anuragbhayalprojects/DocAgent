"""Unit tests for Task Domain Models and State Transitions."""

import pytest

from docagent.agent_core.domain import (
    InvalidStateTransitionError,
    PlanStep,
    StepStatus,
    Task,
    TaskContext,
    TaskObjective,
    TaskPriority,
    TaskStatus,
)


def test_task_creation_defaults() -> None:
    """Verify task initialization defaults and required fields."""
    objective = TaskObjective(description="Analyze balance sheet")
    task = Task(objective=objective)

    assert task.task_id is not None
    assert task.objective.description == "Analyze balance sheet"
    assert task.status == TaskStatus.CREATED
    assert task.priority == TaskPriority.NORMAL
    assert task.progress_percent == 0.0
    assert task.plan is None
    assert task.result is None
    assert task.errors == []


def _assert_task_status(task: Task, expected: TaskStatus) -> None:
    assert task.status == expected


def _assert_step_status(step: PlanStep, expected: StepStatus) -> None:
    assert step.status == expected


def test_valid_task_state_transitions() -> None:
    """Verify legal state transitions through the task lifecycle."""
    objective = TaskObjective(description="Financial audit review")
    task = Task(objective=objective)

    # CREATED -> ACCEPTED
    task.transition_to(TaskStatus.ACCEPTED)
    _assert_task_status(task, TaskStatus.ACCEPTED)

    # ACCEPTED -> PLANNING
    task.transition_to(TaskStatus.PLANNING)
    _assert_task_status(task, TaskStatus.PLANNING)

    # PLANNING -> READY
    task.transition_to(TaskStatus.READY)
    _assert_task_status(task, TaskStatus.READY)

    # READY -> RUNNING
    task.transition_to(TaskStatus.RUNNING)
    _assert_task_status(task, TaskStatus.RUNNING)

    # RUNNING -> WAITING_FOR_APPROVAL -> RUNNING
    task.transition_to(TaskStatus.WAITING_FOR_APPROVAL)
    _assert_task_status(task, TaskStatus.WAITING_FOR_APPROVAL)
    task.transition_to(TaskStatus.RUNNING)
    _assert_task_status(task, TaskStatus.RUNNING)

    # RUNNING -> PAUSED -> RUNNING
    task.transition_to(TaskStatus.PAUSED)
    _assert_task_status(task, TaskStatus.PAUSED)
    task.transition_to(TaskStatus.RUNNING)
    _assert_task_status(task, TaskStatus.RUNNING)

    # RUNNING -> COMPLETED
    task.transition_to(TaskStatus.COMPLETED)
    _assert_task_status(task, TaskStatus.COMPLETED)


def test_invalid_task_state_transitions() -> None:
    """Verify illegal task state transitions raise InvalidStateTransitionError."""
    task = Task(objective=TaskObjective(description="Test invalid transitions"))

    # Cannot jump from CREATED directly to RUNNING
    with pytest.raises(InvalidStateTransitionError) as exc_info:
        task.transition_to(TaskStatus.RUNNING)
    assert "Invalid Task state transition from 'CREATED' to 'RUNNING'" in str(exc_info.value)

    # Cannot jump from CREATED directly to COMPLETED
    with pytest.raises(InvalidStateTransitionError):
        task.transition_to(TaskStatus.COMPLETED)

    # Move to COMPLETED (terminal)
    task.transition_to(TaskStatus.ACCEPTED)
    task.transition_to(TaskStatus.PLANNING)
    task.transition_to(TaskStatus.READY)
    task.transition_to(TaskStatus.RUNNING)
    task.transition_to(TaskStatus.COMPLETED)

    # Terminal state cannot transition to anything
    with pytest.raises(InvalidStateTransitionError):
        task.transition_to(TaskStatus.RUNNING)


def test_failed_is_terminal_state() -> None:
    """Verify TaskStatus.FAILED is terminal and cannot transition to RUNNING or CANCELLED."""
    task = Task(objective=TaskObjective(description="Test failed terminal"))
    task.status = TaskStatus.FAILED
    with pytest.raises(InvalidStateTransitionError):
        task.transition_to(TaskStatus.RUNNING)
    with pytest.raises(InvalidStateTransitionError):
        task.transition_to(TaskStatus.CANCELLED)


def test_cancellation_from_multiple_states() -> None:
    """Verify tasks can be cancelled from intermediate active states."""
    for initial_state in [
        TaskStatus.CREATED,
        TaskStatus.ACCEPTED,
        TaskStatus.PLANNING,
        TaskStatus.READY,
        TaskStatus.RUNNING,
        TaskStatus.PAUSED,
        TaskStatus.WAITING_FOR_APPROVAL,
    ]:
        task = Task(objective=TaskObjective(description="Test cancellation"))
        # Move state machine to initial_state
        if initial_state != TaskStatus.CREATED:
            task.status = initial_state
        task.transition_to(TaskStatus.CANCELLED)
        assert task.status == TaskStatus.CANCELLED


def test_step_state_transitions() -> None:
    """Verify valid and invalid plan step transitions."""
    step = PlanStep(
        step_id="step-1",
        name="Extract Tables",
        operation="extract_tables",
    )
    _assert_step_status(step, StepStatus.PENDING)

    step.transition_to(StepStatus.READY)
    _assert_step_status(step, StepStatus.READY)

    step.transition_to(StepStatus.RUNNING)
    _assert_step_status(step, StepStatus.RUNNING)

    # Retry transition: RUNNING -> READY
    step.transition_to(StepStatus.READY)
    _assert_step_status(step, StepStatus.READY)

    step.transition_to(StepStatus.RUNNING)
    step.transition_to(StepStatus.COMPLETED)
    _assert_step_status(step, StepStatus.COMPLETED)

    # Cannot transition out of COMPLETED (terminal)
    with pytest.raises(InvalidStateTransitionError):
        step.transition_to(StepStatus.RUNNING)


def test_task_serialization_roundtrip() -> None:
    """Verify Pydantic serialization and deserialization integrity."""
    task = Task(
        objective=TaskObjective(
            description="Deep analysis",
            deliverable_format="markdown",
            constraints=["local_only"],
        ),
        context=TaskContext(
            document_ids=["doc-123"],
            metadata={"source": "annual_report_2025.pdf"},
        ),
        priority=TaskPriority.HIGH,
    )

    dumped = task.model_dump(mode="json")
    restored = Task.model_validate(dumped)

    assert restored.task_id == task.task_id
    assert restored.objective.description == "Deep analysis"
    assert restored.context.document_ids == ["doc-123"]
    assert restored.priority == TaskPriority.HIGH
