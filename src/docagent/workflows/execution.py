"""
Governed Workflow Execution Engine for DocAgent (Phase 2A).

Implements controlled execution of compiled workflows using AgentCore's
TaskManager, AgentRuntime, and StepExecutor contracts.

Key Capabilities:
1. Safe parameter expression interpolation without arbitrary code execution.
2. Step execution through the approved StepRegistry.
3. CDO revision and hash tracking across execution steps.
4. Bounded execution, retries, timeouts, and cancellation.
5. Crash recovery and step resumption.
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

import yaml

from docagent.agent_core.domain import (
    PlanStep,
    StepStatus,
    Task,
    TaskContext,
    TaskError,
    TaskObjective,
    TaskStatus,
)
from docagent.agent_core.execution_loop.executor import StepExecutionError, StepExecutor
from docagent.agent_core.runtime.runtime import AgentRuntime, RuntimeLimits
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.persistence.repository import DocumentRepository, TaskRepository
from docagent.workflows.compiler import CompiledWorkflow, DAGCompiler
from docagent.workflows.contracts import (
    StepDefinition,
    WorkflowDefinition,
)
from docagent.workflows.registry import StepRegistry, get_default_step_registry

logger = logging.getLogger(__name__)

# Expression matcher: ${inputs.param} or ${steps.step_id.outputs.field}
EXPR_PATTERN = re.compile(r"^\$\{\s*([a-zA-Z0-9_.-]+)\s*\}$")
SUB_PATTERN = re.compile(r"\$\{\s*([a-zA-Z0-9_.-]+)\s*\}")


class WorkflowExecutionContext:
    """Runtime execution context tracking inputs, step outputs, and CDO references."""

    def __init__(
        self,
        task_id: str,
        workflow_id: str,
        inputs: dict[str, Any] | None = None,
        repository: DocumentRepository | None = None,
    ) -> None:
        self.task_id = task_id
        self.workflow_id = workflow_id
        self.inputs = inputs or {}
        self.step_outputs: dict[str, dict[str, Any]] = {}
        self.cdo_references: list[dict[str, Any]] = []
        self.repository = repository
        self.cdo_object: Any | None = None

    def record_cdo_reference(
        self, document_id: str, revision_number: int, content_hash: str
    ) -> None:
        """Record a CDO revision and content hash touched during execution."""
        ref = {
            "document_id": document_id,
            "revision_number": revision_number,
            "content_hash": content_hash,
            "timestamp": time.time(),
        }
        self.cdo_references.append(ref)
        logger.debug("Recorded CDO reference for workflow %s: %s", self.workflow_id, ref)

    def resolve_value(self, val: Any) -> Any:
        """Resolve expressions in parameters safely."""
        if not isinstance(val, str):
            if isinstance(val, dict):
                return {k: self.resolve_value(v) for k, v in val.items()}
            if isinstance(val, list):
                return [self.resolve_value(item) for item in val]
            return val

        # Check for exact single expression: ${inputs.xyz}
        exact_match = EXPR_PATTERN.match(val.strip())
        if exact_match:
            ref_path = exact_match.group(1).strip()
            return self._lookup_path(ref_path)

        # Substring replacement for strings with embedded expressions: "Document ${inputs.id}"
        def repl(match: re.Match[str]) -> str:
            resolved = self._lookup_path(match.group(1).strip())
            return str(resolved) if resolved is not None else ""

        return SUB_PATTERN.sub(repl, val)

    def _lookup_path(self, path: str) -> Any:
        """Safely navigate dictionary paths: inputs.name or steps.s1.outputs.name."""
        parts = path.split(".")
        if parts[0] == "inputs":
            curr: Any = self.inputs
            for p in parts[1:]:
                if isinstance(curr, dict):
                    curr = curr.get(p)
                else:
                    return None
            return curr

        if parts[0] == "steps" and len(parts) >= 4 and parts[2] == "outputs":
            step_id = parts[1]
            field = parts[3]
            s_out = self.step_outputs.get(step_id, {})
            return s_out.get(field)

        return None


def evaluate_condition_expression(
    condition: Any, wf_ctx: WorkflowExecutionContext | dict[str, Any]
) -> bool:
    """
    Safely evaluate a condition expression without eval() or arbitrary code execution (AUD-2A-01).
    Supports:
    - Direct boolean values or resolved booleans
    - String comparison operators: ==, !=, <=, >=, <, >
      e.g. "${steps.gate.outputs.decision} == 'ESCALATE'"
           "${steps.inspect.outputs.page_count} > 5"
    - Falsy values: False, "False", "false", 0, "0", ""
    """
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    if isinstance(condition, (int, float)):
        return bool(condition)

    if not isinstance(condition, str):
        return bool(condition)

    raw_cond = condition.strip()
    if not raw_cond:
        return False

    def _resolve(val: str) -> Any:
        if hasattr(wf_ctx, "resolve_value"):
            return wf_ctx.resolve_value(val)
        if isinstance(wf_ctx, dict):
            m = EXPR_PATTERN.match(val.strip())
            if m:
                path = m.group(1).strip()
                if path in wf_ctx:
                    return wf_ctx[path]
                # Try parts
                curr: Any = wf_ctx
                for p in path.split("."):
                    if isinstance(curr, dict) and p in curr:
                        curr = curr[p]
                    else:
                        return None
                return curr
        return val

    # Check for binary comparison operators (2-char before 1-char)
    for op in ("==", "!=", "<=", ">=", "<", ">"):
        if op in raw_cond:
            parts = raw_cond.split(op, 1)
            left_raw = parts[0].strip()
            right_raw = parts[1].strip()

            left_val = _resolve(left_raw)
            right_val = _resolve(right_raw)

            if isinstance(left_val, str):
                left_val = left_val.strip("'\"")
            if isinstance(right_val, str):
                right_val = right_val.strip("'\"")

            try:
                left_num = float(left_val)
                right_num = float(right_val)
                if op == "==":
                    return left_num == right_num
                if op == "!=":
                    return left_num != right_num
                if op == "<=":
                    return left_num <= right_num
                if op == ">=":
                    return left_num >= right_num
                if op == "<":
                    return left_num < right_num
                if op == ">":
                    return left_num > right_num
            except (ValueError, TypeError):
                left_str = str(left_val) if left_val is not None else ""
                right_str = str(right_val) if right_val is not None else ""
                if op == "==":
                    return left_str == right_str
                if op == "!=":
                    return left_str != right_str
                if op == "<=":
                    return left_str <= right_str
                if op == ">=":
                    return left_str >= right_str
                if op == "<":
                    return left_str < right_str
                if op == ">":
                    return left_str > right_str

    resolved = _resolve(raw_cond)
    if isinstance(resolved, bool):
        return resolved
    if resolved in (False, "False", "false", 0, "0", ""):
        return False
    return bool(resolved)


class GovernedWorkflowStepExecutor(StepExecutor):
    """
    StepExecutor connecting AgentCore execution loops to the Workflow StepRegistry.
    Enforces deadlines, parameter resolution, conditions, and CDO traceability.
    """

    def __init__(
        self,
        step_registry: StepRegistry | None = None,
        context: WorkflowExecutionContext | None = None,
    ) -> None:
        self.step_registry = step_registry or get_default_step_registry()
        self.context = context

    def execute(
        self,
        step: PlanStep,
        context: dict[str, Any],
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Execute a single PlanStep using its registered StepHandler."""
        step_timeout = (step.parameters or {}).get("timeout_seconds")
        effective_deadline = deadline
        if step_timeout is not None:
            calc_d = time.time() + float(step_timeout)
            if effective_deadline is None or calc_d < effective_deadline:
                effective_deadline = calc_d

        if effective_deadline is not None and time.time() >= effective_deadline:
            raise StepExecutionError(
                f"Step '{step.step_id}' exceeded execution deadline before dispatch",
                code="STEP_TIMEOUT",
                retryable=False,
            )

        step_type = step.operation
        reg = self.step_registry.get_or_raise(step_type)

        # Merge execution context
        wf_ctx = self.context or WorkflowExecutionContext(
            task_id=context.get("task_id", "unknown"),
            workflow_id=context.get("workflow_id", "unknown"),
            inputs=context,
        )

        # Resolve step input parameters
        raw_inputs = (step.parameters or {}).get("inputs", {})
        resolved_inputs = {k: wf_ctx.resolve_value(v) for k, v in raw_inputs.items()}

        # Evaluate condition if specified (AUD-2A-01)
        condition = (step.parameters or {}).get("condition")
        if condition is not None:
            should_execute = evaluate_condition_expression(condition, wf_ctx)
            if not should_execute:
                logger.info("Step '%s' condition evaluated to False; skipping", step.step_id)
                step.transition_to(StepStatus.SKIPPED)
                return {"step_id": step.step_id, "status": "SKIPPED"}

        start_time = time.perf_counter()
        try:
            output = reg.handler(resolved_inputs, wf_ctx)
            if effective_deadline is not None and time.time() > effective_deadline:
                raise StepExecutionError(
                    f"Step '{step.step_id}' exceeded execution deadline of {effective_deadline}",
                    code="STEP_TIMEOUT",
                    retryable=False,
                )
            if not isinstance(output, dict):
                output = {"result": output}

            # Cache output in workflow context
            wf_ctx.step_outputs[step.step_id] = output
            output["_duration_ms"] = round((time.perf_counter() - start_time) * 1000, 2)
            return output
        except StepExecutionError:
            raise
        except Exception as e:
            logger.error("Execution error in step '%s' (%s): %s", step.step_id, step_type, e)
            raise StepExecutionError(
                f"Execution failed in step '{step.step_id}' ({step_type}): {e}",
                code="STEP_EXECUTION_FAILURE",
                retryable=reg.retry_safe,
            ) from e


class WorkflowEngine:
    """
    Primary orchestrator for DocAgent workflows.
    Compiles declarative workflows into TaskPlans and executes them via AgentCore runtime.
    """

    def __init__(
        self,
        task_repository: TaskRepository,
        document_repository: DocumentRepository | None = None,
        step_registry: StepRegistry | None = None,
    ) -> None:
        self.task_repo = task_repository
        self.doc_repo = document_repository or (
            task_repository if isinstance(task_repository, DocumentRepository) else None
        )
        self.step_registry = step_registry or get_default_step_registry()
        self.compiler = DAGCompiler(step_registry=self.step_registry)
        self.task_manager = TaskManager(self.task_repo)

    def load_workflow_file(self, path: str | Path) -> WorkflowDefinition:
        """Load and strictly validate a WorkflowDefinition from a YAML file."""
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Workflow file not found: {path}")
        content = p.read_text(encoding="utf-8")
        raw = yaml.safe_load(content)
        if not isinstance(raw, dict):
            raise ValueError(f"Workflow definition in {path} must be a YAML dictionary")
        return WorkflowDefinition.model_validate(raw)

    def load_workflow_yaml(self, yaml_content: str) -> WorkflowDefinition:
        """Load and strictly validate a WorkflowDefinition from a YAML string."""
        raw = yaml.safe_load(yaml_content)
        if not isinstance(raw, dict):
            raise ValueError("Workflow definition must be a YAML dictionary")
        return WorkflowDefinition.model_validate(raw)

    def compile_workflow(
        self,
        workflow: WorkflowDefinition,
        inputs: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> CompiledWorkflow:
        """Compile a WorkflowDefinition into a CompiledWorkflow."""
        return self.compiler.compile(workflow, inputs=inputs, task_id=task_id)

    def execute_workflow(
        self,
        workflow: WorkflowDefinition | CompiledWorkflow,
        inputs: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> Task:
        """
        Compile (if needed) and execute a workflow through AgentCore runtime.
        """
        user_inputs = inputs or {}

        # 1. Compile workflow if not already compiled
        if isinstance(workflow, CompiledWorkflow):
            compiled = workflow
        else:
            compiled = self.compile_workflow(workflow, inputs=user_inputs, task_id=task_id)

        w_def = compiled.workflow_definition

        # 2. Create Task in TaskManager
        objective = TaskObjective(
            description=f"Execute workflow '{w_def.name}' (v{w_def.version})",
            deliverable_format="structured_workflow_result",
        )
        context = TaskContext(
            document_ids=[user_inputs["document_id"]] if "document_id" in user_inputs else [],
            metadata={
                "workflow_id": w_def.workflow_id,
                "workflow_version": w_def.version,
                "workflow_hash": compiled.workflow_hash,
                **user_inputs,
            },
        )
        task = self.task_manager.create_task(objective, context=context)

        # 3. Attach pre-compiled TaskPlan to task in TaskManager
        plan = compiled.task_plan
        # Ensure task_id matches
        plan = plan.model_copy(update={"task_id": task.task_id})
        task.plan = plan
        self.task_repo.save_plan(plan)
        task = self.task_manager.accept_task(task.task_id)

        # 4. Prepare execution context and executor
        wf_ctx = WorkflowExecutionContext(
            task_id=task.task_id,
            workflow_id=w_def.workflow_id,
            inputs=user_inputs,
            repository=self.doc_repo,
        )
        step_executor = GovernedWorkflowStepExecutor(
            step_registry=self.step_registry,
            context=wf_ctx,
        )

        limits = RuntimeLimits(
            task_timeout_seconds=w_def.execution_policy.timeout_policy.workflow_timeout_seconds,
            step_timeout_seconds=w_def.execution_policy.timeout_policy.step_timeout_seconds,
            max_execution_steps=len(compiled.execution_order) * 3,
        )

        runtime = AgentRuntime(
            task_manager=self.task_manager,
            executor=step_executor,
            limits=limits,
        )

        # 5. Run the bounded execution loop
        executed_task = runtime.run_task(task.task_id)
        return executed_task

    def resume_workflow(self, task_id: str) -> Task:
        """Safely resume an interrupted workflow execution from its last checkpoint."""
        task = self.task_manager.get_task_or_raise(task_id)
        w_id = task.context.metadata.get("workflow_id", "resumed_workflow")

        wf_ctx = WorkflowExecutionContext(
            task_id=task_id,
            workflow_id=w_id,
            inputs=task.context.metadata,
            repository=self.doc_repo,
        )
        step_executor = GovernedWorkflowStepExecutor(
            step_registry=self.step_registry,
            context=wf_ctx,
        )

        runtime = AgentRuntime(
            task_manager=self.task_manager,
            executor=step_executor,
        )

        return runtime.resume_task(task_id)

    def cancel_workflow(self, task_id: str, reason: str = "User requested cancellation") -> Task:
        """Cancel an in-flight workflow."""
        return self.task_manager.cancel_task(task_id, reason=reason)
