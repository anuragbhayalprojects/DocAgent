"""
Unit Tests for Governed Workflow Execution Engine, Runtime, and Lifecycle (Phase 2A).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from docagent.agent_core.domain import (
    StepStatus,
    TaskObjective,
    TaskStatus,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.workflows.contracts import (
    CapabilityClassification,
    FailureAction,
    RetryPolicy,
    SideEffectClassification,
    StepDefinition,
    TimeoutPolicy,
    WorkflowDefinition,
)
from docagent.workflows.execution import (
    WorkflowEngine,
    WorkflowExecutionContext,
)
from docagent.workflows.registry import StepRegistration, StepRegistry


class TestWorkflowExecution:
    """Verifies end-to-end execution, retries, failure handling, timeouts, and resumption."""

    @pytest.fixture
    def test_env(self, tmp_path: Path):
        repo = SQLiteTaskRepository(tmp_path / "wf_exec.db")
        registry = StepRegistry()

        # Step: Adder
        def adder_handler(inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
            a = int(inputs.get("a", 0))
            b = int(inputs.get("b", 0))
            return {"sum": a + b}

        registry.register(
            StepRegistration(
                step_type="adder",
                version="1.0.0",
                capability=CapabilityClassification.TRANSFORMATION,
                side_effect=SideEffectClassification.READ_ONLY,
                handler=adder_handler,
            )
        )

        # Step: Flaky (fails N times before succeeding)
        flaky_counts: dict[str, int] = {}

        def flaky_handler(inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
            step_id = inputs.get("step_id", "default")
            fail_times = int(inputs.get("fail_times", 1))
            current = flaky_counts.get(step_id, 0)
            flaky_counts[step_id] = current + 1
            if current < fail_times:
                raise RuntimeError(f"Simulated transient error attempt {current + 1}")
            return {"status": "recovered", "attempts": current + 1}

        registry.register(
            StepRegistration(
                step_type="flaky",
                version="1.0.0",
                capability=CapabilityClassification.TRANSFORMATION,
                side_effect=SideEffectClassification.READ_ONLY,
                retry_safe=True,
                handler=flaky_handler,
            )
        )

        # Step: Slow
        def slow_handler(inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
            sleep_sec = float(inputs.get("sleep", 0.5))
            time.sleep(sleep_sec)
            return {"slept": sleep_sec}

        registry.register(
            StepRegistration(
                step_type="slow",
                version="1.0.0",
                capability=CapabilityClassification.TRANSFORMATION,
                side_effect=SideEffectClassification.READ_ONLY,
                handler=slow_handler,
            )
        )

        engine = WorkflowEngine(task_repository=repo, step_registry=registry)
        return {"repo": repo, "registry": registry, "engine": engine, "tmp_path": tmp_path}

    def test_successful_linear_execution_with_parameter_passing(self, test_env) -> None:
        """Step outputs are passed to downstream step inputs via expression interpolation."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_linear_math",
            name="Linear Math Pipeline",
            steps=[
                StepDefinition(
                    step_id="add1",
                    step_type="adder",
                    inputs={"a": "${inputs.start_val}", "b": 10},
                    dependencies=[],
                ),
                StepDefinition(
                    step_id="add2",
                    step_type="adder",
                    inputs={"a": "${steps.add1.outputs.sum}", "b": 20},
                    dependencies=["add1"],
                ),
            ],
        )

        task = engine.execute_workflow(wf, inputs={"start_val": 5})
        assert task.status == TaskStatus.COMPLETED
        assert task.plan is not None
        assert all(s.status == StepStatus.COMPLETED for s in task.plan.steps)

        # Verify step outputs in execution history
        step2 = task.plan.get_step("add2")
        assert step2 is not None
        assert step2.execution_history[-1].output == {"sum": 35, "_duration_ms": pytest.approx(1.0, abs=100.0)}

    def test_step_retry_succeeds_after_transient_failure(self, test_env) -> None:
        """Step fails once, retries, and succeeds within max_retries limit."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_flaky_recovery",
            name="Flaky Recovery Pipeline",
            steps=[
                StepDefinition(
                    step_id="flaky_step",
                    step_type="flaky",
                    inputs={"step_id": "flaky_step", "fail_times": 1},
                    retry_policy=RetryPolicy(max_retries=2, initial_delay_seconds=0.01),
                    dependencies=[],
                ),
            ],
        )

        task = engine.execute_workflow(wf)
        assert task.status == TaskStatus.COMPLETED
        step = task.plan.get_step("flaky_step")
        assert step is not None
        assert step.status == StepStatus.COMPLETED
        assert step.retry_count == 1
        assert len(step.execution_history) == 2
        assert step.execution_history[0].status == StepStatus.FAILED
        assert step.execution_history[1].status == StepStatus.COMPLETED

    def test_retry_exhaustion_fails_workflow(self, test_env) -> None:
        """Step fails more times than max_retries, leading to task failure."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_retry_exhaust",
            name="Retry Exhaustion Pipeline",
            steps=[
                StepDefinition(
                    step_id="flaky_step_fatal",
                    step_type="flaky",
                    inputs={"step_id": "flaky_step_fatal", "fail_times": 5},
                    retry_policy=RetryPolicy(max_retries=1, initial_delay_seconds=0.01),
                    dependencies=[],
                    on_failure=FailureAction.FAIL_WORKFLOW,
                ),
            ],
        )

        task = engine.execute_workflow(wf)
        assert task.status == TaskStatus.FAILED
        step = task.plan.get_step("flaky_step_fatal")
        assert step is not None
        assert step.status == StepStatus.FAILED
        assert step.retry_count >= 1

    def test_step_timeout_enforcement(self, test_env) -> None:
        """Step that exceeds timeout limit fails with STEP_TIMEOUT."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_timeout",
            name="Timeout Pipeline",
            steps=[
                StepDefinition(
                    step_id="slow_step",
                    step_type="slow",
                    inputs={"sleep": 0.5},
                    timeout_seconds=0.05,  # Very short deadline
                    retry_policy=RetryPolicy(max_retries=0),
                    dependencies=[],
                ),
            ],
        )

        task = engine.execute_workflow(wf)
        assert task.status == TaskStatus.FAILED
        step = task.plan.get_step("slow_step")
        assert step is not None
        assert step.status == StepStatus.FAILED
        last_error = step.execution_history[-1].error
        assert last_error is not None
        assert last_error.code == "STEP_TIMEOUT"

    def test_step_condition_skipping(self, test_env) -> None:
        """Step with false condition is skipped without failing the workflow."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_conditional",
            name="Conditional Pipeline",
            steps=[
                StepDefinition(
                    step_id="s1",
                    step_type="adder",
                    inputs={"a": 5, "b": 5},
                    dependencies=[],
                ),
                StepDefinition(
                    step_id="s2_skipped",
                    step_type="adder",
                    condition="${inputs.enable_step2}",
                    inputs={"a": 1, "b": 1},
                    dependencies=["s1"],
                ),
            ],
        )

        task = engine.execute_workflow(wf, inputs={"enable_step2": False})
        assert task.status == TaskStatus.COMPLETED
        s2 = task.plan.get_step("s2_skipped")
        assert s2 is not None
        assert s2.status == StepStatus.SKIPPED

    def test_workflow_cancellation(self, test_env) -> None:
        """Cancelling a workflow sets status to CANCELLED and stops execution."""
        engine = test_env["engine"]
        wf = WorkflowDefinition(
            workflow_id="wf_cancel",
            name="Cancellation Pipeline",
            steps=[
                StepDefinition(step_id="s1", step_type="adder", inputs={"a": 1, "b": 1}),
            ],
        )

        task = engine.task_manager.create_task(
            objective=TaskObjective(description="Cancellation test objective")
        )
        cancelled_task = engine.cancel_workflow(task.task_id, reason="User cancelled")
        assert cancelled_task.status == TaskStatus.CANCELLED

    def test_workflow_crash_resumption(self, test_env) -> None:
        """Interrupted workflow safely resumes from last uncompleted step without re-running finished steps."""
        engine = test_env["engine"]
        repo = test_env["repo"]

        wf = WorkflowDefinition(
            workflow_id="wf_resume",
            name="Resumption Pipeline",
            steps=[
                StepDefinition(step_id="step1", step_type="adder", inputs={"a": 10, "b": 10}, dependencies=[]),
                StepDefinition(step_id="step2", step_type="adder", inputs={"a": 20, "b": 20}, dependencies=["step1"]),
            ],
        )

        # 1. Compile and create task
        compiled = engine.compile_workflow(wf)
        task = engine.task_manager.create_task(
            objective=TaskObjective(description="Resumption test objective")
        )
        task.plan = compiled.task_plan.model_copy(update={"task_id": task.task_id})
        repo.save_plan(task.plan)
        task = engine.task_manager.accept_task(task.task_id)

        # 2. Simulate step1 completed, step2 still pending (or was running when process crashed)
        task.plan.steps[0].status = StepStatus.COMPLETED
        repo.update_step_status(task.plan.steps[0].step_id, StepStatus.COMPLETED)
        repo.update_step_status(task.plan.steps[1].step_id, StepStatus.RUNNING)

        # 3. Resume workflow
        resumed_task = engine.resume_workflow(task.task_id)
        assert resumed_task.status == TaskStatus.COMPLETED
        assert resumed_task.plan.steps[0].status == StepStatus.COMPLETED
        assert resumed_task.plan.steps[1].status == StepStatus.COMPLETED
