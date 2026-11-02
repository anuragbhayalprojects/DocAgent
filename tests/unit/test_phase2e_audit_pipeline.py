"""Phase 2E Independent Technical Acceptance Audit Test Suite.

Probes and validates:
- DAG topological verification, cycle detection, and dependency validation.
- StageExecutor retries, backoff, deadline enforcement, and cooperative cancellation.
- Persistence, state checkpointing, and process restart recovery limitations.
- Task recipes schema validation, intent discovery, and parameter binding.
- Evaluation metrics mathematical accuracy and edge-case vulnerabilities.
- Scorer behavior on Canonical Document Objects (CDO).
- Benchmark runner latency distribution and macOS RSS memory calculation.
- API service default runner vulnerability and route handler coverage.
- Real local execution scenarios (digital, scanned, mixed, analytical, fault injection).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
    create_minimal_scanned_pdf,
)

from docagent.api.models import (
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
)
from docagent.api.routes import create_api_router
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOTable,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    TableCell,
)
from docagent.document_intelligence.pipeline.exceptions import (
    PipelineValidationError,
)
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineExecution,
    PipelineStageDefinition,
    PipelineStatus,
    StageCategory,
    StageExecution,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.pipeline_validator import PipelineValidator
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.document_intelligence.validation.models import ValidationStatus
from docagent.evaluation.benchmark.runner import (
    compute_latency_distribution,
    get_current_rss_mb,
)
from docagent.evaluation.metrics import (
    calculate_cer,
    calculate_structured_value_accuracy,
    calculate_table_cell_accuracy,
    calculate_wer,
    levenshtein_distance,
)
from docagent.evaluation.models import (
    DatasetEntry,
    GroundTruth,
    GroundTruthTable,
)
from docagent.evaluation.scorers import (
    EvidenceIntegrityScorer,
    TableExtractionScorer,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner

# =============================================================================
# 1. Pipeline Topology & DAG Cycle Detection Tests (Audit Dimension A)
# =============================================================================


def test_audit_dag_cycle_detection_self_loop() -> None:
    """Verify validator detects a self-referencing stage cycle."""
    validator = PipelineValidator()
    pipeline = PipelineDefinition(
        pipeline_id="self_loop_pipeline",
        version="1.0.0",
        name="Self Loop Pipeline",
        description="Testing self-loop cycle",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_a",
                name="Stage A",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
                dependencies=["stage_a"],
            )
        ],
    )
    result = validator.validate(pipeline, raise_on_error=False)
    assert not result["valid"]
    assert any("Cycle detected" in err for err in result["errors"])

    with pytest.raises(PipelineValidationError, match="Cycle detected"):
        validator.validate(pipeline, raise_on_error=True)


def test_audit_dag_cycle_detection_multi_node() -> None:
    """Verify validator detects multi-node circular dependencies (A -> B -> C -> A)."""
    validator = PipelineValidator()
    pipeline = PipelineDefinition(
        pipeline_id="cycle_3_pipeline",
        version="1.0.0",
        name="Three Node Cycle",
        description="Testing A -> B -> C -> A",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_a",
                name="Stage A",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
                dependencies=["stage_c"],
            ),
            PipelineStageDefinition(
                stage_id="stage_b",
                name="Stage B",
                stage_category=StageCategory.IDENTIFICATION,
                tool_id="identify_file_format",
                dependencies=["stage_a"],
            ),
            PipelineStageDefinition(
                stage_id="stage_c",
                name="Stage C",
                stage_category=StageCategory.PARSING,
                tool_id="parse_digital_pdf",
                dependencies=["stage_b"],
            ),
        ],
    )
    result = validator.validate(pipeline, raise_on_error=False)
    assert not result["valid"]
    assert any("Cycle detected" in err for err in result["errors"])


def test_audit_dag_nonexistent_dependency() -> None:
    """Verify validator catches declared dependencies that do not exist in the pipeline."""
    validator = PipelineValidator()
    pipeline = PipelineDefinition(
        pipeline_id="missing_dep_pipeline",
        version="1.0.0",
        name="Missing Dep Pipeline",
        description="Testing non-existent dependency",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_a",
                name="Stage A",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
                dependencies=["ghost_stage"],
            )
        ],
    )
    result = validator.validate(pipeline, raise_on_error=False)
    assert not result["valid"]
    assert any("declares non-existent dependency 'ghost_stage'" in err for err in result["errors"])


def test_audit_dag_duplicate_stage_ids() -> None:
    """Verify validator catches duplicate stage IDs."""
    validator = PipelineValidator()
    pipeline = PipelineDefinition(
        pipeline_id="dup_stage_pipeline",
        version="1.0.0",
        name="Dup Stage Pipeline",
        description="Testing duplicate stage IDs",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_x",
                name="Stage X1",
                stage_category=StageCategory.INGESTION,
                tool_id="ingest_document",
            ),
            PipelineStageDefinition(
                stage_id="stage_x",
                name="Stage X2",
                stage_category=StageCategory.IDENTIFICATION,
                tool_id="identify_file_format",
            ),
        ],
    )
    result = validator.validate(pipeline, raise_on_error=False)
    assert not result["valid"]
    assert any("Duplicate stage_id 'stage_x'" in err for err in result["errors"])


def test_audit_dag_missing_tool_error_enforcement() -> None:
    """Verify PipelineValidator treats missing tools as errors (Remediated Finding 2E-03)."""
    tool_registry = register_all_document_tools()
    validator = PipelineValidator(tool_registry=tool_registry)
    pipeline = PipelineDefinition(
        pipeline_id="unknown_tool_pipeline",
        version="1.0.0",
        name="Unknown Tool Pipeline",
        description="Testing unknown tool error enforcement",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_a",
                name="Stage A",
                stage_category=StageCategory.INGESTION,
                tool_id="non_existent_tool_xyz",
            )
        ],
    )
    result = validator.validate(pipeline, raise_on_error=False)
    # Remediated Finding 2E-03: tool missing in registry is recorded in errors
    assert any("not found in registry" in err for err in result["errors"])
    assert result["valid"] is False


# =============================================================================
# 2. Stage Execution, Retries, and Cancellation (Audit Dimension A)
# =============================================================================


def test_audit_stage_executor_deadline_enforcement() -> None:
    """Verify StageExecutor raises StageTimeoutError when deadline is exceeded."""
    from docagent.document_intelligence.pipeline.exceptions import StageTimeoutError

    tool_registry = register_all_document_tools()
    runner = SubprocessRunner()
    engine = ToolExecutionEngine(registry=tool_registry, subprocess_runner=runner)
    executor = StageExecutor(engine, stage_registry=StageRegistry())

    stage_def = PipelineStageDefinition(
        stage_id="test_timeout_stage",
        name="Timeout Stage",
        stage_category=StageCategory.INGESTION,
        tool_id="ingest_document",
        timeout_seconds=0.001,
        retry_limit=0,
    )
    ctx = PipelineContext(initial_inputs={"source_path": "data/raw/dummy.pdf"})

    with (
        patch("time.monotonic", side_effect=[0.0, 100.0, 200.0]),
        pytest.raises(StageTimeoutError, match="exceeded timeout"),
    ):
        executor.execute_stage(stage_def, ctx)


def test_audit_pipeline_cooperative_cancellation() -> None:
    """Verify Pipeline halts immediately when cooperative cancellation is signaled."""
    factory = PipelineFactory()
    p_def = factory.get_pipeline("standard_document_pipeline")

    mock_engine = MagicMock()
    mock_stage_exec = StageExecutor(mock_engine, stage_registry=StageRegistry())
    pipeline = DocumentIntelligencePipeline(p_def, mock_stage_exec)

    ctx = PipelineContext(initial_inputs={"source_path": "data/raw/dummy.pdf"})
    ctx.request_cancellation()

    execution = pipeline.execute(ctx)
    assert execution.status == PipelineStatus.CANCELLED
    assert execution.stages[0].status == StageStatus.CANCELLED
    assert len(execution.stages) == 1


# =============================================================================
# 3. Persistence, State Checkpointing & Crash Recovery (Audit Dimension B)
# =============================================================================


def test_audit_persistence_checkpoint_empty_result_limitation(tmp_path: Path) -> None:
    """Verify _checkpoint_stage writes DocumentJobRecord with empty result_json (Finding 2E-04)."""
    from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus

    db_file = tmp_path / "audit_docagent.db"
    repo = SQLiteTaskRepository(str(db_file))

    # Pre-register document and task so foreign key constraints pass
    with repo.transaction() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                task_id, status, priority, objective_json, context_json,
                progress_percent, created_at, updated_at
            ) VALUES (
                'task_audit_100', 'RUNNING', 'MEDIUM', '{}', '{}',
                0.0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
            );
            """
        )
    doc_rec = DocumentRecord(
        document_id="doc_audit_100",
        file_hash="hash123",
        original_filename="sample.pdf",
        file_size_bytes=100,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/sample.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc_rec)

    factory = PipelineFactory()
    p_def = factory.get_pipeline("pdf_extraction_pipeline")
    # Provide a minimal mock executor that completes stage 1
    mock_engine = MagicMock()
    mock_stage_exec = StageExecutor(mock_engine, stage_registry=StageRegistry())

    # Create dummy completed stage execution
    stage_exec = StageExecution(
        stage_id="ingest",
        stage_name="Document Ingestion",
        status=StageStatus.COMPLETED,
        tool_id="ingest_document",
        duration_seconds=0.1,
        output_keys=["document_id", "file_hash"],
    )
    mock_stage_exec.execute_stage = MagicMock(return_value=stage_exec)

    ctx = PipelineContext(
        execution_id="exec_test_audit_persist",
        task_id="task_audit_100",
        initial_inputs={"source_path": "data/raw/sample.pdf", "document_id": "doc_audit_100"},
    )
    # Force single stage execution
    single_stage_pipeline_def = p_def.model_copy(update={"stages": [p_def.stages[0]]})
    pipeline = DocumentIntelligencePipeline(
        single_stage_pipeline_def, mock_stage_exec, repository=repo
    )
    pipeline.execute(ctx)

    # Inspect job record in SQLite
    job = repo.get_document_job("job_exec_test_audit_persist_ingest")
    assert job is not None
    assert job.stage == "ingest"
    assert job.status == "COMPLETED"
    # Remediated Finding 2E-04: result_json serializes stage outputs into repository
    assert job.result_json is not None
    assert "doc_audit_100" in job.result_json


def test_audit_service_restart_reloads_persisted_execution_status(tmp_path: Path) -> None:
    """Verify restarting PipelineAPIService reloads persisted history (Finding 2E-04)."""
    db_file = tmp_path / "audit_restart.db"
    repo = SQLiteTaskRepository(str(db_file))
    exec_dir = tmp_path / "executions"

    service_instance_1 = PipelineAPIService(repository=repo, executions_dir=exec_dir)
    exec_id = "exec_audit_restart_test"
    execution_record = PipelineExecution(
        execution_id=exec_id,
        pipeline_id="standard_document_pipeline",
        pipeline_version="1.0.0",
        status=PipelineStatus.COMPLETED,
        document_id="doc_restart_1",
        duration_seconds=1.0,
        stages=[],
        artifacts={},
        errors=[],
        warnings=[],
    )
    service_instance_1._persist_execution(execution_record)
    service_instance_1._execution_history[exec_id] = execution_record

    # First instance finds it
    assert service_instance_1.get_execution_status(exec_id).execution_id == exec_id

    # Simulated server restart creates fresh service with the same executions directory
    service_instance_2 = PipelineAPIService(repository=repo, executions_dir=exec_dir)
    status_resp = service_instance_2.get_execution_status(exec_id)
    assert status_resp.execution_id == exec_id
    assert status_resp.status == "COMPLETED"

    # Missing ID raises KeyError
    with pytest.raises(KeyError, match="Execution ID 'non_existent' not found"):
        service_instance_2.get_execution_status("non_existent")


# =============================================================================
# 4. Task Recipes & Intent Routing (Audit Dimension C)
# =============================================================================


def test_audit_recipe_registry_all_recipes_valid() -> None:
    """Verify all 8 standard task recipe YAML files load and validate properly."""
    registry = RecipeRegistry()
    recipes = registry.list_recipes()
    assert len(recipes) == 8

    expected_ids = {
        "extract_document_text",
        "extract_tables_and_values",
        "identify_type_and_sections",
        "summarise_document",
        "generate_analytical_report",
        "generate_extraction_report",
        "compare_documents_structurally",
        "export_structured_findings",
    }
    loaded_ids = {r.recipe_id for r in recipes}
    assert expected_ids == loaded_ids


def test_audit_recipe_intent_matching_exact_vs_nl() -> None:
    """Verify intent lookup performs exact lowercase matching and lacks fuzzy/NL capabilities."""
    registry = RecipeRegistry()

    # Exact match works
    matches = registry.find_by_intent("extract_text")
    assert len(matches) == 1
    assert matches[0].recipe_id == "extract_document_text"

    # Natural language phrasing returns empty list
    assert len(registry.find_by_intent("please extract document text")) == 0
    assert len(registry.find_by_intent("summarize this filing")) == 0


# =============================================================================
# 5. Evaluation Harness & Metric Vulnerabilities (Audit Dimension D)
# =============================================================================


def test_audit_metric_levenshtein_distance_edge_cases() -> None:
    """Verify Levenshtein distance handles substitutions, deletions, and empty sequences."""
    assert levenshtein_distance("", "") == 0
    assert levenshtein_distance("kitten", "sitting") == 3
    assert levenshtein_distance(["a", "b", "c"], ["a", "d", "c"]) == 1
    assert levenshtein_distance(["a", "b"], []) == 2


def test_audit_metric_cer_wer_edge_cases() -> None:
    """Verify CER and WER normalize scores correctly."""
    cer_rate, cer_score = calculate_cer("Gross Revenue ₹1,00,000", "Gross Revenue ₹1,00,000")
    assert cer_rate == 0.0
    assert cer_score == 1.0

    wer_rate, wer_score = calculate_wer("Gross Revenue ₹1,00,000", "Gross Revenue ₹2,00,000")
    assert wer_rate == pytest.approx(1 / 3)
    assert wer_score == pytest.approx(2 / 3)


def test_audit_metric_table_cell_accuracy_penalizes_hallucinated_rows() -> None:
    """Verify table cell accuracy penalizes extra hallucinated rows (Remediated Finding 2E-07)."""
    ref_rows = [["Revenue", "1000"], ["Profit", "200"]]
    # Hypothesis contains correct rows PLUS 10 hallucinated rows (24 vs 4 ref cells)
    hyp_rows = [["Revenue", "1000"], ["Profit", "200"]] + [
        ["SPURIOUS_ROW", "SPURIOUS_VAL"] for _ in range(10)
    ]

    # Remediated Finding 2E-07: The metric strongly penalizes spurious hallucinated rows
    acc = calculate_table_cell_accuracy(ref_rows, hyp_rows)
    assert acc == pytest.approx(4 / 24)
    assert acc < 0.20


def test_audit_metric_structured_value_substring_prevention() -> None:
    """Verify substring matching false positives are prevented (Remediated Finding 2E-07)."""
    # A short token like 'in' should NOT match 'Audit Horizons Limited Financial Statement'
    ref_values = [{"raw_text": "in", "normalized_value": None}]
    hyp_values = [
        {"raw_text": "Audit Horizons Limited Financial Statement", "normalized_value": None}
    ]

    prec, rec, f1 = calculate_structured_value_accuracy(ref_values, hyp_values)
    # Remediated Finding 2E-07: False positive match is prevented
    assert prec == 0.0
    assert rec == 0.0
    assert f1 == 0.0


def test_audit_table_extraction_scorer_cdo_cells_reconstruction_bug() -> None:
    """Verify TableExtractionScorer produces 0% cell accuracy for valid CDOs (Finding 2E-05)."""
    entry = DatasetEntry(
        entry_id="test_cdo_table_entry",
        filename="test.pdf",
        category="financial",
        modality="digital",
        file_path="test.pdf",
        file_hash="",
        ground_truth=GroundTruth(
            document_id="doc_cdo_eval",
            primary_classification="financial.annual_report",
            full_text="Annual report text",
            tables=[
                GroundTruthTable(
                    table_id="tbl_1", headers=["H1", "H2"], rows=[["A", "1"], ["B", "2"]]
                )
            ],
        ),
    )

    cdo_table = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=BoundingBox(l=0, b=0, r=100, t=100),
        row_count=2,
        col_count=2,
        headers=["H1", "H2"],
        cells=[
            TableCell(
                cell_id="c00",
                row_index=0,
                col_index=0,
                text="A",
                bbox=BoundingBox(l=0, b=0, r=50, t=50),
            ),
            TableCell(
                cell_id="c01",
                row_index=0,
                col_index=1,
                text="1",
                bbox=BoundingBox(l=50, b=0, r=100, t=50),
            ),
            TableCell(
                cell_id="c10",
                row_index=1,
                col_index=0,
                text="B",
                bbox=BoundingBox(l=0, b=50, r=50, t=100),
            ),
            TableCell(
                cell_id="c11",
                row_index=1,
                col_index=1,
                text="2",
                bbox=BoundingBox(l=50, b=50, r=100, t=100),
            ),
        ],
        evidence_ref="page:1#tbl_1",
        validation_status=ValidationStatus.VALID,
    )

    cdo = CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id="doc_cdo_eval",
            source_path="test.pdf",
            original_filename="test.pdf",
            content_hash="dummy_hash",
            file_size_bytes=100,
            created_at="2026-01-01T00:00:00Z",
        ),
        metadata=DocumentMetadata(
            filename="test.pdf", page_count=1, modality="digital", mime_type="application/pdf"
        ),
        classification=DocumentClassification(
            primary_label={
                "taxonomy_id": "financial.annual_report",
                "domain": "financial",
                "document_type": "annual_report",
                "confidence": 0.99,
                "evidence": [],
            }
        ),
        tables=[cdo_table],
    )

    scorer = TableExtractionScorer()
    results = scorer.score(entry, cdo)

    det_result = next(r for r in results if r.metric_name == "table_detection_score")
    cell_result = next(r for r in results if r.metric_name == "table_cell_accuracy")

    assert det_result.score == 1.0  # Detected 1/1 table
    # Remediated Finding 2E-05: Cell accuracy is 1.0 because scorer reconstructs rows from cells
    assert cell_result.score == 1.0


def test_audit_evidence_integrity_scorer_cdo_support() -> None:
    """Verify EvidenceIntegrityScorer extracts citations from CDO tables (Finding 2E-06)."""
    entry = DatasetEntry(
        entry_id="test_ev_entry",
        filename="test.pdf",
        category="financial",
        modality="digital",
        file_path="test.pdf",
        file_hash="",
        ground_truth=GroundTruth(
            document_id="doc_ev_cdo",
            primary_classification="financial.annual_report",
            full_text="text",
            evidence_refs=["page:1#tbl_1"],
        ),
    )

    cdo_table = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=BoundingBox(l=0, b=0, r=100, t=100),
        row_count=1,
        col_count=1,
        headers=["Col1"],
        cells=[TableCell(cell_id="c0", row_index=0, col_index=0, text="Val")],
        evidence_ref="page:1#tbl_1",
        validation_status=ValidationStatus.VALID,
    )

    cdo = CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id="doc_ev_cdo",
            source_path="test.pdf",
            original_filename="test.pdf",
            content_hash="dummy_hash",
            file_size_bytes=100,
            created_at="2026-01-01T00:00:00Z",
        ),
        metadata=DocumentMetadata(
            filename="test.pdf", page_count=1, modality="digital", mime_type="application/pdf"
        ),
        classification=DocumentClassification(
            primary_label={
                "taxonomy_id": "financial.annual_report",
                "domain": "financial",
                "document_type": "annual_report",
                "confidence": 0.99,
                "evidence": [],
            }
        ),
        tables=[cdo_table],
    )

    scorer = EvidenceIntegrityScorer()
    results = scorer.score(entry, cdo)
    assert len(results) == 1
    # Remediated Finding 2E-06: Scorer correctly extracts nested citations from CDO tables
    assert results[0].score == 1.0


# =============================================================================
# 6. Benchmark Suite & macOS Memory RSS (Audit Dimension E)
# =============================================================================


def test_audit_benchmark_latency_distribution_percentiles() -> None:
    """Verify statistical correctness of compute_latency_distribution."""
    # Empty list
    empty_dist = compute_latency_distribution([])
    assert empty_dist.sample_count == 0
    assert empty_dist.mean_ms == 0.0

    # Single value
    single_dist = compute_latency_distribution([100.0])
    assert single_dist.sample_count == 1
    assert single_dist.median_ms == 100.0
    assert single_dist.p99_ms == 100.0

    # Multi-value distribution
    latencies = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    dist = compute_latency_distribution(latencies)
    assert dist.sample_count == 10
    assert dist.mean_ms == pytest.approx(55.0)
    assert dist.min_ms == 10.0
    assert dist.max_ms == 100.0


def test_audit_macos_ru_maxrss_accuracy() -> None:
    """Verify get_current_rss_mb converts bytes to MB on Darwin."""
    rss_mb = get_current_rss_mb()
    assert rss_mb > 0.0
    # Sanity check: RSS on modern macOS process is typically between 20MB and 2000MB
    assert 10.0 < rss_mb < 4000.0


# =============================================================================
# 7. REST API Operability & Route Handlers (Audit Dimension F)
# =============================================================================


def test_audit_pipeline_api_service_default_runner_subprocess_support() -> None:
    """Verify PipelineAPIService runs isolated tools via SubprocessRunner (Finding 2E-01)."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_api_default_test.pdf"
    create_minimal_digital_pdf(pdf_path, text="Testing default runner with subprocess isolation")

    try:
        # Default service now automatically configures SubprocessRunner
        service = PipelineAPIService()
        req = SubmitPipelineRequest(
            source_path=str(pdf_path),
            pipeline_id="standard_document_pipeline",
        )
        # Remediated Finding 2E-01: Execution succeeds with COMPLETED status
        resp = service.submit_pipeline_execution(req)
        assert resp.status == "COMPLETED"
        assert len(resp.errors) == 0
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_audit_fastapi_route_handlers_direct_invocation() -> None:
    """Directly test all 7 FastAPI route handlers to verify behavior (Finding 2E-08)."""
    mock_fastapi = MagicMock()
    mock_router = MagicMock()
    mock_fastapi.APIRouter.return_value = mock_router
    mock_fastapi.status.HTTP_200_OK = 200
    mock_fastapi.status.HTTP_403_FORBIDDEN = 403
    mock_fastapi.status.HTTP_400_BAD_REQUEST = 400
    mock_fastapi.status.HTTP_404_NOT_FOUND = 404

    # Capture decorated handler functions
    registered_handlers: dict[str, Any] = {}

    def mock_decorator(path: str, **kwargs: Any) -> Any:
        def inner(func: Any) -> Any:
            registered_handlers[path] = func
            return func

        return inner

    mock_router.post.side_effect = mock_decorator
    mock_router.get.side_effect = mock_decorator

    with patch.dict("sys.modules", {"fastapi": mock_fastapi}):
        mock_svc = MagicMock()
        create_api_router(mock_svc)

        # 1. /pipelines/execute
        handler_exec = registered_handlers["/pipelines/execute"]
        req = SubmitPipelineRequest(pipeline_id="standard_document_pipeline", source_path="doc.pdf")
        handler_exec(req)
        mock_svc.submit_pipeline_execution.assert_called_once_with(req)

        # 2. /pipelines/executions/{execution_id}
        handler_status = registered_handlers["/pipelines/executions/{execution_id}"]
        handler_status("exec_123")
        mock_svc.get_execution_status.assert_called_once_with("exec_123")

        # 3. /pipelines/executions/{execution_id}/cancel
        handler_cancel = registered_handlers["/pipelines/executions/{execution_id}/cancel"]
        handler_cancel("exec_123")
        mock_svc.cancel_execution.assert_called_once()

        # 4. /pipelines
        handler_list = registered_handlers["/pipelines"]
        handler_list()
        mock_svc.list_pipelines.assert_called_once()

        # 5. /evaluations/run
        handler_eval = registered_handlers["/evaluations/run"]
        req_eval = SubmitEvaluationRequest(dataset_id="ds_1")
        handler_eval(req_eval)
        mock_svc.submit_evaluation.assert_called_once_with(req_eval)

        # 6. /benchmarks/run
        handler_bm = registered_handlers["/benchmarks/run"]
        req_bm = SubmitBenchmarkRequest(pipeline_id="p_1")
        handler_bm(req_bm)
        mock_svc.submit_benchmark.assert_called_once_with(req_bm)

        # 7. /workspace/{execution_id}/view
        handler_ws = registered_handlers["/workspace/{execution_id}/view"]
        handler_ws("exec_123")
        mock_svc.get_workspace_view.assert_called_once_with("exec_123")


# =============================================================================
# 8. Real Local End-to-End Scenarios (Audit Dimension J)
# =============================================================================


def test_audit_scenario_1_digital_pdf_end_to_end() -> None:
    """Scenario 1: Digital PDF execution with report generation and export deliverable."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_scenario_1_digital.pdf"
    create_minimal_digital_pdf(
        pdf_path, text="Audit Horizons Ltd. FY25 Revenue INR 12,34,567.89 Net Profit (1,23,456.00)"
    )

    try:
        registry = register_all_document_tools()
        runner = SubprocessRunner()
        engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)
        factory = PipelineFactory(tool_registry=registry)
        pipeline_def = factory.get_pipeline("document_analysis_pipeline")

        stage_executor = StageExecutor(engine, stage_registry=StageRegistry())
        pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)

        ctx = PipelineContext(
            initial_inputs={
                "source_path": str(pdf_path),
                "original_filename": pdf_path.name,
                "report_type": "general_summary",
                "export_format": "markdown",
            }
        )

        exec_res = pipeline.execute(ctx)
        assert exec_res.status == PipelineStatus.COMPLETED
        assert "primary_export" in ctx.get_artifacts()
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_audit_scenario_2_scanned_pdf_success() -> None:
    """Scenario 2: Scanned PDF pipeline completes successfully (Remediated Finding 2E-02)."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_scenario_2_scanned.pdf"
    create_minimal_scanned_pdf(pdf_path)

    try:
        registry = register_all_document_tools()
        runner = SubprocessRunner()
        engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)
        factory = PipelineFactory(tool_registry=registry)
        pipeline_def = factory.get_pipeline("scanned_document_pipeline")

        stage_executor = StageExecutor(engine, stage_registry=StageRegistry())
        pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)

        ctx = PipelineContext(
            initial_inputs={
                "source_path": str(pdf_path),
                "original_filename": pdf_path.name,
            }
        )

        exec_res = pipeline.execute(ctx)
        # Remediated Finding 2E-02: Scanned document pipeline succeeds with COMPLETED status
        assert exec_res.status == PipelineStatus.COMPLETED
        cdo_stage = next((s for s in exec_res.stages if s.stage_id == "cdo"), None)
        assert cdo_stage is not None
        assert cdo_stage.status == StageStatus.COMPLETED
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_audit_scenario_3_mixed_pdf_routing() -> None:
    """Scenario 3: Mixed PDF execution with page-level modality inspection."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_scenario_3_mixed.pdf"
    create_minimal_mixed_pdf(pdf_path)

    try:
        registry = register_all_document_tools()
        runner = SubprocessRunner()
        engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)
        factory = PipelineFactory(tool_registry=registry)
        pipeline_def = factory.get_pipeline("standard_document_pipeline")

        stage_executor = StageExecutor(engine, stage_registry=StageRegistry())
        pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)

        ctx = PipelineContext(
            initial_inputs={
                "source_path": str(pdf_path),
                "original_filename": pdf_path.name,
            }
        )

        exec_res = pipeline.execute(ctx)
        assert exec_res.status == PipelineStatus.COMPLETED
        assert str(ctx.get("modality")).lower() == "mixed"
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_audit_scenario_4_analytical_recipe_with_runner() -> None:
    """Scenario 4: Analytical document task exercising recipe binding with SubprocessRunner."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_scenario_4_analytical.pdf"
    create_minimal_digital_pdf(pdf_path, text="Analytical Report Document")

    try:
        registry = register_all_document_tools()
        runner = SubprocessRunner()
        engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

        # Service configured with active subprocess runner
        service = PipelineAPIService(tool_registry=registry, tool_engine=engine)
        req = SubmitPipelineRequest(
            source_path=str(pdf_path),
            recipe_id="generate_analytical_report",
            parameters={"report_type": "analytical_report", "export_format": "json"},
        )
        resp = service.submit_pipeline_execution(req)
        assert resp.status == "COMPLETED"
        assert len(resp.stages) >= 8
    finally:
        if pdf_path.exists():
            pdf_path.unlink()


def test_audit_scenario_5_fault_injection_and_failure_reporting() -> None:
    """Scenario 5: Fault injection in middle stage verifying clean failure reporting."""
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = raw_dir / "audit_scenario_5_fault.pdf"
    create_minimal_digital_pdf(pdf_path, text="Fault Injection PDF")

    try:
        registry = register_all_document_tools()
        runner = SubprocessRunner()
        engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)
        factory = PipelineFactory(tool_registry=registry)
        pipeline_def = factory.get_pipeline("standard_document_pipeline")

        # Mock parse stage failure
        stage_executor = StageExecutor(engine, stage_registry=StageRegistry())
        orig_execute = stage_executor.execute_stage

        def faulty_execute(
            stage_def: PipelineStageDefinition, context: PipelineContext
        ) -> StageExecution:
            if stage_def.stage_id == "parse":
                return StageExecution(
                    stage_id="parse",
                    stage_name=stage_def.name,
                    status=StageStatus.FAILED,
                    tool_id=stage_def.tool_id,
                    error_message="Simulated parsing corruption fault",
                )
            return orig_execute(stage_def, context)

        stage_executor.execute_stage = faulty_execute

        pipeline = DocumentIntelligencePipeline(pipeline_def, stage_executor)
        ctx = PipelineContext(
            initial_inputs={
                "source_path": str(pdf_path),
                "original_filename": pdf_path.name,
            }
        )

        # 1. Test optional stage failure degrades gracefully to PARTIALLY_COMPLETED
        exec_res_partial = pipeline.execute(ctx)
        assert exec_res_partial.status == PipelineStatus.PARTIALLY_COMPLETED
        assert any("Simulated parsing corruption fault" in err for err in exec_res_partial.errors)

        # 2. Test non-optional stage failure triggers hard FAILED terminal state
        def hard_fault_execute(
            stage_def: PipelineStageDefinition, context: PipelineContext
        ) -> StageExecution:
            if stage_def.stage_id == "extract":
                return StageExecution(
                    stage_id="extract",
                    stage_name=stage_def.name,
                    status=StageStatus.FAILED,
                    tool_id=stage_def.tool_id,
                    error_message="Hard failure in non-optional extraction stage",
                )
            return orig_execute(stage_def, context)

        stage_executor.execute_stage = hard_fault_execute
        ctx_hard = PipelineContext(
            initial_inputs={
                "source_path": str(pdf_path),
                "original_filename": pdf_path.name,
            }
        )
        exec_res_hard = pipeline.execute(ctx_hard)
        assert exec_res_hard.status == PipelineStatus.FAILED
        assert any("Hard failure in non-optional" in err for err in exec_res_hard.errors)

        # Verify downstream stages were skipped or not executed
        executed_stage_ids = [s.stage_id for s in exec_res_hard.stages]
        assert "extract" in executed_stage_ids
        assert "cdo" not in executed_stage_ids
    finally:
        if pdf_path.exists():
            pdf_path.unlink()
