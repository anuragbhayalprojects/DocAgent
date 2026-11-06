"""FastAPI Route Definitions for DocAgent Backend (Phase 2E).

Exposes REST endpoints for pipeline submission, cancellation, stage results,
dataset evaluation, throughput benchmarking, and workspace two-pane views.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

try:
    from starlette.requests import Request
    from starlette.responses import Response
except ImportError:
    Request = Any  # type: ignore[misc,assignment]
    Response = Any  # type: ignore[misc,assignment]

from docagent.api.models import (
    AgentTaskStatusResponse,
    AgentTaskSubmissionRequest,
    AgentTaskSubmissionResponse,
    BenchmarkResponse,
    CancelExecutionRequest,
    CancelExecutionResponse,
    DocumentChatRequest,
    DocumentChatResponse,
    DocumentListResponse,
    DocumentMetadataResponse,
    DocumentResolveElementResponse,
    DocumentUploadResponse,
    EvaluationResponse,
    ExtractedContentResponse,
    ListPipelinesResponse,
    ModelHealthResponse,
    ModelListResponse,
    PageLayoutResponse,
    PagePlanResponse,
    PageProcessorComparisonResponse,
    PipelineExecutionResponse,
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
    SwitchModelProfileRequest,
    SwitchModelProfileResponse,
    WorkspaceViewResponse,
)
from docagent.api.service import PipelineAPIService
from docagent.persistence.repository import CDOIntegrityError

logger = logging.getLogger("docagent.api.routes")


def create_api_router(service: PipelineAPIService | None = None) -> Any:
    """Create and return a configured FastAPI APIRouter instance for pipeline operations.

    Maintains full compatibility with Phase 2E test suites and pipeline contracts.
    """
    svc = service or PipelineAPIService()

    try:
        from fastapi import APIRouter, HTTPException, status
    except ImportError:
        logger.info("FastAPI not installed; returning standalone dispatch handler")
        return svc

    router = APIRouter(prefix="/api/v1", tags=["DocAgent Pipelines"])

    @router.post(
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

    @router.get("/pipelines/executions/{execution_id}", response_model=PipelineExecutionResponse)
    def get_execution(execution_id: str) -> PipelineExecutionResponse:
        try:
            return svc.get_execution_status(execution_id)
        except KeyError as e:
            logger.debug("Execution not found: %s", e)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution ID '{execution_id}' not found",
            ) from e

    @router.post(
        "/pipelines/executions/{execution_id}/cancel", response_model=CancelExecutionResponse
    )
    def cancel_execution(execution_id: str) -> CancelExecutionResponse:
        return svc.cancel_execution(CancelExecutionRequest(execution_id=execution_id))

    @router.get("/pipelines", response_model=ListPipelinesResponse)
    def list_pipelines() -> ListPipelinesResponse:
        return svc.list_pipelines()

    @router.post("/evaluations/run", response_model=EvaluationResponse)
    def run_evaluation(req: SubmitEvaluationRequest) -> EvaluationResponse:
        try:
            return svc.submit_evaluation(req)
        except Exception as e:
            logger.error("Evaluation submission failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evaluation submission failed",
            ) from e

    @router.post("/benchmarks/run", response_model=BenchmarkResponse)
    def run_benchmark(req: SubmitBenchmarkRequest) -> BenchmarkResponse:
        try:
            return svc.submit_benchmark(req)
        except Exception as e:
            logger.error("Benchmark submission failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Benchmark submission failed",
            ) from e

    @router.get("/workspace/{execution_id}/view", response_model=WorkspaceViewResponse)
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


def create_application_router(service: PipelineAPIService | None = None) -> Any:
    """Create and return a configured FastAPI APIRouter instance for document intelligence."""
    svc = service or PipelineAPIService()

    try:
        from fastapi import APIRouter, HTTPException, Query, Response, status
    except ImportError:
        logger.info("FastAPI not installed; returning standalone dispatch handler")
        return svc

    router = APIRouter(prefix="/api/v1", tags=["DocAgent Application"])

    @router.get(
        "/documents",
        response_model=DocumentListResponse,
        summary="List documents",
        description="List all available documents in the document library.",
    )
    def list_documents() -> DocumentListResponse:
        return svc.list_documents()

    @router.post(
        "/documents/upload",
        response_model=DocumentUploadResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Upload document",
        description="Upload a PDF document for processing by the autonomous agent.",
    )
    async def upload_document(
        request: Request,
        filename: str | None = Query(default=None),
        pipeline_id: str | None = Query(default=None),
    ) -> DocumentUploadResponse:
        try:
            content_type = request.headers.get("content-type", "")
            raw_body = await request.body()
            upload_filename = filename or request.headers.get("x-filename") or "upload.pdf"
            file_bytes = raw_body

            if "multipart/form-data" in content_type:
                import email

                msg = email.message_from_bytes(
                    f"Content-Type: {content_type}\r\n\r\n".encode("latin1") + raw_body
                )
                for part in msg.walk():
                    part_fname = part.get_filename()
                    part_bytes = part.get_payload(decode=True)
                    if isinstance(part_bytes, bytes) and part_bytes:
                        file_bytes = part_bytes
                        if part_fname:
                            upload_filename = part_fname
                        break
            elif "application/json" in content_type:
                import base64
                import json

                data = json.loads(raw_body)
                upload_filename = data.get("filename", upload_filename)
                if "content_base64" in data:
                    file_bytes = base64.b64decode(data["content_base64"])
                elif "file_path" in data:
                    with open(data["file_path"], "rb") as f:
                        file_bytes = f.read()

            return svc.upload_document(
                file_bytes, filename=upload_filename, pipeline_id=pipeline_id
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
        except Exception as e:
            logger.error("Document upload failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to process document: {e}",
            ) from e

    @router.get("/documents/{document_id}/pages/{page_number}/render")
    def render_document_page(
        document_id: str,
        page_number: int,
        dpi: int = Query(default=150, ge=36, le=300),
        format: str = Query(default="image", description="Output format: 'image' or 'json'"),
    ) -> Any:
        try:
            img_bytes, resp = svc.render_page(document_id, page_number=page_number, dpi=dpi)
            if format == "json":
                return resp
            return Response(content=img_bytes, media_type="image/png")
        except FileNotFoundError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Page rendering failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to render page: {e}",
            ) from e

    @router.get("/documents/{document_id}/pdf")
    def get_document_pdf(document_id: str) -> Any:
        try:
            from fastapi.responses import FileResponse

            pdf_path = svc.get_document_pdf_path(document_id)
            return FileResponse(
                path=str(pdf_path),
                media_type="application/pdf",
                filename=pdf_path.name,
                headers={"Content-Disposition": f'inline; filename="{pdf_path.name}"'},
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Original PDF retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to retrieve PDF: {e}",
            ) from e

    @router.get("/documents/{document_id}/metadata", response_model=DocumentMetadataResponse)
    def get_document_metadata(document_id: str) -> DocumentMetadataResponse:
        try:
            return svc.get_document_metadata(document_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.get("/documents/{document_id}/extracted", response_model=ExtractedContentResponse)
    def get_extracted_content(document_id: str) -> ExtractedContentResponse:
        try:
            return svc.get_extracted_content(document_id)
        except Exception as e:
            logger.error("Extracted content retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.get("/documents/{document_id}/cdo")
    def get_document_cdo(
        document_id: str, revision: int | None = None
    ) -> dict[str, Any]:
        """Retrieve authoritative Canonical Document Object (CDO) representation."""
        try:
            cdo = svc.get_cdo(document_id, revision_number=revision)
            if not cdo:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"CDO not found for document '{document_id}'",
                )
            return cdo.model_dump(mode="json")
        except CDOIntegrityError as e:
            logger.error("CDO integrity verification failed for %s: %s", document_id, e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Integrity verification failed for document '{e.document_id}'"
                + (f" revision {e.revision_number}" if e.revision_number is not None else "")
                + f": {e}",
            ) from e
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(e),
            ) from e
        except HTTPException:
            raise
        except Exception as e:
            logger.error("CDO retrieval failed for %s: %s", document_id, e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to retrieve CDO: {e}",
            ) from e

    @router.get("/documents/{document_id}/revisions")
    def list_document_revisions(document_id: str) -> list[dict[str, Any]]:
        """List all persisted CDO revisions for a document."""
        try:
            return svc.list_cdo_revisions(document_id)
        except Exception as e:
            logger.error("Listing CDO revisions failed for %s: %s", document_id, e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to list revisions: {e}",
            ) from e

    @router.get("/documents/{document_id}/export")
    def export_document(
        document_id: str,
        format: str = Query(default="json", description="Export format: 'json' or 'xlsx'"),
    ) -> Response:
        """Export document intelligence as JSON or Excel (.xlsx)."""
        try:
            data_bytes, mime_type, filename = svc.export_document(document_id, export_format=format)
            return Response(
                content=data_bytes,
                media_type=mime_type,
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
        except FileNotFoundError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Export failed for document %s: %s", document_id, e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Export failed: {e}",
            ) from e

    @router.get(
        "/documents/{document_id}/pages/{page_number}/layout",
        response_model=PageLayoutResponse,
    )
    def get_page_layout(document_id: str, page_number: int) -> PageLayoutResponse:
        try:
            return svc.get_page_layout(document_id, page_number)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Page layout retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.get(
        "/documents/{document_id}/pages/{page_number}/plan",
        response_model=PagePlanResponse,
    )
    def get_page_plan(document_id: str, page_number: int) -> PagePlanResponse:
        try:
            return svc.get_page_plan(document_id, page_number)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Page plan retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.get(
        "/documents/{document_id}/pages/{page_number}/comparison",
        response_model=PageProcessorComparisonResponse,
    )
    def get_page_comparison(
        document_id: str, page_number: int
    ) -> PageProcessorComparisonResponse:
        try:
            return svc.get_page_comparison(document_id, page_number)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
        except Exception as e:
            logger.error("Page comparison retrieval failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.get("/documents/{document_id}/resolve", response_model=DocumentResolveElementResponse)
    def resolve_element(
        document_id: str,
        page: int = 1,
        x_pct: float = 0.0,
        y_pct: float = 0.0,
    ) -> DocumentResolveElementResponse:
        try:
            return svc.resolve_element(document_id, page_number=page, x_pct=x_pct, y_pct=y_pct)
        except Exception as e:
            logger.error("Element resolution failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.post(
        "/agent/task",
        response_model=AgentTaskSubmissionResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def submit_agent_task(req: AgentTaskSubmissionRequest) -> AgentTaskSubmissionResponse:
        try:
            return svc.submit_agent_task(req)
        except Exception as e:
            logger.error("Agent task submission failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Task submission failed: {e}",
            ) from e

    @router.get("/agent/tasks/{task_id}", response_model=AgentTaskStatusResponse)
    def get_agent_task_status(task_id: str) -> AgentTaskStatusResponse:
        try:
            return svc.get_agent_task_status(task_id)
        except KeyError as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Task '{task_id}' not found"
            ) from e
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            ) from e

    @router.post("/agent/chat", response_model=DocumentChatResponse)
    def chat_with_document(req: DocumentChatRequest) -> DocumentChatResponse:
        try:
            return svc.chat_with_document(req)
        except Exception as e:
            logger.error("Chat query failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Chat execution failed: {e}",
            ) from e

    @router.get("/models", response_model=ModelListResponse)
    def list_models() -> ModelListResponse:
        try:
            return svc.list_models()
        except Exception as e:
            logger.error("List models failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to list models: {e}",
            ) from e

    @router.get("/models/health", response_model=ModelHealthResponse)
    def check_model_health() -> ModelHealthResponse:
        try:
            return svc.check_model_health()
        except Exception as e:
            logger.error("Check model health failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to check model health: {e}",
            ) from e

    @router.post("/models/profile", response_model=SwitchModelProfileResponse)
    def switch_model_profile(
        req: SwitchModelProfileRequest,
    ) -> SwitchModelProfileResponse:
        try:
            return svc.switch_model_profile(req)
        except ValueError as e:
            logger.warning("Invalid model profile: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            ) from e
        except Exception as e:
            logger.error("Switch model profile failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to switch model profile: {e}",
            ) from e

    return router


def create_app(service: PipelineAPIService | None = None) -> Any:
    """Create a fully configured FastAPI application with CORS and all routers mounted."""
    svc = service or PipelineAPIService()
    try:
        from fastapi import FastAPI
        from fastapi.middleware.cors import CORSMiddleware

        app = FastAPI(
            title="DocAgent Intelligence API",
            description="Autonomous, persistent, local-first document intelligence agent",
            version="0.1.0",
        )

        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        pipeline_router = create_api_router(svc)
        app_router = create_application_router(svc)

        app.include_router(pipeline_router)
        app.include_router(app_router)

        @app.get("/v1/models", include_in_schema=False)
        def get_v1_models() -> Any:
            return svc.list_models()

        # Mount frontend static assets if available
        assets_path = None
        for cand in [Path("frontend/dist/assets"), Path("src/docagent/api/static/assets")]:
            if cand.exists():
                assets_path = cand
                break

        if assets_path is not None:
            from fastapi.staticfiles import StaticFiles

            app.mount("/assets", StaticFiles(directory=str(assets_path)), name="assets")

        from fastapi.responses import HTMLResponse

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        @app.get("/app", response_class=HTMLResponse, include_in_schema=False)
        def serve_app() -> Any:
            for p in [
                Path("frontend/dist/index.html"),
                Path("src/docagent/api/static/index.html"),
                Path("frontend/index.html"),
            ]:
                if p.exists():
                    return HTMLResponse(content=p.read_text(encoding="utf-8"))
            return HTMLResponse(
                content="<h1>DocAgent API Running</h1><p>Frontend dist not found.</p>"
            )

        return app
    except ImportError:
        logger.info("FastAPI not installed; returning standalone service")
        return svc
