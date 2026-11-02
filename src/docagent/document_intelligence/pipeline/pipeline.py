"""Document Intelligence Pipeline Execution Engine (Phase 2E).

Orchestrates sequential and conditional stage dispatch, failure isolation,
partial completion tracking, resource metrics recording, and repository checkpointing.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

from docagent.document_intelligence.pipeline.exceptions import (
    PipelineCancelledError,
)
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineExecution,
    PipelineMetrics,
    PipelineStatus,
    StageExecution,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.repository import DocumentJobRecord, DocumentRepository

logger = logging.getLogger("docagent.document_intelligence.pipeline.engine")


class DocumentIntelligencePipeline:
    """Executes a configured PipelineDefinition through a governed StageExecutor."""

    def __init__(
        self,
        definition: PipelineDefinition,
        stage_executor: StageExecutor,
        repository: DocumentRepository | None = None,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.definition = definition
        self.executor = stage_executor
        self.repository = repository
        self.recorder = event_recorder

    def execute(self, context: PipelineContext, resume: bool = False) -> PipelineExecution:
        """Run the end-to-end document intelligence pipeline with optional crash resumption."""
        start_time = datetime.now(UTC)
        start_mono = time.monotonic()
        task_id = context.task_id
        should_resume = resume or bool(context.get("resume", False))

        logger.info(
            "Starting pipeline '%s' (v%s) [execution_id=%s, task_id=%s, resume=%s]",
            self.definition.pipeline_id,
            self.definition.version,
            context.execution_id,
            task_id,
            should_resume,
        )

        if self.recorder and task_id:
            self.recorder.record(
                task_id=task_id,
                event_type=EventTypes.PIPELINE_STARTED,
                payload={
                    "pipeline_id": self.definition.pipeline_id,
                    "execution_id": context.execution_id,
                    "stage_count": len(self.definition.stages),
                },
            )

        executed_stages: list[StageExecution] = []
        errors: list[str] = []
        warnings: list[str] = []
        pipeline_status = PipelineStatus.COMPLETED
        completed_stage_ids: set[str] = set()
        failed_stage_ids: set[str] = set()

        # Checkpoint restoration for crash resumption
        if should_resume and self.repository and context.get("document_id"):
            doc_id = str(context.get("document_id"))
            try:
                prior_jobs = self.repository.get_document_jobs(doc_id)
                for job in prior_jobs:
                    if job.status == StageStatus.COMPLETED.value:
                        completed_stage_ids.add(job.stage)
                        stage_def = next(
                            (s for s in self.definition.stages if s.stage_id == job.stage), None
                        )
                        stage_name = stage_def.name if stage_def else job.stage
                        tool_id = stage_def.tool_id if stage_def else ""
                        output_keys = stage_def.output_keys if stage_def else []

                        if job.result_json:
                            try:
                                saved_outputs = json.loads(job.result_json)
                                if isinstance(saved_outputs, dict):
                                    for k, v in saved_outputs.items():
                                        context.set(k, v)
                            except Exception as parse_err:
                                logger.warning(
                                    "Could not parse checkpoint result for stage '%s': %s",
                                    job.stage,
                                    parse_err,
                                )

                        executed_stages.append(
                            StageExecution(
                                stage_id=job.stage,
                                stage_name=stage_name,
                                status=StageStatus.COMPLETED,
                                tool_id=tool_id,
                                output_keys=output_keys,
                                retry_count=job.retry_count,
                            )
                        )
                        logger.info(
                            "Resumed stage '%s' from previous checkpoint for document '%s'",
                            job.stage,
                            doc_id,
                        )
            except Exception as e:
                logger.warning("Failed to load prior checkpoints for doc '%s': %s", doc_id, e)

        for stage_def in self.definition.stages:
            # Skip stage if already completed during crash resumption
            if stage_def.stage_id in completed_stage_ids:
                logger.info(
                    "Stage '%s' already completed in prior execution, skipping",
                    stage_def.stage_id,
                )
                continue
            # 1. Check for cancellation
            if context.is_cancelled():
                logger.warning(
                    "Pipeline execution '%s' cancelled prior to stage '%s'",
                    context.execution_id,
                    stage_def.stage_id,
                )
                pipeline_status = PipelineStatus.CANCELLED
                executed_stages.append(
                    StageExecution(
                        stage_id=stage_def.stage_id,
                        stage_name=stage_def.name,
                        status=StageStatus.CANCELLED,
                        tool_id=stage_def.tool_id,
                        error_message="Execution cancelled",
                    )
                )
                break

            # 2. Check upstream dependencies
            unmet_deps = [dep for dep in stage_def.dependencies if dep not in completed_stage_ids]
            if unmet_deps:
                # Upstream dependency did not complete
                logger.warning(
                    "Skipping stage '%s': upstream dependencies not satisfied (%s)",
                    stage_def.stage_id,
                    unmet_deps,
                )
                executed_stages.append(
                    StageExecution(
                        stage_id=stage_def.stage_id,
                        stage_name=stage_def.name,
                        status=StageStatus.SKIPPED,
                        tool_id=stage_def.tool_id,
                        metadata={"reason": "unmet_dependencies", "missing": unmet_deps},
                    )
                )
                if self.recorder and task_id:
                    self.recorder.record(
                        task_id=task_id,
                        event_type=EventTypes.STAGE_SKIPPED,
                        payload={"stage_id": stage_def.stage_id, "reason": "unmet_dependencies"},
                    )
                continue

            # 3. Execute the stage
            try:
                stage_exec = self.executor.execute_stage(stage_def, context)
                executed_stages.append(stage_exec)

                if stage_exec.status == StageStatus.COMPLETED:
                    completed_stage_ids.add(stage_def.stage_id)
                elif stage_exec.status == StageStatus.FAILED:
                    failed_stage_ids.add(stage_def.stage_id)
                    errors.append(
                        f"Stage '{stage_def.stage_id}' failed: {stage_exec.error_message}"
                    )
                    if stage_def.optional:
                        pipeline_status = PipelineStatus.PARTIALLY_COMPLETED
                    else:
                        pipeline_status = PipelineStatus.FAILED
                        break
                elif stage_exec.status == StageStatus.CANCELLED:
                    pipeline_status = PipelineStatus.CANCELLED
                    break

                # 4. Checkpoint stage result in repository if available
                if self.repository and context.get("document_id"):
                    self._checkpoint_stage(stage_def.stage_id, stage_exec, context)

            except PipelineCancelledError:
                pipeline_status = PipelineStatus.CANCELLED
                executed_stages.append(
                    StageExecution(
                        stage_id=stage_def.stage_id,
                        stage_name=stage_def.name,
                        status=StageStatus.CANCELLED,
                        tool_id=stage_def.tool_id,
                        error_message="Execution cancelled",
                    )
                )
                break
            except Exception as e:
                err_msg = str(e)
                logger.error(
                    "Stage '%s' raised unhandled exception: %s", stage_def.stage_id, err_msg
                )
                errors.append(f"Stage '{stage_def.stage_id}' error: {err_msg}")
                executed_stages.append(
                    StageExecution(
                        stage_id=stage_def.stage_id,
                        stage_name=stage_def.name,
                        status=StageStatus.FAILED,
                        tool_id=stage_def.tool_id,
                        error_message=err_msg,
                    )
                )
                if stage_def.optional:
                    pipeline_status = PipelineStatus.PARTIALLY_COMPLETED
                else:
                    pipeline_status = PipelineStatus.FAILED
                    break

        end_time = datetime.now(UTC)
        total_duration = max(0.0, time.monotonic() - start_mono)

        # Compute aggregate metrics
        stage_durations = {s.stage_id: s.duration_seconds for s in executed_stages}
        completed_count = sum(1 for s in executed_stages if s.status == StageStatus.COMPLETED)
        skipped_count = sum(1 for s in executed_stages if s.status == StageStatus.SKIPPED)
        failed_count = sum(1 for s in executed_stages if s.status == StageStatus.FAILED)

        metrics = PipelineMetrics(
            total_duration_seconds=total_duration,
            stage_durations=stage_durations,
            stages_completed=completed_count,
            stages_skipped=skipped_count,
            stages_failed=failed_count,
        )

        execution_record = PipelineExecution(
            execution_id=context.execution_id,
            pipeline_id=self.definition.pipeline_id,
            pipeline_version=self.definition.version,
            task_id=task_id,
            document_id=context.get("document_id"),
            input_file_hash=context.get("file_hash"),
            status=pipeline_status,
            start_time=start_time,
            end_time=end_time,
            duration_seconds=total_duration,
            stages=executed_stages,
            artifacts=context.get_artifacts(),
            errors=errors,
            warnings=warnings,
            metrics=metrics,
            metadata={"summary": context.get_safe_summary()},
        )

        if self.recorder and task_id:
            event_type = (
                EventTypes.PIPELINE_COMPLETED
                if pipeline_status in (PipelineStatus.COMPLETED, PipelineStatus.PARTIALLY_COMPLETED)
                else EventTypes.PIPELINE_FAILED
            )
            self.recorder.record(
                task_id=task_id,
                event_type=event_type,
                payload={
                    "execution_id": context.execution_id,
                    "status": pipeline_status.value,
                    "duration_seconds": total_duration,
                    "stages_completed": completed_count,
                },
            )

        logger.info(
            "Pipeline '%s' finished with status %s in %.2fs (%d completed, %d failed, %d skipped)",
            self.definition.pipeline_id,
            pipeline_status.value,
            total_duration,
            completed_count,
            failed_count,
            skipped_count,
        )

        return execution_record

    def _checkpoint_stage(
        self, stage_id: str, stage_exec: StageExecution, context: PipelineContext
    ) -> None:
        """Persist stage outcome to DocumentRepository."""
        try:
            doc_id = str(context.get("document_id", ""))
            if not doc_id:
                return

            stage_def = next((s for s in self.definition.stages if s.stage_id == stage_id), None)
            output_keys = stage_def.output_keys if stage_def else []
            stage_outputs: dict[str, Any] = {}
            for key in output_keys:
                if context.has(key):
                    val = context.get(key)
                    if hasattr(val, "model_dump"):
                        stage_outputs[key] = val.model_dump(mode="json")
                    elif hasattr(val, "to_dict"):
                        stage_outputs[key] = val.to_dict()
                    else:
                        stage_outputs[key] = val

            result_json = None
            if stage_outputs:
                try:
                    result_json = json.dumps(stage_outputs, default=str)
                except Exception as ser_err:
                    logger.debug("Could not serialize stage output to JSON: %s", ser_err)

            job_record = DocumentJobRecord(
                job_id=f"job_{context.execution_id}_{stage_id}",
                document_id=doc_id,
                task_id=context.task_id if context.task_id else None,
                stage=stage_id,
                status=stage_exec.status.value,
                started_at=stage_exec.start_time.isoformat() if stage_exec.start_time else "",
                completed_at=stage_exec.end_time.isoformat() if stage_exec.end_time else "",
                error_json=stage_exec.error_message or "",
                retry_count=stage_exec.retry_count,
                config_version=self.definition.version,
                result_json=result_json,
                created_at=datetime.now(UTC).isoformat(),
                updated_at=datetime.now(UTC).isoformat(),
            )
            self.repository.save_document_job(job_record)  # type: ignore[union-attr]
        except Exception as e:
            logger.warning("Failed to checkpoint stage '%s' to repository: %s", stage_id, e)
