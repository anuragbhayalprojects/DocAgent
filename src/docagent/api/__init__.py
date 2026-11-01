"""DocAgent Backend API and Routing Module (Phase 2E).

Exports API models, service layer, and router factories.
"""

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

__all__ = [
    "BenchmarkResponse",
    "CancelExecutionRequest",
    "CancelExecutionResponse",
    "EvaluationResponse",
    "ListPipelinesResponse",
    "PipelineAPIService",
    "PipelineExecutionResponse",
    "StageResultResponse",
    "SubmitBenchmarkRequest",
    "SubmitEvaluationRequest",
    "SubmitPipelineRequest",
    "WorkspaceLeftPane",
    "WorkspaceRightPane",
    "WorkspaceViewResponse",
    "create_api_router",
]
