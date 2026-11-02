"""Stage Executor for Governed Pipeline Operations (Phase 2E).

Enforces required input validation, timeout deadlines, exponential backoff retries,
failure isolation, and safe context population via governed ToolExecutionEngine.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from docagent.document_intelligence.pipeline.exceptions import (
    MissingInputError,
    PipelineCancelledError,
    StageExecutionError,
    StageTimeoutError,
)
from docagent.document_intelligence.pipeline.models import (
    PipelineStageDefinition,
    StageExecution,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.observability.events import EventRecorder, EventTypes
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolResult

logger = logging.getLogger("docagent.document_intelligence.pipeline.stage_executor")


class StageExecutor:
    """Executes a single pipeline stage within security, timeout, and retry constraints."""

    def __init__(
        self,
        execution_engine: ToolExecutionEngine,
        stage_registry: StageRegistry | None = None,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.engine = execution_engine
        self.registry = stage_registry or StageRegistry()
        self.recorder = event_recorder

    def execute_stage(
        self,
        stage_def: PipelineStageDefinition,
        context: PipelineContext,
    ) -> StageExecution:
        """Execute a single pipeline stage, handling conditions, validation, and retries."""
        # 1. Check cooperative cancellation
        if context.is_cancelled():
            return StageExecution(
                stage_id=stage_def.stage_id,
                stage_name=stage_def.name,
                status=StageStatus.CANCELLED,
                tool_id=stage_def.tool_id,
                error_message="Stage cancelled prior to execution",
            )

        # 2. Evaluate stage condition
        if stage_def.condition is not None:
            snapshot = context.get_snapshot()
            should_run = stage_def.condition.evaluate(snapshot)
            if not should_run:
                logger.info(
                    "Skipping stage '%s' (%s): condition not satisfied",
                    stage_def.stage_id,
                    stage_def.name,
                )
                if self.recorder and context.task_id:
                    self.recorder.record(
                        task_id=context.task_id,
                        event_type=EventTypes.STAGE_SKIPPED,
                        payload={"stage_id": stage_def.stage_id, "reason": "condition_not_met"},
                    )
                return StageExecution(
                    stage_id=stage_def.stage_id,
                    stage_name=stage_def.name,
                    status=StageStatus.SKIPPED,
                    tool_id=stage_def.tool_id,
                    metadata={"reason": "condition_unmet"},
                )

        # 3. Validate required inputs
        missing = [inp for inp in stage_def.required_inputs if not context.has(inp)]
        if missing:
            msg = f"Stage '{stage_def.stage_id}' missing required inputs: {missing}"
            logger.error(msg)
            raise MissingInputError(
                msg, details={"stage_id": stage_def.stage_id, "missing": missing}
            )

        # 4. Construct tool parameters
        params = self.registry.build_parameters(context, stage_def)

        # 5. Execute with retry loop
        start_time = datetime.now(UTC)
        start_mono = time.monotonic()
        timeout = stage_def.timeout_seconds
        deadline_mono = start_mono + timeout
        epoch_deadline = time.time() + timeout

        if self.recorder and context.task_id:
            self.recorder.record(
                task_id=context.task_id,
                event_type=EventTypes.STAGE_STARTED,
                payload={"stage_id": stage_def.stage_id, "tool_id": stage_def.tool_id},
            )

        last_error: Exception | None = None
        attempt = 0
        tool_result: ToolResult | None = None

        while attempt <= stage_def.retry_limit:
            # Check cancellation between retries
            if context.is_cancelled():
                raise PipelineCancelledError(
                    f"Execution cancelled during stage '{stage_def.stage_id}'"
                )

            # Check timeout deadline
            now_mono = time.monotonic()
            if now_mono >= deadline_mono:
                raise StageTimeoutError(
                    f"Stage '{stage_def.stage_id}' exceeded timeout of {timeout}s",
                    stage_id=stage_def.stage_id,
                )

            try:
                logger.debug(
                    "Executing stage '%s' (tool: %s, attempt: %d)",
                    stage_def.stage_id,
                    stage_def.tool_id,
                    attempt,
                )
                tool_result = self.engine.execute_tool(
                    stage_def.tool_id, parameters=params, deadline=epoch_deadline
                )

                if tool_result.success:
                    break

                # Tool returned explicit failure
                last_error = ValueError(tool_result.error or "Tool execution reported failure")
            except Exception as e:
                last_error = e

            attempt += 1
            if attempt <= stage_def.retry_limit:
                backoff = min(0.05 * (2 ** (attempt - 1)), 1.0)
                logger.warning(
                    "Stage '%s' attempt %d failed: %s. Retrying in %.2fs",
                    stage_def.stage_id,
                    attempt,
                    last_error,
                    backoff,
                )
                if self.recorder and context.task_id:
                    self.recorder.record(
                        task_id=context.task_id,
                        event_type=EventTypes.RETRY_ATTEMPT,
                        payload={
                            "stage_id": stage_def.stage_id,
                            "attempt": attempt,
                            "error": str(last_error),
                        },
                    )
                time.sleep(backoff)

        end_time = datetime.now(UTC)
        duration = max(0.0, time.monotonic() - start_mono)

        # 6. Evaluate final outcome
        if tool_result is not None and tool_result.success:
            # Unpack tool output dictionary into context
            out_dict = tool_result.output if isinstance(tool_result.output, dict) else {}
            self.registry.map_output(out_dict, context, stage_def)

            if self.recorder and context.task_id:
                self.recorder.record(
                    task_id=context.task_id,
                    event_type=EventTypes.STAGE_COMPLETED,
                    payload={"stage_id": stage_def.stage_id, "duration_seconds": duration},
                )

            return StageExecution(
                stage_id=stage_def.stage_id,
                stage_name=stage_def.name,
                status=StageStatus.COMPLETED,
                start_time=start_time,
                end_time=end_time,
                duration_seconds=duration,
                retry_count=attempt,
                tool_id=stage_def.tool_id,
                input_keys=stage_def.required_inputs + stage_def.optional_inputs,
                output_keys=stage_def.output_keys,
                metadata={"tool_execution_time": tool_result.duration_ms / 1000.0},
            )

        # Execution failed
        err_msg = str(last_error) if last_error else "Unknown stage execution failure"
        logger.error(
            "Stage '%s' failed after %d attempts: %s", stage_def.stage_id, attempt, err_msg
        )

        if self.recorder and context.task_id:
            self.recorder.record(
                task_id=context.task_id,
                event_type=EventTypes.STAGE_FAILED,
                payload={
                    "stage_id": stage_def.stage_id,
                    "error": err_msg,
                    "optional": stage_def.optional,
                },
            )

        failed_execution = StageExecution(
            stage_id=stage_def.stage_id,
            stage_name=stage_def.name,
            status=StageStatus.FAILED,
            start_time=start_time,
            end_time=end_time,
            duration_seconds=duration,
            retry_count=attempt,
            tool_id=stage_def.tool_id,
            error_message=err_msg,
        )

        if stage_def.optional:
            logger.warning(
                "Stage '%s' is optional; pipeline will continue with partial results",
                stage_def.stage_id,
            )
            return failed_execution

        raise StageExecutionError(
            err_msg, stage_id=stage_def.stage_id, details={"retry_count": attempt}
        )
