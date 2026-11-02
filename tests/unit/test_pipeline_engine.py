"""Unit Tests for Document Intelligence Pipeline Engine (Phase 2E).

Covers:
- Pipeline models, conditions, and lifecycle statuses
- Topological sort, DAG validation, and cycle detection
- PipelineFactory YAML parsing and validation
- PipelineContext state container and cooperative cancellation
- StageRegistry parameter building and output mapping
- StageExecutor retries, timeout deadlines, and failure isolation
- DocumentIntelligencePipeline execution flows
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from docagent.document_intelligence.pipeline.exceptions import (
    PipelineValidationError,
    StageExecutionError,
)
from docagent.document_intelligence.pipeline.factory import (
    PipelineFactory,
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
from docagent.document_intelligence.pipeline.validator import PipelineValidator
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolCategory, ToolMetadata
from docagent.tools.registry import ToolRegistry


class MockSimpleTool(BaseTool):
    """Mock governed tool for pipeline engine testing."""

    def __init__(
        self, tool_id: str, output_data: dict[str, Any] | None = None, fail: bool = False
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id=tool_id,
                name=tool_id,
                description=f"Mock tool {tool_id}",
                category=ToolCategory.DOCUMENT_TOOLS,
            )
        )
        self.output_data = output_data or {"success": True}
        self.fail = fail
        self.invocations = 0

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        self.invocations += 1
        if self.fail:
            raise RuntimeError(f"Simulated failure in {self.tool_id}")
        return self.output_data


@pytest.fixture
def mock_engine() -> tuple[ToolRegistry, ToolExecutionEngine]:
    registry = ToolRegistry()
    engine = ToolExecutionEngine(registry)
    return registry, engine


def test_stage_condition_evaluation() -> None:
    """Verify StageCondition evaluates operators accurately."""
    cond_eq = StageCondition(field="modality", operator="equals", value="digital")
    assert cond_eq.evaluate({"modality": "digital"}) is True
    assert cond_eq.evaluate({"modality": "scanned"}) is False

    cond_neq = StageCondition(field="detected_format", operator="not_equals", value="unsupported")
    assert cond_neq.evaluate({"detected_format": "pdf"}) is True
    assert cond_neq.evaluate({"detected_format": "unsupported"}) is False

    cond_in = StageCondition(field="domain", operator="in", value=["financial", "audit"])
    assert cond_in.evaluate({"domain": "financial"}) is True
    assert cond_in.evaluate({"domain": "legal"}) is False

    cond_bool = StageCondition(field="is_valid", operator="is_true")
    assert cond_bool.evaluate({"is_valid": True}) is True
    assert cond_bool.evaluate({"is_valid": False}) is False


def test_pipeline_validator_detects_cycles() -> None:
    """Verify PipelineValidator catches circular dependencies."""
    stages = [
        PipelineStageDefinition(
            stage_id="stage_a",
            name="A",
            stage_category=StageCategory.INGESTION,
            tool_id="mock_a",
            dependencies=["stage_b"],  # Cycle: A depends on B, B depends on A
        ),
        PipelineStageDefinition(
            stage_id="stage_b",
            name="B",
            stage_category=StageCategory.IDENTIFICATION,
            tool_id="mock_b",
            dependencies=["stage_a"],
        ),
    ]
    p_def = PipelineDefinition(
        pipeline_id="cyclic_pipeline",
        version="1.0.0",
        name="Cyclic",
        description="Invalid cyclic pipeline",
        stages=stages,
    )
    validator = PipelineValidator()
    res = validator.validate(p_def)
    assert res["valid"] is False
    assert any("Cycle detected" in err for err in res["errors"])

    with pytest.raises(PipelineValidationError):
        validator.validate(p_def, raise_on_error=True)


def test_pipeline_validator_detects_missing_dependency() -> None:
    """Verify PipelineValidator catches non-existent stage dependencies."""
    stages = [
        PipelineStageDefinition(
            stage_id="stage_a",
            name="A",
            stage_category=StageCategory.INGESTION,
            tool_id="mock_a",
            dependencies=["non_existent_stage"],
        )
    ]
    p_def = PipelineDefinition(
        pipeline_id="missing_dep_pipeline",
        version="1.0.0",
        name="Missing Dep",
        description="Invalid missing dependency pipeline",
        stages=stages,
    )
    validator = PipelineValidator()
    res = validator.validate(p_def)
    assert res["valid"] is False
    assert any("non-existent dependency" in err for err in res["errors"])


def test_pipeline_factory_loads_default_definitions() -> None:
    """Verify PipelineFactory loads all 4 standard YAML pipeline definitions."""
    factory = PipelineFactory()
    pipelines = factory.list_pipelines()
    pipeline_ids = {p.pipeline_id for p in pipelines}

    assert "standard_document_pipeline" in pipeline_ids
    assert "pdf_extraction_pipeline" in pipeline_ids
    assert "scanned_document_pipeline" in pipeline_ids
    assert "document_analysis_pipeline" in pipeline_ids

    std_pipe = factory.get_pipeline("standard_document_pipeline")
    assert std_pipe.name == "Standard Document Intelligence Pipeline"
    assert len(std_pipe.stages) >= 8

    # Non-existent pipeline raises KeyError
    with pytest.raises(KeyError):
        factory.get_pipeline("non_existent_pipeline_id")


def test_pipeline_context_cancellation_and_safe_summary() -> None:
    """Verify cooperative cancellation and content redaction in PipelineContext."""
    ctx = PipelineContext(
        execution_id="exec_test_01",
        task_id="task_test_01",
        initial_inputs={
            "source_path": "data/raw/sample.pdf",
            "raw_text": "Sensitive Secret Content",
        },
    )
    assert ctx.is_cancelled() is False
    ctx.request_cancellation()
    assert ctx.is_cancelled() is True

    summary = ctx.get_safe_summary()
    assert summary["source_path"] == "data/raw/sample.pdf"
    assert "Sensitive Secret Content" not in str(summary["raw_text"])
    assert "bytes omitted" in summary["raw_text"]


def test_stage_executor_retries_and_deadline(
    mock_engine: tuple[ToolRegistry, ToolExecutionEngine],
) -> None:
    """Verify StageExecutor handles retries and honors timeout deadlines."""
    registry, engine = mock_engine
    failing_tool = MockSimpleTool("tool_failing", fail=True)
    registry.register(failing_tool)

    stage_def = PipelineStageDefinition(
        stage_id="stage_retry",
        name="Retry Test",
        stage_category=StageCategory.LAYOUT,
        tool_id="tool_failing",
        retry_limit=2,
        timeout_seconds=5.0,
        optional=False,
    )

    executor = StageExecutor(engine)
    ctx = PipelineContext()

    with pytest.raises(StageExecutionError) as exc:
        executor.execute_stage(stage_def, ctx)

    assert "Simulated failure" in str(exc.value)
    assert failing_tool.invocations == 3  # Initial + 2 retries


def test_stage_executor_skips_when_condition_unmet(
    mock_engine: tuple[ToolRegistry, ToolExecutionEngine],
) -> None:
    """Verify StageExecutor skips stage execution when condition is false."""
    registry, engine = mock_engine
    tool = MockSimpleTool("tool_cond")
    registry.register(tool)

    stage_def = PipelineStageDefinition(
        stage_id="stage_cond",
        name="Conditional Stage",
        stage_category=StageCategory.OCR,
        tool_id="tool_cond",
        condition=StageCondition(field="modality", operator="equals", value="scanned"),
    )

    executor = StageExecutor(engine)
    ctx = PipelineContext(initial_inputs={"modality": "digital"})

    res = executor.execute_stage(stage_def, ctx)
    assert res.status == StageStatus.SKIPPED
    assert tool.invocations == 0


def test_pipeline_execution_successful_flow(
    mock_engine: tuple[ToolRegistry, ToolExecutionEngine],
) -> None:
    """Verify complete end-to-end pipeline execution with sequential dependency flow."""
    registry, engine = mock_engine
    tool_ingest = MockSimpleTool("tool_ingest", {"document_id": "doc_101", "file_hash": "hash_101"})
    tool_parse = MockSimpleTool("tool_parse", {"char_count": 500, "text": "Extracted text"})
    registry.register(tool_ingest)
    registry.register(tool_parse)

    stages = [
        PipelineStageDefinition(
            stage_id="stg_ingest",
            name="Ingestion",
            stage_category=StageCategory.INGESTION,
            tool_id="tool_ingest",
            output_keys=["document_id", "file_hash"],
        ),
        PipelineStageDefinition(
            stage_id="stg_parse",
            name="Parsing",
            stage_category=StageCategory.PARSING,
            tool_id="tool_parse",
            dependencies=["stg_ingest"],
            output_keys=["char_count"],
        ),
    ]

    p_def = PipelineDefinition(
        pipeline_id="test_pipeline_success",
        version="1.0.0",
        name="Test Success",
        description="Pipeline test",
        stages=stages,
    )

    executor = StageExecutor(engine)
    pipeline = DocumentIntelligencePipeline(p_def, executor)

    ctx = PipelineContext(initial_inputs={"source_path": "data/raw/sample.pdf"})
    exec_res = pipeline.execute(ctx)

    assert exec_res.status == PipelineStatus.COMPLETED
    assert len(exec_res.stages) == 2
    assert exec_res.stages[0].status == StageStatus.COMPLETED
    assert exec_res.stages[1].status == StageStatus.COMPLETED
    assert ctx.get("document_id") == "doc_101"
    assert ctx.get("char_count") == 500


def test_pipeline_execution_partial_completion_on_optional_failure(
    mock_engine: tuple[ToolRegistry, ToolExecutionEngine],
) -> None:
    """Verify pipeline reaches PARTIALLY_COMPLETED when an optional stage fails."""
    registry, engine = mock_engine
    tool_req = MockSimpleTool("tool_req", {"doc_id": "doc_1"})
    tool_opt = MockSimpleTool("tool_opt", fail=True)
    tool_final = MockSimpleTool("tool_final", {"final": True})
    registry.register(tool_req)
    registry.register(tool_opt)
    registry.register(tool_final)

    stages = [
        PipelineStageDefinition(
            stage_id="stg_1",
            name="Stage 1",
            stage_category=StageCategory.INGESTION,
            tool_id="tool_req",
            output_keys=["doc_id"],
            optional=False,
        ),
        PipelineStageDefinition(
            stage_id="stg_2",
            name="Stage 2",
            stage_category=StageCategory.UNDERSTANDING,
            tool_id="tool_opt",
            dependencies=["stg_1"],
            optional=True,  # Optional failure should not halt pipeline
            retry_limit=0,
        ),
        PipelineStageDefinition(
            stage_id="stg_3",
            name="Stage 3",
            stage_category=StageCategory.REPORTING,
            tool_id="tool_final",
            dependencies=["stg_1"],  # Depends only on stg_1
            optional=False,
        ),
    ]

    p_def = PipelineDefinition(
        pipeline_id="test_partial_pipe",
        version="1.0.0",
        name="Test Partial",
        description="Testing optional stage failure",
        stages=stages,
    )

    executor = StageExecutor(engine)
    pipeline = DocumentIntelligencePipeline(p_def, executor)

    ctx = PipelineContext(initial_inputs={"source_path": "data/raw/sample.pdf"})
    exec_res = pipeline.execute(ctx)

    assert exec_res.status == PipelineStatus.PARTIALLY_COMPLETED
    assert exec_res.stages[0].status == StageStatus.COMPLETED
    assert exec_res.stages[1].status == StageStatus.FAILED
    assert exec_res.stages[2].status == StageStatus.COMPLETED
    assert len(exec_res.errors) == 1
    assert "Simulated failure" in exec_res.errors[0]


def test_pipeline_checkpoint_persistence_and_crash_resumption(tmp_path: Any) -> None:
    """Verify stage checkpoints serialize outputs and resume stages (Finding 2E-04)."""
    from datetime import UTC, datetime

    from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus
    from docagent.persistence.sqlite_repository import SQLiteTaskRepository

    db_path = tmp_path / "resume_test.db"
    repo = SQLiteTaskRepository(str(db_path))

    # Pre-register document so foreign key constraints pass
    doc_id = "doc_resume_test_001"
    doc_rec = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_resume_123",
        original_filename="resume_doc.pdf",
        file_size_bytes=2048,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/resume_doc.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc_rec)

    # Tool registry with two mock tools
    registry = ToolRegistry()
    t1 = MockSimpleTool("tool_stage_1", output_data={"extracted_data": "val_1"})
    t2 = MockSimpleTool("tool_stage_2", output_data={"final_data": "val_2"})
    registry.register(t1)
    registry.register(t2)
    engine = ToolExecutionEngine(registry)

    stages = [
        PipelineStageDefinition(
            stage_id="stage_1",
            name="Stage 1",
            stage_category=StageCategory.INGESTION,
            tool_id="tool_stage_1",
            output_keys=["extracted_data"],
            optional=False,
        ),
        PipelineStageDefinition(
            stage_id="stage_2",
            name="Stage 2",
            stage_category=StageCategory.REPORTING,
            tool_id="tool_stage_2",
            required_inputs=["extracted_data"],
            output_keys=["final_data"],
            dependencies=["stage_1"],
            optional=False,
        ),
    ]

    p_def = PipelineDefinition(
        pipeline_id="resume_test_pipeline",
        version="1.0.0",
        name="Resume Test Pipeline",
        description="Testing checkpoint resumption",
        stages=stages,
    )

    # Run 1: execute stage 1 only
    p_def_stage1 = p_def.model_copy(update={"stages": [stages[0]]})
    executor_1 = StageExecutor(engine)
    pipeline_1 = DocumentIntelligencePipeline(p_def_stage1, executor_1, repository=repo)

    ctx_1 = PipelineContext(
        execution_id="exec_run_1",
        initial_inputs={"source_path": "data/raw/resume_doc.pdf", "document_id": doc_id},
    )
    exec_res_1 = pipeline_1.execute(ctx_1)
    assert exec_res_1.status == PipelineStatus.COMPLETED

    # Verify stage 1 was checkpointed with serialized output
    job_1 = repo.get_document_job("job_exec_run_1_stage_1")
    assert job_1 is not None
    assert job_1.status == "COMPLETED"
    assert job_1.result_json is not None
    assert "extracted_data" in job_1.result_json

    # Reset call count on tool 1 to verify it does NOT execute again
    t1_mock = MockSimpleTool("tool_stage_1", output_data={"extracted_data": "val_1"})
    t1_mock.execute = MagicMock(return_value={"extracted_data": "val_1"})  # type: ignore[method-assign]
    registry_resumed = ToolRegistry()
    registry_resumed.register(t1_mock)
    registry_resumed.register(t2)
    engine_resumed = ToolExecutionEngine(registry_resumed)

    # Run 2: resume full pipeline for the same document
    executor_2 = StageExecutor(engine_resumed)
    pipeline_2 = DocumentIntelligencePipeline(p_def, executor_2, repository=repo)

    ctx_2 = PipelineContext(
        execution_id="exec_run_2",
        initial_inputs={"source_path": "data/raw/resume_doc.pdf", "document_id": doc_id},
    )
    exec_res_2 = pipeline_2.execute(ctx_2, resume=True)

    # Verify pipeline completed successfully
    assert exec_res_2.status == PipelineStatus.COMPLETED
    assert len(exec_res_2.stages) == 2
    # Verify stage 1 tool was skipped and not called
    t1_mock.execute.assert_not_called()
    # Verify stage 2 successfully read the restored extracted_data
    assert ctx_2.get("extracted_data") == "val_1"
    assert ctx_2.get("final_data") == "val_2"
