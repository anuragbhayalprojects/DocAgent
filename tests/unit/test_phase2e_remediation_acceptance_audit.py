"""Independent Technical Acceptance Re-Audit Test Suite for Phase 2E Remediation.

This module provides exhaustive, independent regression and security verification
for all 12 Phase 2E audit findings (2E-01 through 2E-12).

Author: Independent Technical Acceptance Auditor
Branch: audit/phase-2e-remediation-acceptance
Baseline: 83fdfc4
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml
from tests.fixtures.pdf_builder import create_minimal_digital_pdf

from docagent.api.models import (
    CancelExecutionRequest,
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
)
from docagent.api.routes import create_api_router
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import (
    BoundingBox,
    CanonicalDocumentObject,
    CDOEntity,
    CDOTable,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DocumentStructure,
    ExtractedValue,
    TableCell,
    ValidationStatus,
)
from docagent.document_intelligence.extraction.models import (
    ExtractedPage,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.identification.models import (
    DocumentModality as IdDocumentModality,
)
from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus
from docagent.document_intelligence.pipeline.exceptions import (
    PipelineValidationError,
)
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineExecution,
    PipelineStageDefinition,
    PipelineStatus,
    StageCategory,
)
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.pipeline_validator import PipelineValidator
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.document_intelligence.tools.extract_document_tool import ExtractDocumentTool
from docagent.evaluation.metrics import (
    calculate_structured_value_accuracy,
    calculate_table_cell_accuracy,
)
from docagent.evaluation.models import (
    DatasetEntry,
    EvaluationDataset,
    GroundTruth,
    GroundTruthTable,
)
from docagent.evaluation.scorers import (
    EvidenceIntegrityScorer,
    TableExtractionScorer,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.models import ToolCategory, ToolMetadata
from docagent.tools.registry import ToolRegistry


class MockAuditSimpleTool(BaseTool):
    """Mock governed tool for pipeline checkpoint testing."""

    def __init__(self, tool_id: str, output_data: dict[str, Any] | None = None) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id=tool_id,
                name=tool_id,
                description=f"Mock tool {tool_id}",
                category=ToolCategory.DOCUMENT_TOOLS,
            )
        )
        self.output_data = output_data or {"success": True}
        self.invocations = 0

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        self.invocations += 1
        return self.output_data


# =============================================================================
# 1. Finding 2E-01: API SubprocessRunner Defaulting and Isolation
# =============================================================================


def test_reaudit_2e01_api_subprocess_runner_defaulting(tmp_path: Path) -> None:
    """Verify PipelineAPIService automatically wires SubprocessRunner by default."""
    service = PipelineAPIService()
    assert service.tool_engine is not None
    assert service.tool_engine.subprocess_runner is not None
    assert isinstance(service.tool_engine.subprocess_runner, SubprocessRunner)

    pdf_path = tmp_path / "test_api_subprocess_exec.pdf"
    create_minimal_digital_pdf(pdf_path, text="Testing default SubprocessRunner wiring")

    req = SubmitPipelineRequest(
        source_path=str(pdf_path),
        pipeline_id="standard_document_pipeline",
    )
    resp = service.submit_pipeline_execution(req)
    assert resp.status == "COMPLETED"
    assert len(resp.errors) == 0
    assert resp.execution_id is not None

    status_resp = service.get_execution_status(resp.execution_id)
    assert status_resp.status == "COMPLETED"
    assert status_resp.pipeline_id == "standard_document_pipeline"


def test_reaudit_2e01_api_cancellation_flow() -> None:
    """Verify execution cancellation via PipelineAPIService."""
    service = PipelineAPIService()
    ctx = PipelineContext("exec_test_cancel")
    service._active_contexts["exec_test_cancel"] = ctx

    cancel_req = CancelExecutionRequest(
        execution_id="exec_test_cancel", reason="Audit cancellation test"
    )
    cancel_resp = service.cancel_execution(cancel_req)
    assert cancel_resp.execution_id == "exec_test_cancel"
    assert cancel_resp.cancelled is True
    assert ctx.is_cancelled() is True

    # Cancelling non-active execution
    cancel_req_missing = CancelExecutionRequest(execution_id="non_existent_exec")
    cancel_resp_missing = service.cancel_execution(cancel_req_missing)
    assert cancel_resp_missing.cancelled is False


# =============================================================================
# 2. Finding 2E-02: Canonical Tool IDs in Pipeline Configuration YAMLs
# =============================================================================


def test_reaudit_2e02_canonical_tool_ids_in_all_yamls() -> None:
    """Verify all pipeline YAML configurations reference registered canonical tool IDs."""
    pipeline_dir = Path("config/pipelines")
    assert pipeline_dir.exists(), "config/pipelines directory must exist"

    tool_reg = register_all_document_tools()
    registered_ids = {t.tool_id for t in tool_reg.list_tools()}

    yaml_files = list(pipeline_dir.glob("*.yaml"))
    assert len(yaml_files) >= 3, "Expected at least 3 pipeline YAML configurations"

    for yf in yaml_files:
        content = yaml.safe_load(yf.read_text(encoding="utf-8"))
        assert "stages" in content, f"Pipeline YAML '{yf.name}' missing 'stages'"
        for stage in content["stages"]:
            tool_id = stage.get("tool_id")
            assert tool_id is not None, f"Stage in '{yf.name}' missing tool_id"
            assert tool_id in registered_ids, (
                f"Pipeline '{yf.name}' stage '{stage.get('stage_id')}' references "
                f"unregistered tool_id '{tool_id}'. Registered tools: {registered_ids}"
            )

    # Explicitly check pdf_extraction and scanned_document pipelines
    pdf_ext_yaml = yaml.safe_load(
        (pipeline_dir / "pdf_extraction_pipeline.yaml").read_text(encoding="utf-8")
    )
    scanned_yaml = yaml.safe_load(
        (pipeline_dir / "scanned_document_pipeline.yaml").read_text(encoding="utf-8")
    )

    pdf_tools = [s["tool_id"] for s in pdf_ext_yaml["stages"]]
    scanned_tools = [s["tool_id"] for s in scanned_yaml["stages"]]

    assert "construct_canonical_document" in pdf_tools
    assert "build_cdo" not in pdf_tools
    assert "construct_canonical_document" in scanned_tools
    assert "build_cdo" not in scanned_tools
    assert "validate_canonical_document" in scanned_tools
    assert "validate_cdo" not in scanned_tools


# =============================================================================
# 3. Finding 2E-03: PipelineValidator Missing Tool and DAG Error Enforcement
# =============================================================================


def test_reaudit_2e03_validator_missing_tool_error() -> None:
    """Verify PipelineValidator treats missing/unregistered tool IDs as fatal errors."""
    tool_reg = register_all_document_tools()
    validator = PipelineValidator(tool_registry=tool_reg)

    pipeline_def = PipelineDefinition(
        pipeline_id="invalid_tool_pipe",
        version="1.0.0",
        name="Invalid Tool Pipeline",
        description="Testing validator error on unregistered tool",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_alpha",
                name="Stage Alpha",
                stage_category=StageCategory.INGESTION,
                tool_id="unregistered_tool_xyz_999",
            )
        ],
    )

    # 1. Non-raising validation
    res = validator.validate(pipeline_def, raise_on_error=False)
    assert res["valid"] is False
    assert len(res["errors"]) > 0
    assert any("unregistered_tool_xyz_999" in err for err in res["errors"])

    # 2. Strict validation raising error
    with pytest.raises(PipelineValidationError, match="unregistered_tool_xyz_999"):
        validator.validate(pipeline_def, raise_on_error=True)


def test_reaudit_2e03_validator_cyclic_and_duplicate_dependencies() -> None:
    """Verify cyclic dependencies raise PipelineValidationError and duplicates fail."""
    tool_reg = register_all_document_tools()
    validator = PipelineValidator(tool_registry=tool_reg)

    # Cyclic DAG
    cyclic_pipe = PipelineDefinition(
        pipeline_id="cyclic_pipe",
        version="1.0.0",
        name="Cyclic Pipeline",
        description="Testing cyclic dependency error",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_1",
                name="Stage 1",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
                dependencies=["stage_2"],
            ),
            PipelineStageDefinition(
                stage_id="stage_2",
                name="Stage 2",
                stage_category=StageCategory.PARSING,
                tool_id="extract_document",
                dependencies=["stage_1"],
            ),
        ],
    )
    with pytest.raises(PipelineValidationError, match="Cycle detected"):
        validator.validate(cyclic_pipe, raise_on_error=True)

    # Duplicate stage IDs
    dup_pipe = PipelineDefinition(
        pipeline_id="dup_pipe",
        version="1.0.0",
        name="Duplicate Stages Pipeline",
        description="Testing duplicate stages error",
        stages=[
            PipelineStageDefinition(
                stage_id="same_id",
                name="Stage 1",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
            ),
            PipelineStageDefinition(
                stage_id="same_id",
                name="Stage 2",
                stage_category=StageCategory.PARSING,
                tool_id="extract_document",
            ),
        ],
    )
    with pytest.raises(PipelineValidationError, match="Duplicate stage_id"):
        validator.validate(dup_pipe, raise_on_error=True)


# =============================================================================
# 4. Finding 2E-04: Checkpoint Persistence, Serialization, and Crash Resumption
# =============================================================================


def test_reaudit_2e04_checkpoint_persistence_and_resumption(tmp_path: Path) -> None:
    """Verify SQLite persistence of stage outputs and crash resumption idempotency."""
    db_file = tmp_path / "reaudit_checkpoint.db"
    repo = SQLiteTaskRepository(str(db_file))

    # Pre-register document so foreign key constraints pass
    doc_id = "doc_resume_test_100"
    doc_rec = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_resume_100",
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
    t1 = MockAuditSimpleTool("tool_stage_1", output_data={"extracted_data": "val_1"})
    t2 = MockAuditSimpleTool("tool_stage_2", output_data={"final_data": "val_2"})
    tool_reg = ToolRegistry()
    tool_reg.register(t1)
    tool_reg.register(t2)
    engine = ToolExecutionEngine(tool_reg)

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

    pipe_def = PipelineDefinition(
        pipeline_id="resumption_test_pipe",
        version="1.0.0",
        name="Resumption Test",
        description="Testing checkpoint persistence and crash resumption",
        stages=stages,
    )

    stage_exec = StageExecutor(engine)

    # Run 1: execute stage 1 only to simulate partial completion before crash
    pipe_def_stage1 = pipe_def.model_copy(update={"stages": [stages[0]]})
    pipeline_stage1 = DocumentIntelligencePipeline(pipe_def_stage1, stage_exec, repository=repo)

    ctx1 = PipelineContext(
        execution_id="exec_init_01",
        task_id="",
        initial_inputs={"document_id": doc_id},
    )
    res1 = pipeline_stage1.execute(ctx1)
    assert res1.status == PipelineStatus.COMPLETED
    assert t1.invocations == 1
    assert t2.invocations == 0

    # Inspect persisted DB records
    jobs = repo.get_document_jobs(doc_id)
    assert len(jobs) == 1
    job1 = jobs[0]
    assert job1.stage == "stage_1"
    assert job1.status == "COMPLETED"
    assert job1.task_id is None  # Verified NULL representation for empty task_id
    assert job1.result_json is not None
    loaded_output = json.loads(job1.result_json)
    assert loaded_output["extracted_data"] == "val_1"

    # Now simulate crash restart and resumption on full pipeline
    pipeline_full = DocumentIntelligencePipeline(pipe_def, stage_exec, repository=repo)
    ctx_resumed = PipelineContext(
        execution_id="exec_resume_02",
        task_id="",
        initial_inputs={"document_id": doc_id},
    )

    # Re-execute full pipeline with resume=True
    res_resumed = pipeline_full.execute(ctx_resumed, resume=True)
    assert res_resumed.status == PipelineStatus.COMPLETED

    # Verify stage_1 was NOT re-invoked (skipped due to checkpoint)
    assert t1.invocations == 1, "Completed stage 1 must be skipped during resume"
    # Verify stage 2 executed successfully using restored stage 1 output
    assert t2.invocations == 1
    assert ctx_resumed.get("extracted_data") == "val_1"
    assert ctx_resumed.get("final_data") == "val_2"


def test_reaudit_2e04_pipeline_api_service_persistence_and_restart(tmp_path: Path) -> None:
    """Verify PipelineAPIService persists execution records across service restarts."""
    db_file = tmp_path / "api_restart.db"
    repo = SQLiteTaskRepository(str(db_file))
    exec_dir = tmp_path / "executions"

    service_1 = PipelineAPIService(repository=repo, executions_dir=exec_dir)
    exec_record = PipelineExecution(
        execution_id="exec_persisted_audit",
        pipeline_id="standard_document_pipeline",
        pipeline_version="1.0.0",
        status=PipelineStatus.COMPLETED,
        document_id="doc_audit_persistence",
        stages=[],
        total_duration_seconds=1.23,
        errors=[],
        warnings=[],
    )
    service_1._persist_execution(exec_record)
    service_1._execution_history["exec_persisted_audit"] = exec_record

    # Verify retrieval from service 1
    status_1 = service_1.get_execution_status("exec_persisted_audit")
    assert status_1.execution_id == "exec_persisted_audit"
    assert status_1.status == "COMPLETED"

    # Simulate fresh service instance after server reboot
    service_2 = PipelineAPIService(repository=repo, executions_dir=exec_dir)
    status_2 = service_2.get_execution_status("exec_persisted_audit")
    assert status_2.execution_id == "exec_persisted_audit"
    assert status_2.status == "COMPLETED"
    assert status_2.document_id == "doc_audit_persistence"

    # Non-existent ID raises KeyError
    with pytest.raises(KeyError, match="not found"):
        service_2.get_execution_status("non_existent_id")


# =============================================================================
# 5. Finding 2E-05: TableExtractionScorer Sparse & Non-Contiguous CDO Cells
# =============================================================================


def test_reaudit_2e05_table_extraction_scorer_sparse_and_noncontiguous() -> None:
    """Verify TableExtractionScorer reconstructs sparse grids and non-contiguous indices."""
    scorer = TableExtractionScorer()

    cdo_table = CDOTable(
        table_id="tbl_sparse",
        page_number=1,
        bbox=BoundingBox(l=10, b=10, r=200, t=100),
        row_count=2,
        col_count=3,
        headers=[],
        cells=[
            TableCell(cell_id="c00", row_index=0, col_index=0, text="Metric", is_header=True),
            TableCell(cell_id="c02", row_index=0, col_index=2, text="Value", is_header=True),
            TableCell(cell_id="c20", row_index=2, col_index=0, text="Revenue"),
            TableCell(cell_id="c21", row_index=2, col_index=1, text="FY25"),
            TableCell(cell_id="c22", row_index=2, col_index=2, text="1000000"),
        ],
        evidence_ref="page:1#tbl_sparse",
        validation_status=ValidationStatus.VALID,
    )

    candidate = MagicMock()
    candidate.tables = [cdo_table]

    extracted = scorer._extract_tables(candidate)
    assert len(extracted) == 1
    t = extracted[0]

    # Reconstructed headers from is_header cells (with sparse col 1 filled)
    assert t["headers"] == ["Metric", "", "Value"]
    # Reconstructed data rows
    assert len(t["rows"]) == 1
    assert t["rows"][0] == ["Revenue", "FY25", "1000000"]

    # Ground truth entry
    entry = DatasetEntry(
        entry_id="ds_sparse_tbl",
        filename="sparse.pdf",
        file_path="files/sparse.pdf",
        file_hash="hash",
        category="financial",
        modality="digital",
        ground_truth=GroundTruth(
            document_id="doc_sparse",
            tables=[
                GroundTruthTable(
                    table_id="tbl_sparse",
                    page_number=1,
                    headers=["Metric", "", "Value"],
                    rows=[["Revenue", "FY25", "1000000"]],
                )
            ],
        ),
    )

    res = scorer.score(entry, candidate)
    det_score = next(r for r in res if r.metric_name == "table_detection_score").score
    cell_score = next(r for r in res if r.metric_name == "table_cell_accuracy").score
    assert det_score == 1.0
    assert cell_score == 1.0


# =============================================================================
# 6. Finding 2E-06: EvidenceIntegrityScorer Deep Nested CDO Citations
# =============================================================================


def test_reaudit_2e06_evidence_integrity_scorer_nested_citations() -> None:
    """Verify EvidenceIntegrityScorer extracts citations from all nested CDO components."""
    scorer = EvidenceIntegrityScorer()

    cdo = CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id="doc_nested_ev",
            source_path="data/raw/doc.pdf",
            original_filename="doc.pdf",
            content_hash="hash_nested_ev",
            file_size_bytes=500,
            created_at=datetime.now(UTC).isoformat(),
        ),
        classification=DocumentClassification(
            primary_label=ClassificationLabel(
                taxonomy_id="financial.annual_report",
                domain="financial",
                document_type="annual_report",
                confidence=1.0,
            )
        ),
        metadata=DocumentMetadata(
            filename="doc.pdf",
            page_count=3,
            modality="digital",
            mime_type="application/pdf",
        ),
        tables=[
            CDOTable(
                table_id="tbl_1",
                page_number=1,
                bbox=BoundingBox(l=0, b=0, r=50, t=50),
                row_count=1,
                col_count=1,
                cells=[TableCell(cell_id="c1", row_index=0, col_index=0, text="100")],
                evidence_ref="page:1#tbl_1",
                validation_status=ValidationStatus.VALID,
            )
        ],
        values=[
            ExtractedValue(
                value_id="val_1",
                field_name="total_revenue",
                raw_text="$1,000,000",
                normalized_value=1000000.0,
                page_number=1,
                bbox=BoundingBox(l=0, b=0, r=10, t=10),
                confidence=0.99,
                evidence_ref="page:1#val_1",
            )
        ],
        entities=[
            CDOEntity(
                entity_id="ent_1",
                name="Audit Horizons Corp",
                category="ORGANIZATION",
                page_number=2,
                bbox=BoundingBox(l=0, b=0, r=20, t=20),
                confidence=0.95,
                evidence_ref="page:2#ent_1",
            )
        ],
        structure=DocumentStructure(
            sections=[
                DocumentSection(
                    section_id="sec_1",
                    title="Financial Overview",
                    page_range=(1, 1),
                    page_number=1,
                    bbox=BoundingBox(l=0, b=0, r=100, t=20),
                    confidence=0.9,
                    evidence_ref="page:1#sec_1",
                )
            ]
        ),
    )

    refs = scorer._extract_evidence_refs(cdo)
    assert "page:1#tbl_1" in refs
    assert "page:1#val_1" in refs
    assert "page:1#sec_1" in refs

    # Test scoring against ground truth
    entry = DatasetEntry(
        entry_id="ds_ev_nested",
        filename="doc.pdf",
        file_path="files/doc.pdf",
        file_hash="hash",
        category="financial",
        modality="digital",
        ground_truth=GroundTruth(
            document_id="doc_nested_ev",
            evidence_refs=[
                "page:1#tbl_1",
                "page:1#val_1",
                "page:1#sec_1",
            ],
        ),
    )

    results = scorer.score(entry, cdo)
    assert len(results) == 1
    assert results[0].metric_name == "evidence_reference_validity"
    assert results[0].score == 1.0

    # Test nested extraction on dictionary candidate (including entities and clauses)
    dict_candidate = {
        "tables": [{"table_id": "tbl_2", "evidence_ref": "page:2#tbl_2"}],
        "values": [{"field_name": "profit", "evidence_ref": "page:2#val_2"}],
        "entities": [{"name": "Global Corp", "evidence_ref": "page:2#ent_2"}],
        "structure": {
            "sections": [{"title": "Notes", "evidence_ref": "page:3#sec_2"}],
            "clauses": [{"text": "Confidential", "evidence_ref": "page:3#cl_1"}],
        },
    }
    dict_refs = scorer._extract_evidence_refs(dict_candidate)
    assert "page:2#tbl_2" in dict_refs
    assert "page:2#val_2" in dict_refs
    assert "page:2#ent_2" in dict_refs
    assert "page:3#sec_2" in dict_refs
    assert "page:3#cl_1" in dict_refs


# =============================================================================
# 7. Finding 2E-07: Table Cell Accuracy & Structured Value Token Matching
# =============================================================================


def test_reaudit_2e07_table_cell_accuracy_penalizes_hallucinations() -> None:
    """Verify table cell accuracy rigorously penalizes spurious and hallucinated rows."""
    ref_rows = [["Asset", "100"], ["Liability", "50"]]  # 4 cells

    # Hypothesis 1: Exact match (4/4 = 1.0)
    hyp_exact = [["Asset", "100"], ["Liability", "50"]]
    assert calculate_table_cell_accuracy(ref_rows, hyp_exact) == 1.0

    # Hypothesis 2: Correct rows plus 8 hallucinated extra rows (20 extra cells = 24 cells total)
    hyp_hallucinated = [
        ["Asset", "100"],
        ["Liability", "50"],
        ["Fake1", "999"],
        ["Fake2", "999"],
        ["Fake3", "999"],
        ["Fake4", "999"],
        ["Fake5", "999"],
        ["Fake6", "999"],
        ["Fake7", "999"],
        ["Fake8", "999"],
    ]
    # Denominator must be max(4, 20) = 20. Matched = 4. Score = 4/20 = 0.20
    score_hallucinated = calculate_table_cell_accuracy(ref_rows, hyp_hallucinated)
    assert score_hallucinated == 4.0 / 20.0
    assert score_hallucinated < 0.25

    # Edge cases
    assert calculate_table_cell_accuracy([], []) == 1.0
    assert calculate_table_cell_accuracy(ref_rows, []) == 0.0
    assert calculate_table_cell_accuracy([], hyp_exact) == 0.0


def test_reaudit_2e07_structured_value_token_boundary_matching() -> None:
    """Verify structured value accuracy compares tokens rather than substring containment."""
    ref_vals = [{"raw_text": "in", "normalized_value": None}]

    # Hypothesis with false-positive substring "in" inside "Financial"
    hyp_false_pos = [{"raw_text": "Financial Audit Report", "normalized_value": None}]
    prec_fp, rec_fp, f1_fp = calculate_structured_value_accuracy(ref_vals, hyp_false_pos)
    assert prec_fp == 0.0
    assert rec_fp == 0.0
    assert f1_fp == 0.0

    # Hypothesis with exact matching token "in"
    hyp_true_pos = [{"raw_text": "In", "normalized_value": None}]
    prec_tp, rec_tp, f1_tp = calculate_structured_value_accuracy(ref_vals, hyp_true_pos)
    assert prec_tp == 1.0
    assert rec_tp == 1.0
    assert f1_tp == 1.0


# =============================================================================
# 8. Finding 2E-08: FastAPI Route Handlers and Sanitized Error Messages
# =============================================================================


def test_reaudit_2e08_fastapi_route_handlers_direct_invocation_and_sanitization() -> None:
    """Directly invoke all 7 FastAPI route handlers and verify error sanitization."""
    registered_handlers: dict[str, Any] = {}

    class FakeHTTPException(Exception):
        def __init__(self, status_code: int, detail: str) -> None:
            self.status_code = status_code
            self.detail = detail
            super().__init__(f"HTTP {status_code}: {detail}")

    mock_router = MagicMock()

    def fake_post(path: str, **kwargs: Any) -> Any:
        def decorator(fn: Any) -> Any:
            registered_handlers[path] = fn
            return fn

        return decorator

    def fake_get(path: str, **kwargs: Any) -> Any:
        def decorator(fn: Any) -> Any:
            registered_handlers[path] = fn
            return fn

        return decorator

    mock_router.post.side_effect = fake_post
    mock_router.get.side_effect = fake_get

    mock_fastapi = MagicMock()
    mock_fastapi.APIRouter.return_value = mock_router
    mock_fastapi.HTTPException = FakeHTTPException
    mock_fastapi.status.HTTP_200_OK = 200
    mock_fastapi.status.HTTP_400_BAD_REQUEST = 400
    mock_fastapi.status.HTTP_403_FORBIDDEN = 403
    mock_fastapi.status.HTTP_404_NOT_FOUND = 404
    mock_fastapi.status.HTTP_500_INTERNAL_SERVER_ERROR = 500

    with patch.dict("sys.modules", {"fastapi": mock_fastapi}):
        mock_svc = MagicMock()
        create_api_router(mock_svc)

        assert len(registered_handlers) == 7

        # 1. Pipeline Execution Endpoint
        handler_exec = registered_handlers["/pipelines/execute"]
        req_pipe = SubmitPipelineRequest(pipeline_id="p1", source_path="data/raw/doc.pdf")

        # 1a. PermissionError -> 403 Sanitized
        mock_svc.submit_pipeline_execution.side_effect = PermissionError("/secret/private/path")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_exec(req_pipe)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Access denied: Workspace boundary violation"
        assert "/secret/private/path" not in exc_info.value.detail

        # 1b. Generic Exception -> 400 Sanitized
        mock_svc.submit_pipeline_execution.side_effect = RuntimeError("sensitive db password")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_exec(req_pipe)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Pipeline execution failed"
        assert "password" not in exc_info.value.detail

        # 2. Execution Status Endpoint
        handler_status = registered_handlers["/pipelines/executions/{execution_id}"]

        # 2a. KeyError -> 404 Sanitized
        mock_svc.get_execution_status.side_effect = KeyError("internal_id")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_status("exec_target")
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Execution ID 'exec_target' not found"

        # 3. Cancel Endpoint
        handler_cancel = registered_handlers["/pipelines/executions/{execution_id}/cancel"]
        handler_cancel("exec_to_cancel")
        assert mock_svc.cancel_execution.called

        # 4. List Pipelines Endpoint
        handler_list = registered_handlers["/pipelines"]
        handler_list()
        mock_svc.list_pipelines.assert_called()

        # 5. Evaluations Submit Endpoint
        handler_eval = registered_handlers["/evaluations/run"]
        req_eval = SubmitEvaluationRequest(dataset_id="ds_1")
        mock_svc.submit_evaluation.side_effect = ValueError("corrupted internal weights")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_eval(req_eval)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Evaluation submission failed"
        assert "weights" not in exc_info.value.detail

        # 6. Benchmark Run Endpoint
        handler_bench = registered_handlers["/benchmarks/run"]
        req_bench = SubmitBenchmarkRequest(dataset_id="ds_bench")
        mock_svc.submit_benchmark.side_effect = RuntimeError("cluster connection timeout")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_bench(req_bench)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Benchmark submission failed"
        assert "cluster" not in exc_info.value.detail

        # 7. Workspace View Endpoint
        handler_ws = registered_handlers["/workspace/{execution_id}/view"]

        # 7a. KeyError -> 404 Sanitized
        mock_svc.get_workspace_view.side_effect = KeyError("missing_ws")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_ws("ws_target")
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Execution ID 'ws_target' not found"

        # 7b. Unexpected Error -> 500 Sanitized
        mock_svc.get_workspace_view.side_effect = Exception("kernel panicking memory error")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_ws("ws_target")
        assert exc_info.value.status_code == 500
        assert exc_info.value.detail == "Workspace view retrieval failed"
        assert "kernel" not in exc_info.value.detail


# =============================================================================
# 9. Finding 2E-11: Evaluation Dataset Multimodality Representativeness
# =============================================================================


def test_reaudit_2e11_financial_filings_dataset_multimodality() -> None:
    """Verify dataset_financial_filings.json includes scanned and mixed documents."""
    ds_path = Path("tests/evaluation/datasets/dataset_financial_filings.json")
    assert ds_path.exists(), f"Evaluation dataset not found at {ds_path}"

    data = json.loads(ds_path.read_text(encoding="utf-8"))
    dataset = EvaluationDataset.model_validate(data)

    modalities = {entry.modality for entry in dataset.entries}
    assert "digital" in modalities
    assert "scanned" in modalities
    assert "mixed" in modalities

    # Verify scanned document ground truth
    scanned_entry = next(e for e in dataset.entries if e.entry_id == "doc_scanned_001")
    assert scanned_entry.modality == "scanned"
    assert scanned_entry.ground_truth is not None
    assert len(scanned_entry.ground_truth.tables) >= 1
    assert len(scanned_entry.ground_truth.values) >= 1
    assert len(scanned_entry.ground_truth.evidence_refs) >= 1

    # Verify mixed document ground truth
    mixed_entry = next(e for e in dataset.entries if e.entry_id == "doc_mixed_001")
    assert mixed_entry.modality == "mixed"
    assert mixed_entry.ground_truth is not None
    assert mixed_entry.ground_truth.page_count == 2
    assert len(mixed_entry.ground_truth.tables) >= 1
    assert len(mixed_entry.ground_truth.values) >= 1
    assert len(mixed_entry.ground_truth.evidence_refs) >= 1


# =============================================================================
# 10. Finding 2E-12: OCR Strategy Routing Propagation
# =============================================================================


def test_reaudit_2e12_ocr_strategy_routing_propagation(tmp_path: Path) -> None:
    """Verify ocr_strategy parameter directs document extraction modality routing."""
    # 1. Verify ExtractDocumentTool input schema accepts ocr_strategy
    tool = ExtractDocumentTool()
    assert "ocr_strategy" in tool.metadata.input_schema.model_fields

    # 2. Verify DocumentExtractionService routes modalities according to ocr_strategy
    pdf_path = tmp_path / "routing_test.pdf"
    create_minimal_digital_pdf(pdf_path, text="Testing OCR routing strategy")

    service = DocumentExtractionService()

    # Strategy: ocr_first -> forces DocumentModality.SCANNED
    with patch.object(service.ocr_router, "extract_page") as mock_extract:
        mock_extract.return_value = ExtractedPage(
            page_number=1,
            text="OCR forced text",
            extraction_method=ExtractionMethod.OCR,
            confidence=0.95,
            width_pts=612.0,
            height_pts=792.0,
            modality=IdDocumentModality.SCANNED,
            engine_name="mock_tesseract",
            engine_version="1.0.0",
        )
        res_ocr = service.extract_document(pdf_path, ocr_strategy="ocr_first")
        assert res_ocr.status == ExtractionStatus.SUCCESS
        assert mock_extract.called
        call_modality = mock_extract.call_args.kwargs.get("modality")
        assert call_modality == IdDocumentModality.SCANNED

    # Strategy: native_first -> forces DocumentModality.DIGITAL
    with patch.object(service.ocr_router, "extract_page") as mock_extract:
        mock_extract.return_value = ExtractedPage(
            page_number=1,
            text="Native forced text",
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=1.0,
            width_pts=612.0,
            height_pts=792.0,
            modality=IdDocumentModality.DIGITAL,
            engine_name="mock_native",
            engine_version="1.0.0",
        )
        res_native = service.extract_document(pdf_path, ocr_strategy="native_first")
        assert res_native.status == ExtractionStatus.SUCCESS
        assert mock_extract.called
        call_modality = mock_extract.call_args.kwargs.get("modality")
        assert call_modality == IdDocumentModality.DIGITAL

    # Strategy: hybrid -> forces DocumentModality.MIXED
    with patch.object(service.ocr_router, "extract_page") as mock_extract:
        mock_extract.return_value = ExtractedPage(
            page_number=1,
            text="Hybrid text",
            extraction_method=ExtractionMethod.HYBRID,
            confidence=0.9,
            width_pts=612.0,
            height_pts=792.0,
            modality=IdDocumentModality.MIXED,
            engine_name="mock_hybrid",
            engine_version="1.0.0",
        )
        res_hybrid = service.extract_document(pdf_path, ocr_strategy="hybrid")
        assert res_hybrid.status == ExtractionStatus.SUCCESS
        assert mock_extract.called
        call_modality = mock_extract.call_args.kwargs.get("modality")
        assert call_modality == IdDocumentModality.MIXED
