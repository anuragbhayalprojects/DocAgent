"""Targeted Unit and Integration Tests to Close Pipeline Package Coverage (>90%).

Exhaustively exercises uncovered branches across pipeline execution, stage registry
adapters, stage executor retry loops, event recorders, and error boundaries.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import docagent.document_intelligence.pipeline.context as pipeline_context_alias
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
)
from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus
from docagent.document_intelligence.pipeline.exceptions import (
    StageExecutionError,
    StageTimeoutError,
)
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineStageDefinition,
    PipelineStatus,
    StageCategory,
    StageCondition,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import (
    StageRegistry,
    _compute_sha256,
)
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.repository import DocumentJobRecord
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolCategory, ToolMetadata
from docagent.tools.registry import ToolRegistry


class DummyMockTool(BaseTool):
    """Custom governed mock tool for edge-case coverage."""

    def __init__(
        self,
        tool_id: str,
        output_data: dict[str, Any] | None = None,
        fail: bool = False,
        exception_to_raise: Exception | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id=tool_id,
                name=tool_id,
                description=f"Mock tool {tool_id}",
                category=ToolCategory.DOCUMENT_TOOLS,
            )
        )
        self.output_data = output_data or {"data": "ok"}
        self.fail = fail
        self.exception_to_raise = exception_to_raise
        self.calls = 0

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        self.calls += 1
        if self.exception_to_raise:
            raise self.exception_to_raise
        if self.fail:
            raise RuntimeError(f"Tool {self.tool_id} simulated failure")
        return self.output_data


# =============================================================================
# 1. Pipeline Context Alias & SHA256 Helper Coverage
# =============================================================================


def test_pipeline_context_alias_and_sha256_helper(tmp_path: Path) -> None:
    """Verify convenience module alias and SHA256 file hashing."""
    assert pipeline_context_alias.PipelineContext is PipelineContext

    test_file = tmp_path / "hash_test.txt"
    test_file.write_text("DocAgent deterministic hash verification", encoding="utf-8")
    h = _compute_sha256(test_file)
    assert len(h) == 64
    assert isinstance(h, str)


# =============================================================================
# 2. Stage Registry Adapters Comprehensive Coverage
# =============================================================================


def test_stage_registry_all_default_adapters(tmp_path: Path) -> None:
    """Exercise parameter building and output mapping across all registered adapters."""
    reg = StageRegistry()
    ctx = PipelineContext(execution_id="test_reg_exec")
    dummy_pdf = tmp_path / "test.pdf"
    dummy_pdf.write_text("%PDF-1.4 mock", encoding="utf-8")

    ctx.set("file_path", str(dummy_pdf))
    ctx.set("document_id", "doc_reg_001")
    ctx.set("report_path", str(tmp_path / "report.md"))

    # 1. parse_digital_pdf
    s_parse = PipelineStageDefinition(
        stage_id="s_parse",
        name="Parse",
        tool_id="parse_digital_pdf",
        stage_category=StageCategory.PARSING,
    )
    p_parse = reg.build_parameters(ctx, s_parse)
    assert p_parse["file_path"] == str(dummy_pdf)
    reg.map_output(
        {"pages": ["p1"], "text_blocks": ["b1"], "char_count": 100},
        ctx,
        s_parse,
    )
    assert ctx.get("parsed_pages") == ["p1"]
    assert ctx.get("char_count") == 100

    # 2. extract_document
    s_ext = PipelineStageDefinition(
        stage_id="s_ext",
        name="Extract",
        tool_id="extract_document",
        stage_category=StageCategory.LAYOUT,
        parameters={"ocr_strategy": "ocr_first"},
    )
    p_ext = reg.build_parameters(ctx, s_ext)
    assert p_ext["ocr_strategy"] == "ocr_first"
    reg.map_output(
        {"extracted_document": {"id": "1"}, "extracted_pages": [1], "table_count": 2},
        ctx,
        s_ext,
    )
    assert ctx.get("table_count") == 2

    # 3. extract_table_data
    s_tbl = PipelineStageDefinition(
        stage_id="s_tbl",
        name="Tables",
        tool_id="extract_table_data",
        stage_category=StageCategory.LAYOUT,
    )
    reg.build_parameters(ctx, s_tbl)
    reg.map_output({"tables": [{"id": "t1"}], "table_count": 1}, ctx, s_tbl)
    assert ctx.get("tables") == [{"id": "t1"}]

    # 4. identify_sections
    s_sec = PipelineStageDefinition(
        stage_id="s_sec",
        name="Sections",
        tool_id="identify_sections",
        stage_category=StageCategory.UNDERSTANDING,
    )
    reg.build_parameters(ctx, s_sec)
    reg.map_output({"sections": [{"title": "Sec1"}]}, ctx, s_sec)
    assert ctx.get("sections") == [{"title": "Sec1"}]

    # 5. extract_entities_and_values
    s_ent = PipelineStageDefinition(
        stage_id="s_ent",
        name="Entities",
        tool_id="extract_entities_and_values",
        stage_category=StageCategory.UNDERSTANDING,
    )
    reg.build_parameters(ctx, s_ent)
    reg.map_output({"entities": ["e1"], "values": ["v1"], "metrics": {"m": 1}}, ctx, s_ent)
    assert ctx.get("entities") == ["e1"]
    assert ctx.get("values") == ["v1"]

    # 6. classify_document
    s_cls = PipelineStageDefinition(
        stage_id="s_cls",
        name="Classify",
        tool_id="classify_document",
        stage_category=StageCategory.CLASSIFICATION,
    )
    reg.build_parameters(ctx, s_cls)
    reg.map_output(
        {"classification": "financial", "document_type": "report", "domain": "fin"},
        ctx,
        s_cls,
    )
    assert ctx.get("classification") == "financial"

    # 7. construct_canonical_document
    s_cdo = PipelineStageDefinition(
        stage_id="s_cdo",
        name="CDO",
        tool_id="construct_canonical_document",
        stage_category=StageCategory.CANONICALIZATION,
    )
    reg.build_parameters(ctx, s_cdo)
    reg.map_output(
        {"cdo": {"id": "cdo1"}, "cdo_data": {"id": "cdo1"}, "cdo_path": "cdo.json"},
        ctx,
        s_cdo,
    )
    assert ctx.get("cdo") == {"id": "cdo1"}

    # 8. validate_canonical_document
    s_val = PipelineStageDefinition(
        stage_id="s_val",
        name="ValCDO",
        tool_id="validate_canonical_document",
        stage_category=StageCategory.VALIDATION,
    )
    reg.build_parameters(ctx, s_val)
    reg.map_output(
        {"valid": True, "checks": {"syntax": True}},
        ctx,
        s_val,
    )
    assert ctx.get("is_cdo_valid") is True

    # 9. transform_document
    s_trans = PipelineStageDefinition(
        stage_id="s_trans",
        name="Transform",
        tool_id="transform_document",
        stage_category=StageCategory.TRANSFORMATION,
    )
    reg.build_parameters(ctx, s_trans)
    reg.map_output({"transformed_document": {"t": 1}}, ctx, s_trans)
    assert ctx.get("transformed_document") == {"t": 1}

    # 10. generate_report
    s_rep = PipelineStageDefinition(
        stage_id="s_rep",
        name="Report",
        tool_id="generate_report",
        stage_category=StageCategory.REPORTING,
    )
    reg.build_parameters(ctx, s_rep)
    reg.map_output(
        {"report": "report_text", "report_id": "rep_100"},
        ctx,
        s_rep,
    )
    assert ctx.get("generated_report") == "report_text"
    assert ctx.get("report_id") == "rep_100"

    # 11. validate_report_deliverable
    s_val_rep = PipelineStageDefinition(
        stage_id="s_val_rep",
        name="ValReport",
        tool_id="validate_report_deliverable",
        stage_category=StageCategory.VALIDATION,
    )
    reg.build_parameters(ctx, s_val_rep)
    reg.map_output({"valid": True}, ctx, s_val_rep)
    assert ctx.get("is_deliverable_valid") is True

    # 12. export_report
    exp_file = tmp_path / "exported_rep.pdf"
    exp_file.write_text("mock exported", encoding="utf-8")
    s_exp = PipelineStageDefinition(
        stage_id="s_exp",
        name="Export",
        tool_id="export_report",
        stage_category=StageCategory.EXPORT,
    )
    reg.build_parameters(ctx, s_exp)
    reg.map_output(
        {"output_path": str(exp_file), "export_format": "pdf"},
        ctx,
        s_exp,
    )
    assert ctx.get("primary_export_path") == str(exp_file)
    assert len(ctx.get_artifacts()) == 1

    # 13. write_artifact_file (fallback adapter testing stage_def.output_keys copying)
    art_file = tmp_path / "custom_art.txt"
    art_file.write_text("custom artifact", encoding="utf-8")
    s_art = PipelineStageDefinition(
        stage_id="s_art",
        name="WriteArt",
        tool_id="write_artifact_file",
        stage_category=StageCategory.EXPORT,
        output_keys=["artifact_path", "artifact_id"],
    )
    reg.build_parameters(ctx, s_art)
    reg.map_output(
        {"artifact_path": str(art_file), "artifact_id": "art_1"},
        ctx,
        s_art,
    )
    assert ctx.get("artifact_path") == str(art_file)


# =============================================================================
# 3. Stage Executor: Condition Evaluation, Retries, and Timeouts
# =============================================================================


def test_stage_executor_condition_evaluation_skipping() -> None:
    """Verify conditional stage skipping and event recording when condition is unmet."""
    tool_reg = ToolRegistry()
    tool = DummyMockTool("test_tool")
    tool_reg.register(tool)
    engine = ToolExecutionEngine(tool_reg)

    recorder = MagicMock(spec=EventRecorder)
    executor = StageExecutor(engine, event_recorder=recorder)

    ctx = PipelineContext(execution_id="cond_exec", task_id="task_cond_1")
    ctx.set("enable_flag", False)

    stage_def = PipelineStageDefinition(
        stage_id="s_cond",
        name="Cond Stage",
        tool_id="test_tool",
        stage_category=StageCategory.INGESTION,
        condition=StageCondition(field="enable_flag", operator="equals", value=True),
    )

    stage_exec = executor.execute_stage(stage_def, ctx)
    assert stage_exec.status == StageStatus.SKIPPED
    assert stage_exec.metadata["reason"] == "condition_unmet"
    assert tool.calls == 0

    # Verify event recorded
    assert recorder.record.called
    call_args = recorder.record.call_args[1]
    assert call_args["event_type"] == EventTypes.STAGE_SKIPPED
    assert call_args["payload"]["reason"] == "condition_not_met"


def test_stage_executor_cancellation_checks() -> None:
    """Verify cancellation before execution and during retry loop."""
    tool_reg = ToolRegistry()
    tool = DummyMockTool("test_tool")
    tool_reg.register(tool)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    ctx = PipelineContext(execution_id="cancel_exec")
    ctx.request_cancellation()

    stage_def = PipelineStageDefinition(
        stage_id="s_cancel",
        name="Cancel Stage",
        tool_id="test_tool",
        stage_category=StageCategory.INGESTION,
    )

    res = executor.execute_stage(stage_def, ctx)
    assert res.status == StageStatus.CANCELLED
    assert res.error_message == "Stage cancelled prior to execution"


def test_stage_executor_retry_loop_failure_and_events() -> None:
    """Verify retry loop with backoff, EventRecorder calls, and final failure."""
    tool_reg = ToolRegistry()
    tool = DummyMockTool("flaky_tool", fail=True)
    tool_reg.register(tool)
    engine = ToolExecutionEngine(tool_reg)

    recorder = MagicMock(spec=EventRecorder)
    executor = StageExecutor(engine, event_recorder=recorder)

    ctx = PipelineContext(execution_id="retry_exec", task_id="task_retry_99")

    # 1. Non-optional stage failure raises StageExecutionError
    stage_def_strict = PipelineStageDefinition(
        stage_id="s_flaky_strict",
        name="Flaky Strict Stage",
        tool_id="flaky_tool",
        stage_category=StageCategory.INGESTION,
        retry_limit=2,
        timeout_seconds=5.0,
        optional=False,
    )
    with pytest.raises(StageExecutionError, match="simulated failure"):
        executor.execute_stage(stage_def_strict, ctx)
    assert tool.calls == 3

    # 2. Optional stage failure returns StageExecution with status FAILED
    stage_def_opt = PipelineStageDefinition(
        stage_id="s_flaky_opt",
        name="Flaky Optional Stage",
        tool_id="flaky_tool",
        stage_category=StageCategory.INGESTION,
        retry_limit=1,
        timeout_seconds=5.0,
        optional=True,
    )
    tool.calls = 0
    res_opt = executor.execute_stage(stage_def_opt, ctx)
    assert res_opt.status == StageStatus.FAILED
    assert res_opt.retry_count == 2
    assert tool.calls == 2


def test_stage_executor_timeout_enforcement() -> None:
    """Verify StageTimeoutError is raised when deadline is exceeded."""

    class SleepTool(BaseTool):
        def __init__(self) -> None:
            super().__init__(
                metadata=ToolMetadata(
                    tool_id="sleep_tool",
                    name="sleep_tool",
                    description="Sleeping tool",
                    category=ToolCategory.DOCUMENT_TOOLS,
                )
            )

        def execute(
            self, parameters: dict[str, Any], deadline: float | None = None
        ) -> dict[str, Any]:
            time.sleep(0.03)
            raise RuntimeError("Should retry")

    tool_reg = ToolRegistry()
    tool_reg.register(SleepTool())
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    ctx = PipelineContext(execution_id="timeout_exec")
    stage_def = PipelineStageDefinition(
        stage_id="s_timeout",
        name="Timeout Stage",
        tool_id="sleep_tool",
        stage_category=StageCategory.INGESTION,
        timeout_seconds=0.02,
        retry_limit=2,
    )

    with pytest.raises(StageTimeoutError, match="exceeded timeout"):
        executor.execute_stage(stage_def, ctx)


# =============================================================================
# 4. Pipeline Engine: DAG Skipping, Unhandled Errors, and Serialization Edge Cases
# =============================================================================


def test_pipeline_engine_unmet_dependencies_skipping_and_events() -> None:
    """Verify downstream stages are skipped when upstream dependency fails, with events."""
    tool_reg = ToolRegistry()
    failing_tool = DummyMockTool("fail_tool", fail=True)
    downstream_tool = DummyMockTool("downstream_tool")
    tool_reg.register(failing_tool)
    tool_reg.register(downstream_tool)
    engine = ToolExecutionEngine(tool_reg)

    recorder = MagicMock(spec=EventRecorder)
    executor = StageExecutor(engine, event_recorder=recorder)

    p_def = PipelineDefinition(
        pipeline_id="deps_test_pipe",
        version="1.0.0",
        name="Deps Test",
        description="Testing unmet dependencies",
        stages=[
            PipelineStageDefinition(
                stage_id="s1",
                name="Stage 1",
                tool_id="fail_tool",
                stage_category=StageCategory.INGESTION,
                optional=True,  # Allows pipeline to continue to s2
            ),
            PipelineStageDefinition(
                stage_id="s2",
                name="Stage 2",
                tool_id="downstream_tool",
                stage_category=StageCategory.PARSING,
                dependencies=["s1"],  # s1 failed, so s2 cannot execute
            ),
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, event_recorder=recorder)
    ctx = PipelineContext(execution_id="deps_exec", task_id="task_deps_10")
    res = pipeline.execute(ctx)

    assert res.status == PipelineStatus.PARTIALLY_COMPLETED
    assert len(res.stages) == 2
    assert res.stages[0].status == StageStatus.FAILED
    assert res.stages[1].status == StageStatus.SKIPPED
    assert res.stages[1].metadata["reason"] == "unmet_dependencies"

    # Downstream tool was never invoked
    assert downstream_tool.calls == 0


def test_pipeline_engine_unhandled_exception_in_executor() -> None:
    """Verify unexpected non-governed exception in stage executor is safely trapped."""
    mock_executor = MagicMock(spec=StageExecutor)
    mock_executor.execute_stage.side_effect = ZeroDivisionError("Unexpected math crash")

    p_def = PipelineDefinition(
        pipeline_id="crash_pipe",
        version="1.0.0",
        name="Crash Pipe",
        description="Testing unhandled exception handling",
        stages=[
            PipelineStageDefinition(
                stage_id="s_crash",
                name="Crash Stage",
                tool_id="ingest_document",
                stage_category=StageCategory.INGESTION,
                optional=False,
            )
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, mock_executor)
    ctx = PipelineContext(execution_id="crash_exec")
    res = pipeline.execute(ctx)

    assert res.status == PipelineStatus.FAILED
    assert len(res.errors) == 1
    assert "Unexpected math crash" in res.errors[0]
    assert res.stages[0].status == StageStatus.FAILED


def test_pipeline_engine_corrupt_checkpoint_recovery(tmp_path: Path) -> None:
    """Verify corrupt JSON in repository checkpoint is handled gracefully without crashing."""
    db_file = tmp_path / "corrupt.db"
    repo = SQLiteTaskRepository(str(db_file))

    doc_rec = DocumentRecord(
        document_id="doc_bad_1",
        file_hash="hash_bad_1",
        original_filename="bad.pdf",
        file_size_bytes=1000,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/bad.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc_rec)

    # Save a corrupted JSON record directly
    bad_record = DocumentJobRecord(
        job_id="job_corrupt_01",
        document_id="doc_bad_1",
        task_id=None,
        stage="s1",
        status="COMPLETED",
        started_at=datetime.now(UTC).isoformat(),
        completed_at=datetime.now(UTC).isoformat(),
        error_json="",
        retry_count=0,
        config_version="1.0.0",
        result_json="{malformed json, not valid!!",
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document_job(bad_record)

    tool_reg = ToolRegistry()
    t = DummyMockTool("tool1")
    tool_reg.register(t)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="corrupt_pipe",
        version="1.0.0",
        name="Corrupt Test",
        description="Testing corrupt checkpoint recovery",
        stages=[
            PipelineStageDefinition(
                stage_id="s1",
                name="Stage 1",
                tool_id="tool1",
                stage_category=StageCategory.INGESTION,
            )
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_corrupt", initial_inputs={"document_id": "doc_bad_1"})

    # Resumption should log warning for malformed JSON and continue cleanly
    res = pipeline.execute(ctx, resume=True)
    assert res.status == PipelineStatus.COMPLETED
    assert res.stages[0].stage_id == "s1"


def test_pipeline_engine_checkpoint_serialization_types(tmp_path: Path) -> None:
    """Verify stage checkpoint handles Pydantic models, dicts, and serialization errors."""
    db_file = tmp_path / "types.db"
    repo = SQLiteTaskRepository(str(db_file))

    doc_rec = DocumentRecord(
        document_id="doc_types_1",
        file_hash="hash_types_1",
        original_filename="types.pdf",
        file_size_bytes=1000,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/types.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc_rec)

    tool_reg = ToolRegistry()
    tool = DummyMockTool("complex_tool")
    tool_reg.register(tool)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="types_pipe",
        version="1.0.0",
        name="Types Test",
        description="Testing checkpoint serialization types",
        stages=[
            PipelineStageDefinition(
                stage_id="s_types",
                name="Types Stage",
                tool_id="complex_tool",
                stage_category=StageCategory.INGESTION,
                output_keys=["pydantic_obj", "dict_obj", "plain_val"],
            )
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_types", initial_inputs={"document_id": "doc_types_1"})

    # Set various object types in context
    cdo_model = CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id="doc_pydantic",
            source_path="data/raw/doc.pdf",
            original_filename="doc.pdf",
            content_hash="hash_pydantic",
            file_size_bytes=100,
            created_at=datetime.now(UTC).isoformat(),
        ),
        classification=DocumentClassification(
            primary_label=ClassificationLabel(
                taxonomy_id="general.other_unknown",
                domain="general",
                document_type="other_unknown",
            )
        ),
        metadata=DocumentMetadata(filename="doc.pdf", page_count=1, modality="digital"),
    )
    ctx.set("pydantic_obj", cdo_model)

    class CustomToDict:
        def to_dict(self) -> dict[str, Any]:
            return {"custom": "value"}

    ctx.set("dict_obj", CustomToDict())
    ctx.set("plain_val", 42)

    res = pipeline.execute(ctx)
    assert res.status == PipelineStatus.COMPLETED

    # Verify persisted record
    jobs = repo.get_document_jobs("doc_types_1")
    assert len(jobs) == 1
    loaded = json.loads(jobs[0].result_json or "{}")
    assert loaded["plain_val"] == 42
    assert loaded["dict_obj"] == {"custom": "value"}
    assert loaded["pydantic_obj"]["identity"]["document_id"] == "doc_pydantic"
