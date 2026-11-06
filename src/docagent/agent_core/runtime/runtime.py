"""Agent Core Runtime and Bounded Execution Loop.

Orchestrates the lifecycle of an autonomous task through intent planning,
dependency-aware step dispatch, bounded execution looping, error handling,
retries, checkpointing, and safe resumption without duplicate executions.
"""

import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from docagent.agent_core.domain import (
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskError,
    TaskEvent,
    TaskResult,
    TaskStatus,
)
from docagent.agent_core.execution_loop.executor import (
    DeterministicStepExecutor,
    StepExecutor,
)
from docagent.agent_core.planning.planner import DeterministicPlanner, Planner, PlanValidator
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.repository import TaskRepository

logger = logging.getLogger("docagent.agent_core.runtime")


class ExecutionLimitExceededError(RuntimeError):
    """Raised when runtime execution bounds (steps, timeout, consecutive errors) are breached."""

    def __init__(self, message: str, limit_type: str) -> None:
        super().__init__(message)
        self.limit_type = limit_type


class RuntimeLimits(BaseModel):
    """Configurable execution constraints for the bounded agent loop."""

    max_execution_steps: int = Field(default=25, ge=1)
    task_timeout_seconds: float = Field(default=300.0, gt=0.0)
    step_timeout_seconds: float = Field(default=60.0, gt=0.0)
    consecutive_failures_before_pause: int = Field(default=3, ge=1)
    max_retries_per_step: int = Field(default=2, ge=0)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RuntimeLimits":
        """Load and validate RuntimeLimits from a YAML configuration file."""
        config_path = Path(path)
        if not config_path.is_file():
            raise FileNotFoundError(f"Runtime limits config not found: {config_path}")

        with config_path.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        if not isinstance(raw, dict):
            raise ValueError(f"Invalid YAML config format in {config_path}: expected dictionary")

        loop = raw.get("loop_limits") or {}
        tools = raw.get("tool_limits") or {}
        retry = raw.get("retry_policy") or {}

        if not isinstance(loop, dict) or not isinstance(tools, dict) or not isinstance(retry, dict):
            raise ValueError(f"Invalid YAML schema in {config_path}: expected dictionary sections")

        return cls(
            max_execution_steps=loop.get("max_iterations_per_task", 25),
            task_timeout_seconds=float(loop.get("task_timeout_seconds", 300.0)),
            step_timeout_seconds=float(loop.get("step_timeout_seconds", 60.0)),
            consecutive_failures_before_pause=tools.get(
                "consecutive_tool_failures_before_pause", 3
            ),
            max_retries_per_step=retry.get("max_retries", 2),
        )


class AgentRuntime:
    """Bounded autonomous runtime engine for DocAgent tasks."""

    def __init__(
        self,
        task_manager: TaskManager,
        planner: Planner | None = None,
        executor: StepExecutor | None = None,
        limits: RuntimeLimits | None = None,
    ) -> None:
        self.task_manager = task_manager
        self.repository: TaskRepository = task_manager.repository
        self.events: EventRecorder = task_manager.events
        self.planner: Planner = planner or DeterministicPlanner()
        self.executor: StepExecutor = executor or DeterministicStepExecutor()
        self.limits: RuntimeLimits = limits or RuntimeLimits()

    def run_task(self, task_id: str) -> Task:
        """Execute a task from its current state through planning, execution, and completion."""
        task = self.task_manager.get_task_or_raise(task_id)

        # 1. Accept task if newly created
        if task.status == TaskStatus.CREATED:
            task = self.task_manager.accept_task(task_id)

        # 2. Plan task if accepted and no plan exists
        if task.status == TaskStatus.ACCEPTED:
            task = self._plan_task(task)

        # 3. Transition to RUNNING
        if task.status in (TaskStatus.READY, TaskStatus.PAUSED, TaskStatus.WAITING_FOR_APPROVAL):
            task = self.task_manager.update_status(
                task_id,
                TaskStatus.RUNNING,
                reason="Starting or resuming bounded execution loop",
            )

        if task.status != TaskStatus.RUNNING:
            return task

        # 4. Execute the bounded execution loop
        return self._execution_loop(task)

    def resume_task(self, task_id: str) -> Task:
        """Safely resume an interrupted task after application restart or pause."""
        task = self.task_manager.get_task_or_raise(task_id)

        if task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED):
            return task

        # Recover any steps that were left RUNNING when the process was interrupted
        if task.plan:
            for step in task.plan.steps:
                if step.status == StepStatus.RUNNING:
                    # Deterministic steps can safely be reset to READY
                    step.transition_to(StepStatus.READY)
                    self.repository.update_step_status(
                        step.step_id, StepStatus.READY, retry_count=step.retry_count
                    )

        self.events.record(
            task_id=task_id,
            event_type=EventTypes.TASK_RESUMED,
            payload={"action": "resuming_incomplete_steps"},
        )

        return self.run_task(task_id)

    def _plan_task(self, task: Task) -> Task:
        """Orchestrate plan generation, validation, and persistence."""
        self.task_manager.update_status(
            task.task_id, TaskStatus.PLANNING, reason="Generating execution plan"
        )
        self.events.record(task_id=task.task_id, event_type=EventTypes.PLANNING_STARTED)

        try:
            plan = self.planner.create_plan(task)
            PlanValidator.validate_or_raise(plan)
            self.repository.save_plan(plan)
            task.plan = plan
            self.events.record(
                task_id=task.task_id,
                event_type=EventTypes.PLANNING_COMPLETED,
                payload={"plan_id": plan.plan_id, "step_count": len(plan.steps)},
            )
            return self.task_manager.update_status(
                task.task_id, TaskStatus.READY, reason="Plan generated and validated"
            )
        except Exception as e:
            error = TaskError(code="PLANNING_FAILED", message=str(e), retryable=False)
            task.errors.append(error)
            self.task_manager.update_status(
                task.task_id, TaskStatus.FAILED, reason=f"Planning failed: {e}"
            )
            raise

    def _execution_loop(self, task: Task) -> Task:
        """Bounded loop executing eligible steps according to DAG dependencies."""
        assert task.plan is not None, "Execution loop requires a validated plan"
        plan = task.plan

        start_time = time.time()
        step_iterations = 0
        consecutive_failures = 0

        # Build cumulative context from task inputs and completed step outputs
        context: dict[str, Any] = {
            "task_id": task.task_id,
            "objective_description": task.objective.description,
            "deliverable_format": task.objective.deliverable_format,
            **task.context.metadata,
        }

        # Populate outputs from any previously completed steps (for resumption)
        for s in plan.steps:
            if s.status == StepStatus.COMPLETED and s.execution_history:
                last_exec = s.execution_history[-1]
                if last_exec.output:
                    context.update(last_exec.output)

        while True:
            # Check for external cancellation
            fresh_task = self.task_manager.get_task(task.task_id)
            if fresh_task and fresh_task.status == TaskStatus.CANCELLED:
                return fresh_task

            # Check timeout limit
            elapsed = time.time() - start_time
            if elapsed > self.limits.task_timeout_seconds:
                return self._fail_task(
                    task,
                    code="TIMEOUT_EXCEEDED",
                    message=f"Task exceeded maximum timeout of {self.limits.task_timeout_seconds}s",
                )

            # Check iteration limit
            if step_iterations >= self.limits.max_execution_steps:
                return self._fail_task(
                    task,
                    code="MAX_STEPS_EXCEEDED",
                    message=(
                        f"Task exceeded maximum step limit of {self.limits.max_execution_steps}"
                    ),
                )

            # Check consecutive failure limit
            if consecutive_failures >= self.limits.consecutive_failures_before_pause:
                return self._fail_task(
                    task,
                    code="CONSECUTIVE_FAILURES_EXCEEDED",
                    message=f"Task aborted after {consecutive_failures} consecutive step failures",
                )

            # Find eligible steps (prerequisites met and not yet completed/failed)
            eligible_steps = self._get_eligible_steps(plan)

            if not eligible_steps:
                # No steps can currently execute; check termination conditions
                all_completed = all(s.status in (StepStatus.COMPLETED, StepStatus.SKIPPED) for s in plan.steps)
                any_failed = any(s.status == StepStatus.FAILED for s in plan.steps)

                if all_completed:
                    return self._complete_task(task, context)
                elif any_failed:
                    return self._fail_task(
                        task,
                        code="PLAN_EXECUTION_FAILED",
                        message="One or more plan steps failed and exhausted retries",
                    )
                else:
                    # Deadlock / unresolvable dependency state
                    return self._fail_task(
                        task,
                        code="DEPENDENCY_DEADLOCK",
                        message="No steps are eligible to execute, but plan is incomplete",
                    )

            # Dispatch next eligible step
            step = eligible_steps[0]
            step_iterations += 1

            now = time.time()
            step_deadline = now + self.limits.step_timeout_seconds
            task_deadline = start_time + self.limits.task_timeout_seconds
            effective_deadline = min(step_deadline, task_deadline)

            success = self._execute_step(task, step, context, deadline=effective_deadline)
            if success:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                fresh_task = self.task_manager.get_task(task.task_id)
                if fresh_task and fresh_task.status in (
                    TaskStatus.WAITING_FOR_APPROVAL,
                    TaskStatus.PAUSED,
                ):
                    return fresh_task

            # Update progress
            completed_count = sum(1 for s in plan.steps if s.status in (StepStatus.COMPLETED, StepStatus.SKIPPED))
            progress = (completed_count / len(plan.steps)) * 100.0
            self.task_manager.update_progress(task.task_id, progress)

            # Save checkpoint
            self.task_manager.save_checkpoint(
                task_id=task.task_id,
                description=f"Executed step {step.step_id} ({step.name})",
                step_id=step.step_id,
            )

    def _get_eligible_steps(self, plan: Any) -> list[PlanStep]:
        """Return steps whose prerequisite dependencies are all COMPLETED or SKIPPED."""
        completed_step_ids = {s.step_id for s in plan.steps if s.status in (StepStatus.COMPLETED, StepStatus.SKIPPED)}
        eligible: list[PlanStep] = []

        for step in plan.steps:
            if step.status in (StepStatus.PENDING, StepStatus.READY) and all(
                dep in completed_step_ids for dep in step.dependencies
            ):
                if step.status == StepStatus.PENDING:
                    step.transition_to(StepStatus.READY)
                    self.repository.update_step_status(step.step_id, StepStatus.READY)
                eligible.append(step)

        return eligible

    def _execute_step(
        self,
        task: Task,
        step: PlanStep,
        context: dict[str, Any],
        deadline: float | None = None,
    ) -> bool:
        """Execute an individual plan step, recording executions, errors, and retries."""
        if step.status == StepStatus.PENDING:
            step.transition_to(StepStatus.READY)
            self.repository.update_step_status(step.step_id, StepStatus.READY)

        step.transition_to(StepStatus.RUNNING)
        self.repository.update_step_status(
            step.step_id, StepStatus.RUNNING, retry_count=step.retry_count
        )
        self.events.record(
            task_id=task.task_id,
            event_type=EventTypes.STEP_STARTED,
            payload={"step_id": step.step_id, "name": step.name, "operation": step.operation},
        )

        exec_start = time.perf_counter()
        attempt_num = step.retry_count + 1
        started_at = datetime.now(UTC)

        try:
            output = self.executor.execute(step, context, deadline=deadline)
            duration_ms = (time.perf_counter() - exec_start) * 1000.0
            completed_at = datetime.now(UTC)

            final_status = step.status if step.status == StepStatus.SKIPPED else StepStatus.COMPLETED
            execution = StepExecution(
                step_id=step.step_id,
                attempt_number=attempt_num,
                started_at=started_at,
                completed_at=completed_at,
                status=final_status,
                output=output,
                duration_ms=duration_ms,
            )
            step.execution_history.append(execution)
            if step.status != StepStatus.SKIPPED:
                step.transition_to(StepStatus.COMPLETED)

            event = TaskEvent(
                task_id=task.task_id,
                event_type=EventTypes.STEP_COMPLETED if final_status == StepStatus.COMPLETED else "STEP_SKIPPED",
                payload={"step_id": step.step_id, "duration_ms": duration_ms, "status": final_status.value},
            )
            self.repository.save_step_completion(execution, step, event)

            # Accumulate step output into execution context
            context.update(output)

            log_entry = {
                "timestamp": event.timestamp.isoformat(),
                "event_type": event.event_type,
                "task_id": event.task_id,
                "correlation_id": event.correlation_id,
                "payload": event.payload,
            }
            logger.info("AUDIT_EVENT: %s", json.dumps(log_entry))
            return True

        except Exception as e:
            duration_ms = (time.perf_counter() - exec_start) * 1000.0
            completed_at = datetime.now(UTC)

            retryable = getattr(e, "retryable", False)
            error_code = getattr(e, "code", "STEP_ERROR")
            task_error = TaskError(
                code=error_code,
                message=str(e),
                step_id=step.step_id,
                retryable=retryable,
            )

            execution = StepExecution(
                step_id=step.step_id,
                attempt_number=attempt_num,
                started_at=started_at,
                completed_at=completed_at,
                status=StepStatus.FAILED,
                error=task_error,
                duration_ms=duration_ms,
            )
            step.execution_history.append(execution)
            self.repository.save_step_execution(execution)

            if error_code == "APPROVAL_REQUIRED":
                # Step requires human approval: do not increment step retry count or exhaust retries
                step.transition_to(StepStatus.READY)
                self.repository.update_step_status(
                    step.step_id, StepStatus.READY, retry_count=step.retry_count
                )
                self.task_manager.update_status(
                    task.task_id,
                    TaskStatus.WAITING_FOR_APPROVAL,
                    reason=f"Step '{step.step_id}' paused awaiting human approval",
                )
                return False

            step.retry_count += 1

            if retryable and step.retry_count <= min(
                step.max_retries, self.limits.max_retries_per_step
            ):
                # Reset step to READY for next loop attempt
                step.transition_to(StepStatus.READY)
                self.repository.update_step_status(
                    step.step_id, StepStatus.READY, retry_count=step.retry_count
                )
                self.events.record(
                    task_id=task.task_id,
                    event_type=EventTypes.RETRY_ATTEMPT,
                    payload={
                        "step_id": step.step_id,
                        "retry_count": step.retry_count,
                        "error": str(e),
                    },
                )
            else:
                step.transition_to(StepStatus.FAILED)
                self.repository.update_step_status(
                    step.step_id, StepStatus.FAILED, retry_count=step.retry_count
                )
                task.errors.append(task_error)
                self.events.record(
                    task_id=task.task_id,
                    event_type=EventTypes.STEP_FAILED,
                    payload={"step_id": step.step_id, "error": str(e), "exhausted_retries": True},
                )

            return False

    def _complete_task(self, task: Task, context: dict[str, Any]) -> Task:
        """Evaluate completion criteria and finalize task."""
        result = TaskResult(
            task_id=task.task_id,
            status=TaskStatus.COMPLETED,
            output=context,
            summary="All steps successfully executed and validated.",
            artifacts=[],
            completed_at=datetime.now(UTC),
        )
        task.result = result
        task.progress_percent = 100.0
        self.repository.save_task(task)
        return self.task_manager.update_status(
            task.task_id, TaskStatus.COMPLETED, reason="Task completion criteria met"
        )

    def _fail_task(self, task: Task, code: str, message: str) -> Task:
        """Record fatal task error and transition task to FAILED status."""
        error = TaskError(code=code, message=message, retryable=False)
        task.errors.append(error)
        self.repository.save_task(task)
        return self.task_manager.update_status(task.task_id, TaskStatus.FAILED, reason=message)
