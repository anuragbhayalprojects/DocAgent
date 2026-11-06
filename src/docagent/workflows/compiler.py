"""
Governed DAG Compiler and Validator for DocAgent Workflow Engine (Phase 2A).

Translates declarative WorkflowDefinition instances into deterministic execution plans
and AgentCore TaskPlan DAGs.

Key Guarantees:
1. Pure compilation separated from execution.
2. Strict DAG validation: cycle detection, missing dependencies, duplicate IDs, self-dependencies.
3. Stable topological sorting (deterministic step ordering across runs).
4. Validation of step types against StepRegistry.
5. Emits strongly-typed CompiledWorkflow and AgentCore TaskPlan.
"""

from __future__ import annotations

import heapq
import logging
import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.agent_core.domain import PlanStep, StepStatus, TaskPlan
from docagent.workflows.contracts import (
    FailureAction,
    StepDefinition,
    WorkflowDefinition,
)
from docagent.workflows.registry import (
    StepRegistry,
    get_default_step_registry,
)

logger = logging.getLogger(__name__)

# Pattern for parameter references: ${inputs.xyz} or ${steps.step_id.outputs.abc}
PARAM_REF_REGEX = re.compile(r"\$\{\s*([a-zA-Z0-9_.-]+)\s*\}")


def _extract_param_references(value: Any) -> list[str]:
    """Recursively extract parameter reference identifiers (${...}) from strings, dicts, and lists."""
    refs: list[str] = []
    if isinstance(value, str):
        for match in PARAM_REF_REGEX.finditer(value):
            refs.append(match.group(1).strip())
    elif isinstance(value, dict):
        for v in value.values():
            refs.extend(_extract_param_references(v))
    elif isinstance(value, (list, tuple)):
        for item in value:
            refs.extend(_extract_param_references(item))
    return refs


class WorkflowCompilationError(ValueError):
    """Raised when a workflow definition fails compilation or DAG validation."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


class CompiledWorkflow(BaseModel):
    """Immutable, validated compilation artifact produced by DAGCompiler."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str
    workflow_version: str
    workflow_hash: str
    compiled_at: datetime
    execution_order: tuple[str, ...]
    dependency_graph: dict[str, list[str]]
    workflow_definition: WorkflowDefinition
    task_plan: TaskPlan


class DAGCompiler:
    """Deterministic, governed DAG compiler translating WorkflowDefinition to TaskPlan."""

    def __init__(self, step_registry: StepRegistry | None = None) -> None:
        self.step_registry = step_registry or get_default_step_registry()

    def compile(
        self,
        workflow: WorkflowDefinition,
        inputs: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> CompiledWorkflow:
        """
        Validate and compile a WorkflowDefinition into a CompiledWorkflow and AgentCore TaskPlan.
        Raises WorkflowCompilationError on any structural, dependency, or schema defect.
        """
        errors: list[str] = []

        if not workflow.steps:
            errors.append(f"Workflow '{workflow.workflow_id}' contains no steps.")
            raise WorkflowCompilationError(
                f"Workflow compilation failed for '{workflow.workflow_id}': no steps defined.",
                errors=errors,
            )

        step_map: dict[str, StepDefinition] = {}
        for s in workflow.steps:
            if s.step_id in step_map:
                errors.append(f"Duplicate step ID detected: '{s.step_id}'")
            step_map[s.step_id] = s

        # 1. Validate step types against StepRegistry
        for s in workflow.steps:
            if not self.step_registry.is_registered(s.step_type):
                errors.append(
                    f"Step '{s.step_id}' references unregistered step_type '{s.step_type}'."
                )

        # 2. Validate step dependencies
        for s in workflow.steps:
            for dep in s.dependencies:
                if dep == s.step_id:
                    errors.append(f"Step '{s.step_id}' cannot depend on itself.")
                elif dep not in step_map:
                    errors.append(
                        f"Step '{s.step_id}' depends on non-existent prerequisite step '{dep}'."
                    )

        # 3. Validate failure policies (AUD-2A-03: explicitly guard against unsupported SKIP_DEPENDENTS)
        for s in workflow.steps:
            if s.on_failure == FailureAction.SKIP_DEPENDENTS:
                errors.append(
                    f"Step '{s.step_id}' specifies 'on_failure: SKIP_DEPENDENTS', which is not currently supported in Phase 2A/2B runtime. Use FAIL_WORKFLOW, RETRY, or CONTINUE."
                )

        # 4. Validate parameter reference paths (AUD-2A-02: recursive validation)
        input_keys = set((inputs or {}).keys()) | set(workflow.input_schema.keys())
        for s in workflow.steps:
            refs = _extract_param_references(s.inputs)
            if s.condition:
                refs.extend(_extract_param_references(s.condition))
            for ref in refs:
                if ref.startswith("inputs."):
                    inp_name = ref[len("inputs.") :]
                    if inp_name not in input_keys:
                        # Non-fatal warning if inputs schema is open, but flagged if schema is defined
                        if workflow.input_schema:
                            errors.append(
                                f"Step '{s.step_id}' references input '{inp_name}' not defined in workflow input schema."
                            )
                elif ref.startswith("steps."):
                    parts = ref.split(".")
                    if len(parts) >= 4 and parts[2] == "outputs":
                        dep_step = parts[1]
                        if dep_step not in step_map:
                            errors.append(
                                f"Step '{s.step_id}' references output from unknown step '{dep_step}'."
                            )
                        elif dep_step not in s.dependencies:
                            errors.append(
                                f"Step '{s.step_id}' references output from step '{dep_step}', "
                                f"but does not declare it in 'dependencies'."
                            )
                else:
                    errors.append(
                        f"Step '{s.step_id}' references invalid expression root '${{{ref}}}'. "
                        "Expression roots must begin with 'inputs.' or 'steps.<step_id>.outputs.'."
                    )

        # 4. Cycle detection and stable topological ordering via Kahn's algorithm
        in_degree: dict[str, int] = {s.step_id: 0 for s in workflow.steps}
        graph: dict[str, list[str]] = defaultdict(list)

        for s in workflow.steps:
            for dep in s.dependencies:
                if dep in step_map:
                    graph[dep].append(s.step_id)
                    in_degree[s.step_id] += 1

        # Use a min-heap priority queue for stable, reproducible lexicographical tie-breaking
        ready_heap: list[str] = [sid for sid, deg in in_degree.items() if deg == 0]
        heapq.heapify(ready_heap)

        execution_order: list[str] = []
        while ready_heap:
            current_id = heapq.heappop(ready_heap)
            execution_order.append(current_id)
            for neighbor in graph[current_id]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    heapq.heappush(ready_heap, neighbor)

        if len(execution_order) != len(workflow.steps):
            errors.append(
                f"Circular dependency detected in workflow '{workflow.workflow_id}' DAG."
            )

        if errors:
            raise WorkflowCompilationError(
                f"Workflow compilation failed for '{workflow.workflow_id}' with {len(errors)} error(s): "
                f"{'; '.join(errors)}",
                errors=errors,
            )

        # 5. Build AgentCore TaskPlan
        t_id = task_id or f"wf-task-{uuid.uuid4().hex[:12]}"
        plan_steps: list[PlanStep] = []

        for sid in execution_order:
            s_def = step_map[sid]
            retry_p = s_def.retry_policy or workflow.execution_policy.retry_policy
            step_timeout = s_def.timeout_seconds or workflow.execution_policy.timeout_policy.step_timeout_seconds

            plan_step = PlanStep(
                step_id=s_def.step_id,
                name=s_def.name or s_def.step_id,
                operation=s_def.step_type,
                parameters={
                    "inputs": s_def.inputs,
                    "outputs": s_def.outputs,
                    "condition": s_def.condition,
                    "on_failure": s_def.on_failure.value,
                    "timeout_seconds": step_timeout,
                },
                dependencies=list(s_def.dependencies),
                status=StepStatus.PENDING,
                max_retries=retry_p.max_retries,
            )
            plan_steps.append(plan_step)

        task_plan = TaskPlan(
            task_id=t_id,
            steps=plan_steps,
            completion_criteria=[
                f"All steps of workflow '{workflow.workflow_id}' v{workflow.version} executed successfully."
            ],
            metadata={
                "workflow_id": workflow.workflow_id,
                "workflow_version": workflow.version,
                "workflow_hash": workflow.compute_hash(),
                "execution_order": execution_order,
            },
        )

        dep_graph_clean = {s.step_id: list(s.dependencies) for s in workflow.steps}
        return CompiledWorkflow(
            workflow_id=workflow.workflow_id,
            workflow_version=workflow.version,
            workflow_hash=workflow.compute_hash(),
            compiled_at=datetime.now(UTC),
            execution_order=tuple(execution_order),
            dependency_graph=dep_graph_clean,
            workflow_definition=workflow,
            task_plan=task_plan,
        )
