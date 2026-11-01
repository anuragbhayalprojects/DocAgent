"""Integration tests for Phase 2E End-to-End Governed Document Intelligence Pipelines."""

from collections.abc import Generator
from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import create_minimal_digital_pdf

from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
)
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import PipelineStatus, StageStatus
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner


@pytest.fixture
def raw_test_pdf() -> Generator[Path, None, None]:
    """Fixture providing a valid digital test PDF in data/raw within workspace boundary."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "pipeline_integration_test.pdf"
    create_minimal_digital_pdf(
        pdf_path,
        text="Audit Horizons Ltd. FY25. Revenue INR 12,34,567.89 Net Profit (1,23,456.00)",
    )
    yield pdf_path
    if pdf_path.exists():
        pdf_path.unlink()


def test_standard_document_pipeline_e2e(raw_test_pdf: Path) -> None:
    """Verify execution of standard_document_pipeline through CDO assembly and validation."""
    registry = register_all_document_tools()
    runner = SubprocessRunner()
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    factory = PipelineFactory(tool_registry=registry)
    pipeline_def = factory.get_pipeline("standard_document_pipeline")

    stage_executor = StageExecutor(execution_engine=engine, stage_registry=StageRegistry())
    pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)

    ctx = PipelineContext(
        initial_inputs={
            "source_path": str(raw_test_pdf),
            "original_filename": raw_test_pdf.name,
        }
    )

    execution = pipeline.execute(ctx)

    # 1. Assert overall completion status
    assert execution.status == PipelineStatus.COMPLETED
    assert execution.duration_seconds > 0.0

    # 2. Check stage executions
    completed_stages = {s.stage_id for s in execution.stages if s.status == StageStatus.COMPLETED}
    assert "ingest" in completed_stages
    assert "identify" in completed_stages
    assert "parse" in completed_stages
    assert "classify" in completed_stages
    assert "sections" in completed_stages
    assert "cdo" in completed_stages
    assert "validate" in completed_stages

    # 3. Assert CDO artifact generated and validated
    cdo = ctx.get("cdo")
    assert cdo is not None
    assert isinstance(cdo, CanonicalDocumentObject)
    assert len(cdo.pages) >= 1
    assert cdo.identity.document_id

    # 4. Check validation passed
    validation = ctx.get("cdo_validation")
    assert validation is not None
    assert validation.get("is_valid") is True


def test_document_analysis_and_export_pipeline_e2e(raw_test_pdf: Path) -> None:
    """Verify document_analysis_pipeline running from ingestion to report generation and export."""
    registry = register_all_document_tools()
    runner = SubprocessRunner()
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    factory = PipelineFactory(tool_registry=registry)
    pipeline_def = factory.get_pipeline("document_analysis_pipeline")

    stage_executor = StageExecutor(execution_engine=engine, stage_registry=StageRegistry())
    pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)

    ctx = PipelineContext(
        initial_inputs={
            "source_path": str(raw_test_pdf),
            "original_filename": raw_test_pdf.name,
            "report_type": "general_summary",
            "export_format": "markdown",
        }
    )

    execution = pipeline.execute(ctx)

    # 1. Assert overall pipeline completed
    assert execution.status == PipelineStatus.COMPLETED

    # 2. Assert transformation and report generation ran
    completed_stages = {s.stage_id for s in execution.stages if s.status == StageStatus.COMPLETED}
    assert "cdo" in completed_stages
    assert "generate_report" in completed_stages
    assert "export" in completed_stages

    # 3. Assert report and exported deliverable artifacts
    assert ctx.get("generated_report") is not None
    assert "primary_export" in ctx.get_artifacts()

    export_artifact = ctx.get_artifacts()["primary_export"]
    assert export_artifact.artifact_type == "md"
    assert Path(export_artifact.storage_path).exists()
    assert export_artifact.file_size_bytes > 0
    assert len(export_artifact.content_hash) == 64  # valid SHA-256

    # Clean up generated artifact
    art_path = Path(export_artifact.storage_path)
    if art_path.exists():
        art_path.unlink()
