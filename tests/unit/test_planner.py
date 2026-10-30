"""Unit tests for Plan Generation, DAG Dependency Validation, and Cycle Detection."""

from typing import Any

import pytest

from docagent.agent_core.domain import PlanStep, Task, TaskObjective, TaskPlan
from docagent.agent_core.planning.planner import (
    DeterministicPlanner,
    PlanValidationError,
    PlanValidator,
)


def test_deterministic_planner_generates_valid_plan() -> None:
    """Verify default 3-stage plan is generated and valid."""
    task = Task(objective=TaskObjective(description="Extract ratios from annual report"))
    planner = DeterministicPlanner()
    plan = planner.create_plan(task)

    assert plan.task_id == task.task_id
    assert len(plan.steps) == 3
    assert plan.steps[0].operation == "validate_input"
    assert plan.steps[1].operation == "transform"
    assert plan.steps[2].operation == "produce_output"

    # Verify sequential dependencies
    assert plan.steps[0].dependencies == []
    assert plan.steps[1].dependencies == [plan.steps[0].step_id]
    assert plan.steps[2].dependencies == [plan.steps[1].step_id]

    is_valid, errors = PlanValidator.validate(plan)
    assert is_valid is True
    assert errors == []


def test_custom_steps_planner() -> None:
    """Verify planner with custom configured step definitions."""
    custom_steps: list[dict[str, Any]] = [
        {"step_id": "step-a", "name": "Step A", "operation": "return_predefined"},
        {
            "step_id": "step-b",
            "name": "Step B",
            "operation": "transform",
            "dependencies": ["step-a"],
        },
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    task = Task(objective=TaskObjective(description="Custom task"))
    plan = planner.create_plan(task)

    assert len(plan.steps) == 2
    assert plan.steps[1].dependencies == ["step-a"]


def test_plan_validator_rejects_empty_steps() -> None:
    """Verify validator rejects a plan with no steps."""
    plan = TaskPlan(task_id="task-1", steps=[])
    is_valid, errors = PlanValidator.validate(plan)
    assert is_valid is False
    assert any("at least one step" in err for err in errors)

    with pytest.raises(PlanValidationError):
        PlanValidator.validate_or_raise(plan)


def test_plan_validator_rejects_duplicate_step_ids() -> None:
    """Verify validator rejects steps with identical IDs."""
    s1 = PlanStep(step_id="dup-id", name="Step 1", operation="op1")
    s2 = PlanStep(step_id="dup-id", name="Step 2", operation="op2")
    plan = TaskPlan(task_id="task-1", steps=[s1, s2])

    is_valid, errors = PlanValidator.validate(plan)
    assert is_valid is False
    assert any("Duplicate step ID" in err for err in errors)


def test_plan_validator_rejects_missing_dependency() -> None:
    """Verify validator catches dependencies pointing to non-existent steps."""
    s1 = PlanStep(step_id="s1", name="Step 1", operation="op1", dependencies=["missing-step"])
    plan = TaskPlan(task_id="task-1", steps=[s1])

    is_valid, errors = PlanValidator.validate(plan)
    assert is_valid is False
    assert any("depends on non-existent step" in err for err in errors)


def test_plan_validator_rejects_self_dependency() -> None:
    """Verify validator rejects a step that depends on itself."""
    s1 = PlanStep(step_id="s1", name="Step 1", operation="op1", dependencies=["s1"])
    plan = TaskPlan(task_id="task-1", steps=[s1])

    is_valid, errors = PlanValidator.validate(plan)
    assert is_valid is False
    assert any("cannot depend on itself" in err for err in errors)


def test_plan_validator_detects_circular_dependencies() -> None:
    """Verify Kahn's algorithm detects circular cycles (A -> B -> C -> A)."""
    s1 = PlanStep(step_id="s1", name="Step 1", operation="op1", dependencies=["s3"])
    s2 = PlanStep(step_id="s2", name="Step 2", operation="op2", dependencies=["s1"])
    s3 = PlanStep(step_id="s3", name="Step 3", operation="op3", dependencies=["s2"])

    plan = TaskPlan(task_id="task-1", steps=[s1, s2, s3])
    is_valid, errors = PlanValidator.validate(plan)

    assert is_valid is False
    assert any("Circular dependency detected" in err for err in errors)

    with pytest.raises(PlanValidationError) as exc_info:
        PlanValidator.validate_or_raise(plan)
    assert "Circular dependency detected" in str(exc_info.value)
