"""FastAPI Route Definitions for DocAgent Backend (Phase 2E).

Exposes REST endpoints for pipeline submission, cancellation, stage results,
dataset evaluation, throughput benchmarking, and workspace two-pane views.
"""

from __future__ import annotations

import logging
from typing import Any

from docagent.api.models import (
    BenchmarkResponse,
    CancelExecutionRequest,
    CancelExecutionResponse,
    EvaluationResponse,
    ListPipelinesResponse,
    PipelineExecutionResponse,
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
    WorkspaceViewResponse,
)
from docagent.api.service import PipelineAPIService

logger = logging.getLogger("docagent.api.routes")


def create_api_router(service: PipelineAPIService | None = None) -> Any:
    """Create and return a configured FastAPI APIRouter instance if FastAPI is installed.

    If FastAPI is not installed, returns a standalone dispatch handler object.
    """
    svc = service or PipelineAPIService()

    try:
        from fastapi import APIRouter, HTTPException, status
    except ImportError:
        logger.info("FastAPI not installed; returning standalone dispatch handler")
        return svc

    router = APIRouter(prefix="/api/v1", tags=["Document Intelligence Pipelines"])

    @router.post(  # type: ignore[untyped-decorator]
        "/pipelines/execute",
        response_model=PipelineExecutionResponse,
        status_code=status.HTTP_200_OK,
    )
    def execute_pipeline(req: SubmitPipelineRequest) -> PipelineExecutionResponse:
        try:
            return svc.submit_pipeline_execution(req)
        except PermissionError as e:
            logger.warning("Pipeline execution denied: %s", e)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Workspace boundary violation",
            ) from e
        except Exception as e:
            logger.error("Pipeline execution failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pipeline execution failed",
            ) from e

    @router.get("/pipelines/executions/{execution_id}", response_model=PipelineExecutionResponse)  # type: ignore[untyped-decorator]
    def get_execution(execution_id: str) -> PipelineExecutionResponse:
        try:
            return svc.get_execution_status(execution_id)
        except KeyError as e:
            logger.debug("Execution not found: %s", e)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution ID '{execution_id}' not found",
            ) from e

    @router.post(  # type: ignore[untyped-decorator]
        "/pipelines/executions/{execution_id}/cancel", response_model=CancelExecutionResponse
    )
    def cancel_execution(execution_id: str) -> CancelExecutionResponse:
        return svc.cancel_execution(CancelExecutionRequest(execution_id=execution_id))

    @router.get("/pipelines", response_model=ListPipelinesResponse)  # type: ignore[untyped-decorator]
    def list_pipelines() -> ListPipelinesResponse:
        return svc.list_pipelines()

    @router.post("/evaluations/run", response_model=EvaluationResponse)  # type: ignore[untyped-decorator]
    def run_evaluation(req: SubmitEvaluationRequest) -> EvaluationResponse:
        try:
            return svc.submit_evaluation(req)
        except Exception as e:
            logger.error("Evaluation submission failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evaluation submission failed",
            ) from e

    @router.post("/benchmarks/run", response_model=BenchmarkResponse)  # type: ignore[untyped-decorator]
    def run_benchmark(req: SubmitBenchmarkRequest) -> BenchmarkResponse:
        try:
            return svc.submit_benchmark(req)
        except Exception as e:
            logger.error("Benchmark submission failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Benchmark submission failed",
            ) from e

    @router.get("/workspace/{execution_id}/view", response_model=WorkspaceViewResponse)  # type: ignore[untyped-decorator]
    def get_workspace_view(execution_id: str) -> WorkspaceViewResponse:
        try:
            return svc.get_workspace_view(execution_id)
        except KeyError as e:
            logger.debug("Workspace view not found: %s", e)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution ID '{execution_id}' not found",
            ) from e
        except Exception as e:
            logger.error("Workspace view retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Workspace view retrieval failed",
            ) from e

    return router
