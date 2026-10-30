"""Step Execution Interfaces and Deterministic Executor for DocAgent.

Defines the StepExecutor contract and a deterministic, pure-Python execution adapter
for test and foundation operations without external dependencies or shell access.
"""

import time
from abc import ABC, abstractmethod
from typing import Any

from docagent.agent_core.domain import PlanStep, TaskError


class StepExecutionError(Exception):
    """Raised when execution of a plan step fails."""

    def __init__(
        self,
        message: str,
        code: str = "EXECUTION_FAILURE",
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.details = details or {}

    def to_task_error(self, step_id: str) -> TaskError:
        """Convert this execution exception to a domain TaskError."""
        return TaskError(
            code=self.code,
            message=str(self),
            details=self.details,
            step_id=step_id,
            retryable=self.retryable,
        )


class StepExecutor(ABC):
    """Abstract interface for executing individual plan steps."""

    @abstractmethod
    def execute(
        self,
        step: PlanStep,
        context: dict[str, Any],
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Execute a plan step within the provided cumulative context dictionary and deadline."""
        ...


class DeterministicStepExecutor(StepExecutor):
    """Deterministic step executor providing test operations for Phase 1A."""

    def __init__(self) -> None:
        # Tracks invocation count per step_id for simulated transient failure tests
        self.invocation_counts: dict[str, int] = {}

    def execute(
        self,
        step: PlanStep,
        context: dict[str, Any],
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Execute step based on its operation type deterministically with deadline awareness."""
        if deadline is not None and time.time() >= deadline:
            raise StepExecutionError(
                f"Step '{step.step_id}' exceeded execution deadline before dispatch",
                code="STEP_TIMEOUT",
                retryable=False,
            )

        start_time = time.perf_counter()
        count = self.invocation_counts.get(step.step_id, 0) + 1
        self.invocation_counts[step.step_id] = count

        op = step.operation

        if op == "return_predefined":
            output = step.parameters.get("predefined_result", {"status": "ok"})
            return {"step_id": step.step_id, "result": output}

        elif op == "simulate_delay":
            delay = float(step.parameters.get("delay_seconds", 0.05))
            if deadline is not None:
                remaining = deadline - time.time()
                if delay > remaining:
                    time.sleep(max(0.0, remaining))
                    raise StepExecutionError(
                        f"Step '{step.step_id}' exceeded execution deadline of {deadline}",
                        code="STEP_TIMEOUT",
                        retryable=False,
                    )
            time.sleep(delay)
            return {"step_id": step.step_id, "delayed_seconds": delay}

        elif op == "validate_input":
            required = step.parameters.get("required_keys", [])
            missing = [k for k in required if k not in context and k not in step.parameters]
            if missing:
                raise StepExecutionError(
                    f"Validation failed: missing required inputs: {missing}",
                    code="VALIDATION_FAILED",
                    retryable=False,
                    details={"missing_keys": missing},
                )
            return {"step_id": step.step_id, "validated": True, "keys": required}

        elif op == "transform":
            action = step.parameters.get("action", "uppercase")
            if action == "normalize_summary":
                desc = step.parameters.get("task_description") or context.get(
                    "task_description", ""
                )
                return {
                    "step_id": step.step_id,
                    "normalized_description": str(desc).strip().upper(),
                    "word_count": len(str(desc).split()),
                }
            elif action == "calculate_sum":
                numbers = step.parameters.get("numbers", [1, 2, 3])
                return {"step_id": step.step_id, "sum": sum(numbers)}
            else:
                return {"step_id": step.step_id, "action": action, "status": "transformed"}

        elif op == "produce_output":
            fmt = step.parameters.get("deliverable_format", "json")
            return {
                "step_id": step.step_id,
                "format": fmt,
                "summary": f"Task execution verified and compiled in {fmt} format.",
                "timestamp_ms": int((time.perf_counter() - start_time) * 1000),
            }

        elif op == "simulate_failure":
            fail_times = step.parameters.get("fail_times", 1)
            retryable = step.parameters.get("retryable", True)
            if count <= fail_times:
                raise StepExecutionError(
                    f"Simulated failure on attempt {count} of {fail_times}",
                    code="SIMULATED_FAILURE",
                    retryable=retryable,
                    details={"attempt": count, "fail_times": fail_times},
                )
            return {
                "step_id": step.step_id,
                "status": "succeeded_after_retries",
                "total_attempts": count,
            }

        else:
            raise StepExecutionError(
                f"Unsupported operation: '{op}'",
                code="UNKNOWN_OPERATION",
                retryable=False,
            )
