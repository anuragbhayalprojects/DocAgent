"""Unit tests for Phase 2E REST API Models, Service Layer, and Routing."""

from pathlib import Path
from typing import Any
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


def test_pipeline_api_service_model_gateway_integration() -> None:
    """Verify PipelineAPIService wires ModelGateway with Ollama models and mock fallback."""
    service = PipelineAPIService()
    assert service.model_gateway is not None

    models_resp = service.list_models()
    assert models_resp.count >= 8
    model_ids = [m.model_id for m in models_resp.models]
    assert "qwen2.5:7b-instruct" in model_ids
    assert "qwen2.5:3b-instruct" in model_ids
    assert "gemma3:4b" in model_ids

    health_resp = service.check_model_health()
    assert "mock" in health_resp.providers
    assert health_resp.providers["mock"].is_healthy is True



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


def test_fastapi_route_handlers_execution_and_sanitization() -> None:
    """Directly execute all 7 route handlers and assert sanitized HTTPException error messages."""
    registered_handlers = {}

    def mock_post(path: str, **kwargs: Any) -> Any:
        def decorator(fn: Any) -> Any:
            registered_handlers[path] = fn
            return fn

        return decorator

    def mock_get(path: str, **kwargs: Any) -> Any:
        def decorator(fn: Any) -> Any:
            registered_handlers[path] = fn
            return fn

        return decorator

    class FakeHTTPException(Exception):
        def __init__(self, status_code: int, detail: str) -> None:
            self.status_code = status_code
            self.detail = detail

    mock_fastapi = MagicMock()
    mock_router = MagicMock()
    mock_router.post.side_effect = mock_post
    mock_router.get.side_effect = mock_get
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

        # 1. execute_pipeline happy path
        handler_exec = registered_handlers["/pipelines/execute"]
        req = SubmitPipelineRequest(pipeline_id="p1", source_path="data/raw/doc.pdf")
        handler_exec(req)
        mock_svc.submit_pipeline_execution.assert_called_with(req)

        # 1b. execute_pipeline PermissionError sanitization
        mock_svc.submit_pipeline_execution.side_effect = PermissionError("sensitive internal path")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_exec(req)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Access denied: Workspace boundary violation"
        assert "sensitive internal path" not in exc_info.value.detail

        # 1c. execute_pipeline generic Exception sanitization
        mock_svc.submit_pipeline_execution.side_effect = RuntimeError("database secret error")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_exec(req)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Pipeline execution failed"

        # 2. get_execution happy path
        mock_svc.submit_pipeline_execution.side_effect = None
        handler_get_exec = registered_handlers["/pipelines/executions/{execution_id}"]
        handler_get_exec("exec_123")
        mock_svc.get_execution_status.assert_called_with("exec_123")

        # 2b. get_execution KeyError
        mock_svc.get_execution_status.side_effect = KeyError("missing")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_get_exec("exec_missing")
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Execution ID 'exec_missing' not found"

        # 3. cancel_execution
        handler_cancel = registered_handlers["/pipelines/executions/{execution_id}/cancel"]
        handler_cancel("exec_456")
        assert mock_svc.cancel_execution.called

        # 4. list_pipelines
        handler_list = registered_handlers["/pipelines"]
        handler_list()
        mock_svc.list_pipelines.assert_called()

        # 5. run_evaluation happy path
        handler_eval = registered_handlers["/evaluations/run"]
        req_eval = SubmitEvaluationRequest(dataset_id="ds_1")
        handler_eval(req_eval)
        mock_svc.submit_evaluation.assert_called_with(req_eval)

        # 5b. run_evaluation error sanitization
        mock_svc.submit_evaluation.side_effect = ValueError("corrupted weights")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_eval(req_eval)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Evaluation submission failed"

        # 6. run_benchmark happy path
        handler_bench = registered_handlers["/benchmarks/run"]
        req_bench = SubmitBenchmarkRequest(pipeline_id="p1")
        handler_bench(req_bench)
        mock_svc.submit_benchmark.assert_called_with(req_bench)

        # 6b. run_benchmark error sanitization
        mock_svc.submit_benchmark.side_effect = RuntimeError("memory overflow")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_bench(req_bench)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == "Benchmark submission failed"

        # 7. get_workspace_view happy path
        mock_svc.get_workspace_view.side_effect = None
        handler_ws = registered_handlers["/workspace/{execution_id}/view"]
        handler_ws("exec_789")
        mock_svc.get_workspace_view.assert_called_with("exec_789")

        # 7b. get_workspace_view KeyError
        mock_svc.get_workspace_view.side_effect = KeyError("missing")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_ws("exec_missing_ws")
        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Execution ID 'exec_missing_ws' not found"

        # 7c. get_workspace_view generic Exception
        mock_svc.get_workspace_view.side_effect = RuntimeError("rendering crashed")
        with pytest.raises(FakeHTTPException) as exc_info:
            handler_ws("exec_err_ws")
        assert exc_info.value.status_code == 500
        assert exc_info.value.detail == "Workspace view retrieval failed"
