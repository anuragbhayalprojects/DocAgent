"""Tests for DocAgent Phase 2B application features: Document Library, Exports, and Audit Remediations."""

from __future__ import annotations

import io
from pathlib import Path
import openpyxl
import pytest

from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDODerivedData,
    CDOFigure,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    CDOTable,
    CDOTableCell,
    DocumentIdentity,
    DocumentMetadata,
)
from docagent.document_intelligence.extraction.models import BoundingBox
from docagent.workflows import (
    DAGCompiler,
    FailureAction,
    StepDefinition,
    StepRegistry,
    WorkflowCompilationError,
    WorkflowDefinition,
)
from docagent.workflows.execution import evaluate_condition_expression
from docagent.workflows.steps.builtins import register_builtin_steps


def _create_minimal_cdo(doc_id: str = "doc_test123") -> CanonicalDocumentObject:
    return CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id=doc_id,
            original_filename="financial_report.pdf",
            content_hash="abc123hash",
            file_size_bytes=1024,
            mime_type="application/pdf",
        ),
        metadata=DocumentMetadata(
            title="Q3 Financial Report",
            document_type="financial_statement",
            domain="finance",
        ),
        evidence=CDOSourceEvidence(
            fragments=(),
            content_hash="abc123hash",
        ),
        reconstruction=CDOReconstructedDocument(
            pages=(
                CDOPage(
                    page_number=1,
                    width_pts=612.0,
                    height_pts=792.0,
                ),
            ),
            tables=(
                CDOTable(
                    table_id="table_1",
                    page_number=1,
                    bbox=BoundingBox(l=50.0, b=500.0, r=400.0, t=600.0),
                    cells=(
                        CDOTableCell(cell_id="c1", row_index=0, col_index=0, raw_text="Header 1"),
                        CDOTableCell(cell_id="c2", row_index=0, col_index=1, raw_text="Header 2"),
                        CDOTableCell(cell_id="c3", row_index=1, col_index=0, raw_text="Val A"),
                        CDOTableCell(cell_id="c4", row_index=1, col_index=1, raw_text="100"),
                    ),
                ),
            ),
            figures=(),
            sections=(),
            headings=(),
            clauses=(),
        ),
        derived_data=CDODerivedData(
            values=(),
            entities=(),
            relationships=(),
        ),
        interpretation=CDOInterpretation(
            primary_domain="finance",
            document_type="financial_statement",
        ),
    )


def test_export_document_json_and_excel(tmp_path: Path) -> None:
    """Verify PipelineAPIService.export_document generates valid JSON and Excel workbooks."""
    service = PipelineAPIService()
    cdo = _create_minimal_cdo("doc_export_test")

    # Mock get_cdo on service
    service.get_cdo = lambda doc_id: cdo  # type: ignore

    # Test JSON export
    json_bytes, mime_json, fn_json = service.export_document("doc_export_test", export_format="json")
    assert mime_json == "application/json"
    assert fn_json.endswith(".json")
    assert b"financial_report.pdf" in json_bytes
    assert b"doc_export_test" in json_bytes

    # Test Excel export
    xlsx_bytes, mime_xlsx, fn_xlsx = service.export_document("doc_export_test", export_format="xlsx")
    assert mime_xlsx == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert fn_xlsx.endswith(".xlsx")

    # Inspect openpyxl workbook
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert "Summary" in wb.sheetnames
    summary_ws = wb["Summary"]
    summary_text = [cell.value for row in summary_ws.iter_rows() for cell in row if cell.value]
    assert "Document Intelligence Export Summary" in summary_text
    assert "doc_export_test" in summary_text

    # Verify table sheet
    table_sheets = [s for s in wb.sheetnames if s != "Summary"]
    assert len(table_sheets) == 1
    t_ws = wb[table_sheets[0]]
    cell_values = [cell.value for row in t_ws.iter_rows() for cell in row if cell.value]
    assert "Header 1" in cell_values
    assert "Val A" in cell_values
    assert "100" in cell_values


def test_condition_expression_evaluator() -> None:
    """Verify AUD-2A-01 safe condition expression evaluation."""
    context = {
        "status": "COMPLETED",
        "error_count": 0,
        "score": 85.5,
        "env": "production",
    }

    # Equality
    assert evaluate_condition_expression("${status} == 'COMPLETED'", context) is True
    assert evaluate_condition_expression("${status} == 'FAILED'", context) is False
    assert evaluate_condition_expression("${status} != 'FAILED'", context) is True

    # Numeric comparisons
    assert evaluate_condition_expression("${error_count} == 0", context) is True
    assert evaluate_condition_expression("${error_count} > 0", context) is False
    assert evaluate_condition_expression("${score} >= 80", context) is True
    assert evaluate_condition_expression("${score} < 90", context) is True
    assert evaluate_condition_expression("${score} <= 50", context) is False

    # Boolean flags
    assert evaluate_condition_expression("true", context) is True
    assert evaluate_condition_expression("false", context) is False


def test_compiler_nested_param_and_skip_dependents_rejection() -> None:
    """Verify AUD-2A-02 and AUD-2A-03 compiler guards."""
    registry = StepRegistry()
    register_builtin_steps(registry)
    compiler = DAGCompiler(step_registry=registry)

    # AUD-2A-02: Nested parameter reference validation
    wf_invalid_nested = WorkflowDefinition(
        workflow_id="wf_invalid",
        name="test_wf",
        version="1.0.0",
        steps=[
            StepDefinition(
                step_id="step1",
                step_type="inspect_cdo",
                inputs={"nested": {"deep": "${steps.ghost_step.outputs.data}"}},
            )
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="references output from unknown step 'ghost_step'"):
        compiler.compile(wf_invalid_nested)

    # AUD-2A-03: Rejection of SKIP_DEPENDENTS until implemented
    wf_skip_dependents = WorkflowDefinition(
        workflow_id="wf_skip",
        name="test_skip",
        version="1.0.0",
        steps=[
            StepDefinition(
                step_id="step1",
                step_type="inspect_cdo",
                inputs={"document_id": "doc_1"},
                on_failure=FailureAction.SKIP_DEPENDENTS,
            )
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="SKIP_DEPENDENTS.*not currently supported"):
        compiler.compile(wf_skip_dependents)


def test_stage4_processing_strategy_recorded_in_cdo() -> None:
    """Verify Stage 4 strategy selection and explanation are recorded in CDO processing history."""
    from datetime import datetime, UTC
    from docagent.document_intelligence.document_understanding.service import DocumentUnderstandingService
    from docagent.document_intelligence.extraction.models import (
        BlockType,
        DocumentExtractionResult,
        DocumentModality,
        ExtractedBlock,
        ExtractedPage,
        ExtractionMethod,
    )

    page = ExtractedPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        blocks=[
            ExtractedBlock(
                block_id="b1",
                page_number=1,
                block_type=BlockType.PARAGRAPH,
                text="Balance Sheet as of March 31, 2026",
                bbox=BoundingBox(l=50.0, b=700.0, r=300.0, t=720.0),
                extraction_method=ExtractionMethod.NATIVE_PDF,
            ),
            ExtractedBlock(
                block_id="b2",
                page_number=1,
                block_type=BlockType.TABLE_REGION,
                text="Assets | Liabilities | Equity\n1000 | 500 | 500",
                bbox=BoundingBox(l=50.0, b=500.0, r=500.0, t=680.0),
                extraction_method=ExtractionMethod.NATIVE_PDF,
            ),
        ],
    )

    extraction = DocumentExtractionResult(
        document_id="doc_strat_test",
        original_filename="financial_statement.pdf",
        sha256="abc123sha",
        modality=DocumentModality.DIGITAL,
        page_count=1,
        pages=[page],
        started_at=datetime.now(UTC).isoformat(),
        completed_at=datetime.now(UTC).isoformat(),
        status="success",
        file_format="pdf",
    )

    service = DocumentUnderstandingService()
    cdo = service.build_cdo_from_extraction(extraction)

    assert len(cdo.processing_history) >= 2
    strat_entry = cdo.processing_history[0]
    assert strat_entry["stage"] == "processing_strategy_selection"
    assert "route" in strat_entry
    assert "reasoning" in strat_entry
    assert "capabilities_invoked" in strat_entry
    assert "capabilities_skipped" in strat_entry
    assert "parse_digital_pdf" in strat_entry["capabilities_invoked"]
    assert "datalab_chandra_v2" in strat_entry["capabilities_skipped"]
    assert len(strat_entry["reasoning"]) > 10

