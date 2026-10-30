"""Planning Interfaces and Deterministic Rule-Based Planner for DocAgent.

Provides abstract Planner contracts, comprehensive DAG plan validation
(including circular dependency rejection), and a deterministic rule-based planner.
"""

import uuid
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from typing import Any

from docagent.agent_core.domain import PlanStep, StepStatus, Task, TaskPlan


class PlanValidationError(ValueError):
    """Raised when a generated plan fails structural or DAG validity checks."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


class Planner(ABC):
    """Abstract interface for planning subsystems."""

    @abstractmethod
    def create_plan(self, task: Task) -> TaskPlan:
        """Generate an executable TaskPlan for the provided task."""
        ...


class PlanValidator:
    """Validates structural constraints and dependency graph properties of a TaskPlan."""

    @staticmethod
    def validate(plan: TaskPlan) -> tuple[bool, list[str]]:
        """Validate a plan, returning (is_valid, list_of_errors)."""
        errors: list[str] = []

        if not plan.steps:
            errors.append("Plan must contain at least one step.")
            return False, errors

        step_ids = set()
        for step in plan.steps:
            if step.step_id in step_ids:
                errors.append(f"Duplicate step ID detected: '{step.step_id}'")
            step_ids.add(step.step_id)

        # Validate step dependencies exist
        for step in plan.steps:
            for dep in step.dependencies:
                if dep == step.step_id:
                    errors.append(f"Step '{step.step_id}' cannot depend on itself.")
                elif dep not in step_ids:
                    errors.append(f"Step '{step.step_id}' depends on non-existent step '{dep}'.")

        # Detect cycles via Kahn's algorithm (topological sort)
        in_degree: dict[str, int] = {step.step_id: 0 for step in plan.steps}
        graph: dict[str, list[str]] = defaultdict(list)

        for step in plan.steps:
            for dep in step.dependencies:
                if dep in step_ids:
                    graph[dep].append(step.step_id)
                    in_degree[step.step_id] += 1

        queue: deque[str] = deque([sid for sid, deg in in_degree.items() if deg == 0])
        visited_count = 0

        while queue:
            node = queue.popleft()
            visited_count += 1
            for neighbor in graph[node]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if visited_count != len(plan.steps):
            errors.append("Circular dependency detected in plan step dependency graph.")

        return len(errors) == 0, errors

    @classmethod
    def validate_or_raise(cls, plan: TaskPlan) -> None:
        """Validate a plan and raise PlanValidationError if any error exists."""
        is_valid, errors = cls.validate(plan)
        if not is_valid:
            raise PlanValidationError(
                f"Plan validation failed with {len(errors)} error(s): {'; '.join(errors)}",
                errors=errors,
            )


class DeterministicPlanner(Planner):
    """Deterministic, rule-based planner for Phase 1A foundation and tests."""

    def __init__(
        self,
        default_steps: list[dict[str, Any]] | None = None,
        completion_criteria: list[str] | None = None,
    ) -> None:
        self.default_steps = default_steps
        self.completion_criteria = completion_criteria or [
            "All plan steps executed successfully.",
            "Outputs verified against expected formats.",
        ]

    def create_plan(self, task: Task) -> TaskPlan:
        """Create a deterministic execution plan based on task objective and context."""
        plan_id = str(uuid.uuid4())
        steps: list[PlanStep] = []

        if self.default_steps:
            # Custom configured steps
            prev_id: str | None = None
            for idx, spec in enumerate(self.default_steps, start=1):
                step_id = spec.get("step_id") or f"{task.task_id[:8]}-step-{idx}"
                deps = spec.get("dependencies")
                if deps is None and spec.get("sequential", True) and prev_id:
                    deps = [prev_id]
                elif deps is None:
                    deps = []

                step = PlanStep(
                    step_id=step_id,
                    name=spec.get("name", f"Step {idx}"),
                    operation=spec.get("operation", "transform"),
                    parameters=spec.get("parameters", {}),
                    dependencies=deps,
                    expected_output=spec.get("expected_output"),
                    status=StepStatus.PENDING,
                    max_retries=spec.get("max_retries", 2),
                )
                steps.append(step)
                prev_id = step_id
        else:
            # Standard 3-stage deterministic pipeline: validate -> process -> report
            s1_id = f"{task.task_id[:8]}-step-1"
            s2_id = f"{task.task_id[:8]}-step-2"
            s3_id = f"{task.task_id[:8]}-step-3"

            s1 = PlanStep(
                step_id=s1_id,
                name="Validate Input Requirements",
                operation="validate_input",
                parameters={"required_keys": ["objective_description"]},
                dependencies=[],
                expected_output="Validation confirmation dictionary",
                status=StepStatus.PENDING,
            )
            s2 = PlanStep(
                step_id=s2_id,
                name="Transform and Process Data",
                operation="transform",
                parameters={
                    "task_description": task.objective.description,
                    "action": "normalize_summary",
                },
                dependencies=[s1_id],
                expected_output="Normalized analytical structure",
                status=StepStatus.PENDING,
            )
            s3 = PlanStep(
                step_id=s3_id,
                name="Format Final Output",
                operation="produce_output",
                parameters={"deliverable_format": task.objective.deliverable_format or "json"},
                dependencies=[s2_id],
                expected_output="Final structured deliverable",
                status=StepStatus.PENDING,
            )
            steps = [s1, s2, s3]

        plan = TaskPlan(
            plan_id=plan_id,
            task_id=task.task_id,
            steps=steps,
            completion_criteria=list(self.completion_criteria),
            metadata={"planner_type": "DeterministicPlanner"},
        )

        PlanValidator.validate_or_raise(plan)
        return plan
