"""FastAPI HTTP Integration Test Suite (Phase 2E Final Closure - Condition D).

Tests all 7 endpoints using FastAPI TestClient with:
- Strict request validation (Pydantic schema compliance & HTTP 422 on invalid payload)
- Expected response models and HTTP 200 OK
- Security boundary checks (HTTP 403 Forbidden on workspace violation)
- Sanitized error messages on 400, 404, and 500 without leaking stack traces or internal paths
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docagent.api.models import (
    BenchmarkResponse,
    CancelExecutionResponse,
    EvaluationResponse,
    ListPipelinesResponse,
    PipelineExecutionResponse,
    StageResultResponse,
    WorkspaceLeftPane,
    WorkspaceRightPane,
    WorkspaceViewResponse,
)
from docagent.api.routes import create_api_router
from docagent.api.service import PipelineAPIService


@pytest.fixture
def mock_service(tmp_path: Path) -> PipelineAPIService:
    """Fixture providing a mock service or partially mocked PipelineAPIService."""
    svc = MagicMock(spec=PipelineAPIService)
    return svc


@pytest.fixture
def client(mock_service: PipelineAPIService) -> TestClient:
    """Instantiate a real FastAPI app, mount the router, and return a TestClient."""
    app = FastAPI(title="DocAgent API Test")
    router = create_api_router(mock_service)
    app.include_router(router)
    return TestClient(app)


# =============================================================================
# 1. POST /api/v1/pipelines/execute
# =============================================================================


def test_http_execute_pipeline_happy_path(client: TestClient, mock_service: MagicMock) -> None:
    """POST /api/v1/pipelines/execute returns 200 OK with valid PipelineExecutionResponse."""
    mock_service.submit_pipeline_execution.return_value = PipelineExecutionResponse(
        execution_id="exec_http_001",
        pipeline_id="document_analysis_pipeline",
        pipeline_version="1.0.0",
        status="COMPLETED",
        document_id="doc_http_1",
        duration_seconds=1.23,
        stages=[
            StageResultResponse(
                stage_id="stage_ingest",
                stage_name="Ingestion",
                status="COMPLETED",
                duration_seconds=0.2,
                tool_id="ingest_document",
            )
        ],
        artifacts={},
        errors=[],
        warnings=[],
    )

    payload = {
        "source_path": "data/samples/sample.pdf",
        "pipeline_id": "document_analysis_pipeline",
        "parameters": {"ocr_strategy": "hybrid"},
    }
    response = client.post("/api/v1/pipelines/execute", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["execution_id"] == "exec_http_001"
    assert data["status"] == "COMPLETED"
    assert len(data["stages"]) == 1
    assert data["stages"][0]["stage_id"] == "stage_ingest"


def test_http_execute_pipeline_workspace_boundary_violation(
    client: TestClient, mock_service: MagicMock
) -> None:
    """POST /api/v1/pipelines/execute returns 403 when boundary violated."""
    mock_service.submit_pipeline_execution.side_effect = PermissionError(
        "Input path '/etc/passwd' violates workspace security boundaries"
    )

    payload = {
        "source_path": "/etc/passwd",
        "pipeline_id": "document_analysis_pipeline",
    }
    response = client.post("/api/v1/pipelines/execute", json=payload)
    assert response.status_code == 403
    data = response.json()
    assert data["detail"] == "Access denied: Workspace boundary violation"
    # Verify no raw paths or stack traces leaked
    assert "/etc/passwd" not in data["detail"]
    assert "Traceback" not in response.text


def test_http_execute_pipeline_validation_error(client: TestClient) -> None:
    """POST /api/v1/pipelines/execute returns 422 Unprocessable Entity on schema invalidity."""
    # Missing required 'source_path'
    invalid_payload = {"pipeline_id": "document_analysis_pipeline"}
    response = client.post("/api/v1/pipelines/execute", json=invalid_payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_http_execute_pipeline_internal_error_sanitization(
    client: TestClient, mock_service: MagicMock
) -> None:
    """POST /api/v1/pipelines/execute returns 400 with sanitized message on generic failure."""
    mock_service.submit_pipeline_execution.side_effect = RuntimeError(
        "Critical internal DB connection string /secret/key leaked"
    )

    payload = {
        "source_path": "data/samples/sample.pdf",
        "pipeline_id": "document_analysis_pipeline",
    }
    response = client.post("/api/v1/pipelines/execute", json=payload)
    assert response.status_code == 400
    data = response.json()
    assert data["detail"] == "Pipeline execution failed"
    assert "/secret/key" not in data["detail"]
    assert "Traceback" not in response.text


# =============================================================================
# 2. GET /api/v1/pipelines/executions/{execution_id}
# =============================================================================


def test_http_get_execution_found(client: TestClient, mock_service: MagicMock) -> None:
    """GET /api/v1/pipelines/executions/{execution_id} returns 200 OK when found."""
    mock_service.get_execution_status.return_value = PipelineExecutionResponse(
        execution_id="exec_lookup_001",
        pipeline_id="document_analysis_pipeline",
        pipeline_version="1.0.0",
        status="COMPLETED",
        document_id="doc_lookup_1",
    )

    response = client.get("/api/v1/pipelines/executions/exec_lookup_001")
    assert response.status_code == 200
    assert response.json()["execution_id"] == "exec_lookup_001"


def test_http_get_execution_not_found(client: TestClient, mock_service: MagicMock) -> None:
    """GET /api/v1/pipelines/executions/{execution_id} returns 404 with sanitized message."""
    mock_service.get_execution_status.side_effect = KeyError(
        "Execution ID 'exec_missing' not found"
    )

    response = client.get("/api/v1/pipelines/executions/exec_missing")
    assert response.status_code == 404
    data = response.json()
    assert data["detail"] == "Execution ID 'exec_missing' not found"
    assert "Traceback" not in response.text


# =============================================================================
# 3. POST /api/v1/pipelines/executions/{execution_id}/cancel
# =============================================================================


def test_http_cancel_execution(client: TestClient, mock_service: MagicMock) -> None:
    """POST /api/v1/pipelines/executions/{execution_id}/cancel returns 200 OK with status."""

    mock_service.cancel_execution.return_value = CancelExecutionResponse(
        execution_id="exec_cancel_001",
        cancelled=True,
        message="Cancellation signal transmitted to running pipeline context",
    )

    response = client.post("/api/v1/pipelines/executions/exec_cancel_001/cancel")
    assert response.status_code == 200
    data = response.json()
    assert data["execution_id"] == "exec_cancel_001"
    assert data["cancelled"] is True


# =============================================================================
# 4. GET /api/v1/pipelines
# =============================================================================


def test_http_list_pipelines(client: TestClient, mock_service: MagicMock) -> None:
    """GET /api/v1/pipelines returns 200 OK with list of all pipeline definitions."""

    mock_service.list_pipelines.return_value = ListPipelinesResponse(
        pipelines=[
            {
                "pipeline_id": "document_analysis_pipeline",
                "name": "Standard Analysis",
                "version": "1.0.0",
                "description": "Standard",
                "stages": [],
            },
            {
                "pipeline_id": "financial_filing_pipeline",
                "name": "Financial Filing",
                "version": "1.0.0",
                "description": "Financial",
                "stages": [],
            },
        ],
        total_count=2,
    )

    response = client.get("/api/v1/pipelines")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] == 2
    assert len(data["pipelines"]) == 2
    assert data["pipelines"][0]["pipeline_id"] == "document_analysis_pipeline"


# =============================================================================
# 5. POST /api/v1/evaluations/run
# =============================================================================


def test_http_run_evaluation_success(client: TestClient, mock_service: MagicMock) -> None:
    """POST /api/v1/evaluations/run returns 200 OK with EvaluationResponse."""
    mock_service.submit_evaluation.return_value = EvaluationResponse(
        run_id="run_eval_001",
        dataset_id="financial_filings_v1",
        overall_score=0.945,
        duration_seconds=5.2,
        document_count=10,
        metric_results={},
    )

    payload = {
        "dataset_id": "financial_filings_v1",
        "pipeline_id": "financial_filing_pipeline",
    }
    response = client.post("/api/v1/evaluations/run", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["run_id"] == "run_eval_001"
    assert data["overall_score"] == 0.945


def test_http_run_evaluation_error_sanitization(
    client: TestClient, mock_service: MagicMock
) -> None:
    """POST /api/v1/evaluations/run returns 400 Bad Request with sanitized message on failure."""
    mock_service.submit_evaluation.side_effect = ValueError("Dataset 'unknown' does not exist")

    payload = {"dataset_id": "unknown"}
    response = client.post("/api/v1/evaluations/run", json=payload)
    assert response.status_code == 400
    data = response.json()
    assert data["detail"] == "Evaluation submission failed"
    assert "Traceback" not in response.text


# =============================================================================
# 6. POST /api/v1/benchmarks/run
# =============================================================================


def test_http_run_benchmark_success(client: TestClient, mock_service: MagicMock) -> None:
    """POST /api/v1/benchmarks/run returns 200 OK with BenchmarkResponse."""
    mock_service.submit_benchmark.return_value = BenchmarkResponse(
        benchmark_id="bm_run_001",
        pipeline_id="document_analysis_pipeline",
        overall_pages_per_second=15.4,
        total_duration_seconds=3.2,
        latency_distribution={
            "mean_ms": 65.0,
            "p50_ms": 60.0,
            "p90_ms": 90.0,
            "p95_ms": 110.0,
            "p99_ms": 150.0,
            "min_ms": 40.0,
            "max_ms": 180.0,
        },
        per_document_results=[],
    )

    payload = {
        "pipeline_id": "document_analysis_pipeline",
        "profiles": ["short_digital_form", "scanned_table"],
        "iterations": 2,
    }
    response = client.post("/api/v1/benchmarks/run", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["benchmark_id"] == "bm_run_001"
    assert data["overall_pages_per_second"] == 15.4


def test_http_run_benchmark_error_sanitization(client: TestClient, mock_service: MagicMock) -> None:
    """POST /api/v1/benchmarks/run returns 400 Bad Request with sanitized message on failure."""
    mock_service.submit_benchmark.side_effect = RuntimeError("Benchmark worker died")

    payload = {"pipeline_id": "document_analysis_pipeline"}
    response = client.post("/api/v1/benchmarks/run", json=payload)
    assert response.status_code == 400
    data = response.json()
    assert data["detail"] == "Benchmark submission failed"
    assert "Traceback" not in response.text


# =============================================================================
# 7. GET /api/v1/workspace/{execution_id}/view
# =============================================================================


def test_http_get_workspace_view_success(client: TestClient, mock_service: MagicMock) -> None:
    """GET /api/v1/workspace/{execution_id}/view returns 200 OK with WorkspaceViewResponse."""
    mock_service.get_workspace_view.return_value = WorkspaceViewResponse(
        execution_id="exec_ws_001",
        status="COMPLETED",
        stage_statuses={"s1": "COMPLETED"},
        left_pane=WorkspaceLeftPane(
            document_id="doc_ws_1",
            filename="doc_ws_1.pdf",
            page_count=2,
            modality="digital",
            pages=[{"page_number": 1, "width": 612, "height": 792}],
        ),
        right_pane=WorkspaceRightPane(
            sections=[{"title": "Overview", "content": "..."}],
            tables=[],
            findings=[],
            citations=[],
            limitations=[],
        ),
        available_deliverables=["primary_export"],
    )

    response = client.get("/api/v1/workspace/exec_ws_001/view")
    assert response.status_code == 200
    data = response.json()
    assert data["execution_id"] == "exec_ws_001"
    assert data["left_pane"]["document_id"] == "doc_ws_1"
    assert data["right_pane"]["sections"][0]["title"] == "Overview"


def test_http_get_workspace_view_not_found(client: TestClient, mock_service: MagicMock) -> None:
    """GET /api/v1/workspace/{execution_id}/view returns 404 Not Found on missing execution."""
    mock_service.get_workspace_view.side_effect = KeyError("Execution ID 'exec_404' not found")

    response = client.get("/api/v1/workspace/exec_404/view")
    assert response.status_code == 404
    data = response.json()
    assert data["detail"] == "Execution ID 'exec_404' not found"


def test_http_get_workspace_view_internal_error_sanitization(
    client: TestClient, mock_service: MagicMock
) -> None:
    """GET /api/v1/workspace/{execution_id}/view returns 500 with sanitized message on crash."""
    mock_service.get_workspace_view.side_effect = RuntimeError(
        "Disk read error /private/var/folders/secret"
    )

    response = client.get("/api/v1/workspace/exec_crash/view")
    assert response.status_code == 500
    data = response.json()
    assert data["detail"] == "Workspace view retrieval failed"
    assert "/private/var" not in data["detail"]
    assert "Traceback" not in response.text
