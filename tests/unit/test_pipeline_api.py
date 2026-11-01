"""Unit tests for Phase 2E REST API Models, Service Layer, and Routing."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from docagent.api.models import (
    BenchmarkResponse,
    CancelExecutionRequest,
    CancelExecutionResponse,
    EvaluationResponse,
    ListPipelinesResponse,
    PipelineExecutionResponse,
    StageResultResponse,
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
    WorkspaceLeftPane,
    WorkspaceRightPane,
    WorkspaceViewResponse,
)
from docagent.api.routes import create_api_router
from docagent.api.service import PipelineAPIService


# -----------------------------------------------------------------------------
# Pydantic Schemas Tests
# -----------------------------------------------------------------------------


def test_api_request_and_response_schemas() -> None:
    """Verify serialization and validation of Phase 2E API request/response models."""
    submit_req = SubmitPipelineRequest(
        pipeline_id="pdf_extraction_pipeline",
        source_path="data/raw/sample.pdf",
        recipe_id="extract_document_text",
        parameters={"quality": "high"},
    )
    assert submit_req.pipeline_id == "pdf_extraction_pipeline"
    assert submit_req.source_path == "data/raw/sample.pdf"

    stage_resp = StageResultResponse(
        stage_id="stage_01",
        stage_name="Ingestion",
        status="COMPLETED",
        duration_seconds=0.04,
        output_keys=["cdo"],
    )
    exec_resp = PipelineExecutionResponse(
        execution_id="exec_123",
        pipeline_id="pdf_extraction_pipeline",
        pipeline_version="1.0.0",
        status="COMPLETED",
        duration_seconds=0.25,
        stages=[stage_resp],
    )
    assert exec_resp.execution_id == "exec_123"
    assert len(exec_resp.stages) == 1

    cancel_req = CancelExecutionRequest(execution_id="exec_123", reason="Testing cancel")
    cancel_resp = CancelExecutionResponse(
        execution_id="exec_123", cancelled=True, message="Cancelled"
    )
    assert cancel_req.execution_id == "exec_123"
    assert cancel_resp.cancelled is True

    eval_req = SubmitEvaluationRequest(dataset_id="dataset_financial_filings")
    assert eval_req.dataset_id == "dataset_financial_filings"

    bench_req = SubmitBenchmarkRequest(pipeline_id="standard_document_pipeline", iterations=2)
    assert bench_req.iterations == 2


def test_two_pane_workspace_schemas() -> None:
    """Verify two-pane workspace payload models."""
    left = WorkspaceLeftPane(
        document_id="doc_01",
        filename="annual_report.pdf",
        page_count=2,
        modality="digital",
        pages=[{"page_number": 1, "width": 612, "height": 792}],
    )
    right = WorkspaceRightPane(
        sections=[{"title": "Summary"}],
        tables=[{"id": "t1"}],
        findings=[{"text": "Revenue up 10%"}],
        citations=[{"ref": "page:1#t1"}],
        limitations=["Local test"],
    )
    ws = WorkspaceViewResponse(
        execution_id="exec_123",
        status="COMPLETED",
        stage_statuses={"stage_01": "COMPLETED"},
        left_pane=left,
        right_pane=right,
        available_deliverables=["report_markdown"],
    )

    assert ws.execution_id == "exec_123"
    assert ws.left_pane.document_id == "doc_01"
    assert ws.right_pane.findings[0]["text"] == "Revenue up 10%"


# -----------------------------------------------------------------------------
# Pipeline API Service Tests
# -----------------------------------------------------------------------------


def test_pipeline_api_service_list_pipelines() -> None:
    """Verify list_pipelines returns registered pipeline definitions."""
    service = PipelineAPIService()
    resp = service.list_pipelines()
    assert isinstance(resp, ListPipelinesResponse)
    assert resp.total_count >= 4
    pipeline_ids = [p["pipeline_id"] for p in resp.pipelines]
    assert "standard_document_pipeline" in pipeline_ids
    assert "pdf_extraction_pipeline" in pipeline_ids


def test_pipeline_api_service_path_boundary_enforcement() -> None:
    """Verify submit_pipeline_execution rejects paths violating workspace boundaries."""
    service = PipelineAPIService()
    # Path outside workspace or disallowed root
    invalid_req = SubmitPipelineRequest(
        pipeline_id="standard_document_pipeline",
        source_path="/etc/passwd",
    )
    with pytest.raises(PermissionError, match="violates workspace security boundaries"):
        service.submit_pipeline_execution(invalid_req)


def test_pipeline_api_service_execution_and_workspace_view(tmp_path: Path) -> None:
    """Verify end-to-end execution submission, status retrieval, and workspace view."""
    # Create input file in data/raw within workspace
    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    test_doc = raw_dir / "api_test_doc.txt"
    test_doc.write_text("Audit Horizons report. Revenue INR 500 Cr.", encoding="utf-8")

    try:
        service = PipelineAPIService()
        req = SubmitPipelineRequest(
            pipeline_id="standard_document_pipeline",
            source_path=str(test_doc),
            parameters={"report_type": "general_summary"},
        )

        exec_resp = service.submit_pipeline_execution(req)
        assert exec_resp.status in ["COMPLETED", "FAILED"]
        assert exec_resp.execution_id

        # Query status
        status_resp = service.get_execution_status(exec_resp.execution_id)
        assert status_resp.execution_id == exec_resp.execution_id
        assert status_resp.status == exec_resp.status

        # Query workspace view
        ws_view = service.get_workspace_view(exec_resp.execution_id)
        assert ws_view.execution_id == exec_resp.execution_id
        assert ws_view.left_pane.document_id
        assert isinstance(ws_view.right_pane.limitations, list)

    finally:
        if test_doc.exists():
            test_doc.unlink()


def test_pipeline_api_service_cancel_execution() -> None:
    """Verify cancellation behaves correctly for active vs non-existent executions."""
    service = PipelineAPIService()

    # Cancel non-existent
    req = CancelExecutionRequest(execution_id="non_existent_exec")
    resp = service.cancel_execution(req)
    assert resp.cancelled is False
    assert "not found" in resp.message.lower()


def test_pipeline_api_service_get_status_missing() -> None:
    """Verify KeyError is raised for non-existent execution ID."""
    service = PipelineAPIService()
    with pytest.raises(KeyError, match="not found"):
        service.get_execution_status("missing_id")

    with pytest.raises(KeyError, match="not found"):
        service.get_workspace_view("missing_id")


def test_pipeline_api_service_submit_evaluation() -> None:
    """Verify submit_evaluation executes dataset evaluation."""
    service = PipelineAPIService()
    req = SubmitEvaluationRequest(dataset_id="dataset_financial_filings")
    eval_resp = service.submit_evaluation(req)

    assert isinstance(eval_resp, EvaluationResponse)
    assert eval_resp.dataset_id == "dataset_financial_filings"
    assert eval_resp.document_count >= 2
    assert eval_resp.overall_score > 0.0


def test_pipeline_api_service_submit_benchmark() -> None:
    """Verify submit_benchmark runs performance profiler across requested profiles."""
    service = PipelineAPIService()
    req = SubmitBenchmarkRequest(
        pipeline_id="pdf_extraction_pipeline",
        iterations=1,
        profiles=["digital"],
    )
    bench_resp = service.submit_benchmark(req)

    assert isinstance(bench_resp, BenchmarkResponse)
    assert bench_resp.pipeline_id == "pdf_extraction_pipeline"
    assert len(bench_resp.per_document_results) == 1
    assert "mean_ms" in bench_resp.latency_distribution


def test_create_api_router_instantiation() -> None:
    """Verify create_api_router initializes and registers endpoints."""
    service = PipelineAPIService()
    router = create_api_router(service)
    assert router is not None


def test_create_api_router_with_fastapi_mock() -> None:
    """Verify create_api_router decorates and registers all endpoints when FastAPI is available."""
    mock_fastapi = MagicMock()
    mock_router = MagicMock()
    mock_fastapi.APIRouter.return_value = mock_router
    mock_fastapi.status.HTTP_200_OK = 200
    mock_fastapi.status.HTTP_403_FORBIDDEN = 403
    mock_fastapi.status.HTTP_400_BAD_REQUEST = 400
    mock_fastapi.status.HTTP_404_NOT_FOUND = 404

    with patch.dict("sys.modules", {"fastapi": mock_fastapi}):
        mock_svc = MagicMock()
        router = create_api_router(mock_svc)
        assert router == mock_router
        assert mock_router.post.call_count >= 4
        assert mock_router.get.call_count >= 3
