"""Unit tests for DocAgent End-to-End Application API endpoints.

Tests document upload, page rendering, metadata, extracted content retrieval,
agent task submission/status, and grounded chat with citations.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docagent.api.models import (
    AgentTaskStatusResponse,
    AgentTaskSubmissionResponse,
    DocumentChatCitation,
    DocumentChatResponse,
    DocumentMetadataResponse,
    DocumentPageRenderResponse,
    DocumentResolveElementResponse,
    DocumentUploadResponse,
    ExtractedContentResponse,
)
from docagent.api.routes import create_app, create_application_router
from docagent.api.service import PipelineAPIService


@pytest.fixture
def mock_service() -> MagicMock:
    """Mock PipelineAPIService for application endpoints."""
    svc = MagicMock(spec=PipelineAPIService)
    return svc


@pytest.fixture
def client(mock_service: MagicMock) -> TestClient:
    """Create FastAPI TestClient mounted with application router."""
    app = FastAPI(title="DocAgent Application Test")
    router = create_application_router(mock_service)
    app.include_router(router)
    return TestClient(app)


def test_upload_document_success(client: TestClient, mock_service: MagicMock) -> None:
    """Test successful PDF upload via raw binary body."""
    mock_service.upload_document.return_value = DocumentUploadResponse(
        document_id="doc_test123",
        filename="test.pdf",
        content_hash="abc123sha",
        file_size_bytes=1024,
        page_count=5,
        storage_path="data/raw/test.pdf",
        modality="digital",
        cdo_available=True,
        uploaded_at="2026-11-02T12:00:00Z",
    )

    pdf_bytes = b"%PDF-1.4 test document content"
    response = client.post(
        "/api/v1/documents/upload?filename=test.pdf",
        content=pdf_bytes,
        headers={"content-type": "application/pdf"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["document_id"] == "doc_test123"
    assert data["filename"] == "test.pdf"
    assert data["page_count"] == 5
    mock_service.upload_document.assert_called_once()


def test_upload_document_json_payload(client: TestClient, mock_service: MagicMock) -> None:
    """Test PDF upload via JSON payload referencing base64 content."""
    mock_service.upload_document.return_value = DocumentUploadResponse(
        document_id="doc_json456",
        filename="custom.pdf",
        content_hash="def456sha",
        file_size_bytes=2048,
        page_count=3,
        storage_path="data/raw/custom.pdf",
        modality="digital",
        cdo_available=False,
        uploaded_at="2026-11-02T12:00:00Z",
    )

    payload = {
        "filename": "custom.pdf",
        "content_base64": "JVBERi0xLjQKJcTl8uXrCg==",  # %PDF-1.4 header base64
    }
    response = client.post(
        "/api/v1/documents/upload",
        json=payload,
    )

    assert response.status_code == 201
    data = response.json()
    assert data["document_id"] == "doc_json456"
    assert data["page_count"] == 3


def test_upload_document_invalid_pdf(client: TestClient, mock_service: MagicMock) -> None:
    """Test upload validation error when non-PDF content is sent."""
    mock_service.upload_document.side_effect = ValueError(
        "Uploaded file is not a valid PDF (missing %PDF- header)"
    )

    response = client.post(
        "/api/v1/documents/upload",
        content=b"not a valid pdf",
        headers={"content-type": "application/octet-stream"},
    )

    assert response.status_code == 400
    assert "not a valid PDF" in response.json()["detail"]


def test_render_page_image_format(client: TestClient, mock_service: MagicMock) -> None:
    """Test rendering a page as PNG image bytes."""
    fake_png = b"\x89PNG\r\n\x1a\nfakeimagebytes"
    render_meta = DocumentPageRenderResponse(
        document_id="doc_test123",
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        dpi=150,
        image_data_base64="",
    )
    mock_service.render_page.return_value = (fake_png, render_meta)

    response = client.get("/api/v1/documents/doc_test123/pages/1/render?dpi=150")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == fake_png
    mock_service.render_page.assert_called_with("doc_test123", page_number=1, dpi=150)


def test_render_page_json_format(client: TestClient, mock_service: MagicMock) -> None:
    """Test rendering a page returning JSON metadata with base64 image."""
    fake_png = b"dummy"
    render_meta = DocumentPageRenderResponse(
        document_id="doc_test123",
        page_number=2,
        width_pts=595.0,
        height_pts=842.0,
        dpi=150,
        image_data_base64="data:image/png;base64,ZmFrZQ==",
    )
    mock_service.render_page.return_value = (fake_png, render_meta)

    response = client.get("/api/v1/documents/doc_test123/pages/2/render?format=json")

    assert response.status_code == 200
    data = response.json()
    assert data["page_number"] == 2
    assert data["width_pts"] == 595.0
    assert "base64" in data["image_data_base64"]


def test_render_page_not_found(client: TestClient, mock_service: MagicMock) -> None:
    """Test 404 response when document does not exist for rendering."""
    mock_service.render_page.side_effect = FileNotFoundError(
        "Document not found: data/raw/missing.pdf"
    )

    response = client.get("/api/v1/documents/missing_doc/pages/1/render")
    assert response.status_code == 404
    assert "Document not found" in response.json()["detail"]


def test_get_document_metadata(client: TestClient, mock_service: MagicMock) -> None:
    """Test retrieving document metadata."""
    mock_service.get_document_metadata.return_value = DocumentMetadataResponse(
        document_id="doc_abc",
        filename="financials.pdf",
        content_hash="hash123",
        file_size_bytes=50000,
        page_count=51,
        modality="digital",
        domain="financial",
        document_type="financial_statement",
        has_cdo=True,
    )

    response = client.get("/api/v1/documents/doc_abc/metadata")
    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == "doc_abc"
    assert data["page_count"] == 51
    assert data["has_cdo"] is True


def test_get_extracted_content(client: TestClient, mock_service: MagicMock) -> None:
    """Test retrieving structured extracted content (sections, tables, raw views)."""
    mock_service.get_extracted_content.return_value = ExtractedContentResponse(
        document_id="doc_legal",
        filename="startup_founders_sha.pdf",
        page_count=13,
        sections=[
            {
                "id": "sec_1",
                "title": "1. Definitions",
                "page_number": 1,
                "text": "Definitions and Interpretation",
                "bounding_box": {"left": 54.0, "bottom": 700.0, "right": 300.0, "top": 720.0},
            }
        ],
        tables=[
            {
                "id": "tbl_1",
                "page_number": 3,
                "num_rows": 2,
                "num_cols": 2,
                "headers": ["Founder", "Shares"],
                "rows": [["Alice", "50,000"], ["Bob", "50,000"]],
                "bounding_box": {"left": 50.0, "bottom": 400.0, "right": 500.0, "top": 550.0},
            }
        ],
        raw_markdown="# Founders Agreement\n\n## 1. Definitions\nDefinitions and Interpretation",
        raw_json={"document_id": "doc_legal"},
    )

    response = client.get("/api/v1/documents/doc_legal/extracted")
    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == "doc_legal"
    assert len(data["sections"]) == 1
    assert data["sections"][0]["title"] == "1. Definitions"
    assert len(data["tables"]) == 1
    assert data["tables"][0]["headers"] == ["Founder", "Shares"]
    assert "Founders Agreement" in data["raw_markdown"]


def test_submit_agent_task(client: TestClient, mock_service: MagicMock) -> None:
    """Test submitting an autonomous agent task."""
    mock_service.submit_agent_task.return_value = AgentTaskSubmissionResponse(
        task_id="task_999",
        status="PENDING",
        objective="Extract balance sheet",
        document_ids=["doc_123"],
        created_at="2026-11-02T12:00:00Z",
    )

    req = {"objective_description": "Extract balance sheet", "document_ids": ["doc_123"]}
    response = client.post("/api/v1/agent/task", json=req)
    assert response.status_code == 201
    data = response.json()
    assert data["task_id"] == "task_999"
    assert data["status"] == "PENDING"


def test_get_agent_task_status(client: TestClient, mock_service: MagicMock) -> None:
    """Test retrieving agent task status."""
    mock_service.get_agent_task_status.return_value = AgentTaskStatusResponse(
        task_id="task_999",
        status="COMPLETED",
        progress_percent=100.0,
        result={"extracted_cells": 16},
    )

    response = client.get("/api/v1/agent/tasks/task_999")
    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == "task_999"
    assert data["status"] == "COMPLETED"
    assert data["result"]["extracted_cells"] == 16


def test_chat_with_document_grounded_citations(client: TestClient, mock_service: MagicMock) -> None:
    """Test grounded document Q&A returning verifiable citations with normalized bounding boxes."""
    citation = DocumentChatCitation(
        citation_id="cit_1",
        page_number=2,
        bounding_box={
            "left": 72.0,
            "bottom": 450.0,
            "right": 540.0,
            "top": 500.0,
            "left_pct": 11.76,
            "top_pct": 36.87,
            "width_pct": 76.47,
            "height_pct": 6.31,
        },
        source_text=(
            "Share Capital: The authorized share capital is INR 10,00,000 "
            "divided into 1,00,000 shares."
        ),
        element_type="text_block",
        confidence=0.98,
    )
    mock_service.chat_with_document.return_value = DocumentChatResponse(
        document_id="doc_legal",
        question="What is the authorized share capital?",
        answer="The authorized share capital is INR 10,00,000 divided into 1,00,000 shares.",
        citations=[citation],
        relevant_sections=["sec_shares"],
        relevant_tables=[],
        confidence=0.98,
        mode="deterministic_grounded",
    )

    req = {
        "document_id": "doc_legal",
        "question": "What is the authorized share capital?",
    }
    response = client.post("/api/v1/agent/chat", json=req)
    assert response.status_code == 200
    data = response.json()
    assert "INR 10,00,000" in data["answer"]
    assert len(data["citations"]) == 1
    cit = data["citations"][0]
    assert cit["page_number"] == 2
    assert "left_pct" in cit["bounding_box"]
    assert cit["bounding_box"]["left_pct"] == 11.76
    assert cit["confidence"] == 0.98


def test_resolve_element_endpoint(client: TestClient, mock_service: MagicMock) -> None:
    """Test resolving click coordinate to CDO element (Direction B)."""
    mock_service.resolve_element.return_value = DocumentResolveElementResponse(
        document_id="doc_resolve_test",
        page_number=1,
        x_pct=25.5,
        y_pct=30.0,
        resolved=True,
        element_type="table",
        element_id="tbl_1",
        title_or_preview="Balance Sheet",
        bounding_box={"left_pct": 20.0, "top_pct": 25.0, "width_pct": 50.0, "height_pct": 20.0},
    )

    resp = client.get("/api/v1/documents/doc_resolve_test/resolve?page=1&x_pct=25.5&y_pct=30.0")
    assert resp.status_code == 200
    data = resp.json()
    assert data["resolved"] is True
    assert data["element_type"] == "table"
    assert data["element_id"] == "tbl_1"
    assert data["bounding_box"]["left_pct"] == 20.0


def test_create_app_integration(mock_service: MagicMock) -> None:
    """Test that create_app configures both pipeline and application routes with CORS."""
    app = create_app(mock_service)
    client = TestClient(app)

    # Test an application route on create_app
    mock_service.get_document_metadata.return_value = DocumentMetadataResponse(
        document_id="doc_app_test",
        filename="test.pdf",
        content_hash="abc",
        file_size_bytes=100,
        page_count=1,
        modality="digital",
    )
    resp = client.get("/api/v1/documents/doc_app_test/metadata")
    assert resp.status_code == 200

    # Test that root and /app serve the desktop workspace single page app
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "DocAgent" in root_resp.text
    assert "root" in root_resp.text

    app_resp = client.get("/app")
    assert app_resp.status_code == 200
    assert "DocAgent" in app_resp.text


def test_models_endpoints(client: TestClient, mock_service: MagicMock) -> None:
    """Test /models and /models/health endpoints."""
    from docagent.api.models import ModelHealthItem, ModelHealthResponse, ModelInfoItem, ModelListResponse

    mock_service.list_models.return_value = ModelListResponse(
        models=[
            ModelInfoItem(
                model_id="qwen2.5:7b-instruct",
                provider="ollama",
                capabilities=["general_reasoning"],
                context_window_tokens=32768,
                supports_vision=False,
                status="AVAILABLE",
            ),
            ModelInfoItem(
                model_id="gemma3:4b",
                provider="ollama",
                capabilities=["general_reasoning", "vision"],
                context_window_tokens=131072,
                supports_vision=True,
                status="AVAILABLE",
            ),
        ],
        default_provider="ollama",
        count=2,
    )

    resp = client.get("/api/v1/models")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 2
    assert data["models"][0]["model_id"] == "qwen2.5:7b-instruct"
    assert data["models"][1]["supports_vision"] is True

    mock_service.check_model_health.return_value = ModelHealthResponse(
        providers={
            "ollama": ModelHealthItem(
                provider_name="ollama",
                is_healthy=True,
                latency_ms=12.5,
                available_models=["qwen2.5:7b-instruct", "gemma3:4b"],
            )
        },
        primary_server_status="online",
    )

    resp_health = client.get("/api/v1/models/health")
    assert resp_health.status_code == 200
    data_health = resp_health.json()
    assert data_health["primary_server_status"] == "online"
    assert data_health["providers"]["ollama"]["is_healthy"] is True

    # Test profile switching endpoint
    from docagent.api.models import SwitchModelProfileResponse

    mock_service.switch_model_profile.return_value = SwitchModelProfileResponse(
        success=True,
        active_profile="local_lightweight",
        primary_llm="qwen2.5:3b-instruct",
        active_models=["qwen2.5:3b-instruct"],
        inactive_models=["qwen2.5:7b-instruct", "gemma3:4b"],
        message="Switched active AI profile to 'local_lightweight'",
    )

    resp_prof = client.post("/api/v1/models/profile", json={"profile_id": "local_lightweight"})
    assert resp_prof.status_code == 200
    prof_data = resp_prof.json()
    assert prof_data["success"] is True
    assert prof_data["active_profile"] == "local_lightweight"
    assert prof_data["primary_llm"] == "qwen2.5:3b-instruct"

    # Test invalid profile switching error handling
    mock_service.switch_model_profile.side_effect = ValueError("Model profile 'invalid_profile' not found")
    resp_invalid = client.post("/api/v1/models/profile", json={"profile_id": "invalid_profile"})
    assert resp_invalid.status_code == 400
    assert "not found" in resp_invalid.json()["detail"]


def test_list_documents_endpoint(client: TestClient, mock_service: MagicMock) -> None:
    """Test GET /api/v1/documents returns document list."""
    from docagent.api.models import DocumentListResponse

    mock_service.list_documents.return_value = DocumentListResponse(
        documents=[
            DocumentMetadataResponse(
                document_id="doc_123",
                filename="doc1.pdf",
                page_count=5,
                modality="digital",
                content_hash="hash123",
                file_size_bytes=1000,
                has_cdo=True,
            )
        ],
        total=1,
    )

    resp = client.get("/api/v1/documents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert len(data["documents"]) == 1
    assert data["documents"][0]["document_id"] == "doc_123"
    assert data["documents"][0]["has_cdo"] is True


def test_export_document_endpoint(client: TestClient, mock_service: MagicMock) -> None:
    """Test GET /api/v1/documents/{id}/export for json and xlsx."""
    mock_service.export_document.return_value = (
        b'{"document_id": "doc_123"}',
        "application/json",
        "doc_123_cdo.json",
    )

    resp = client.get("/api/v1/documents/doc_123/export?format=json")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/json"
    assert "doc_123_cdo.json" in resp.headers["content-disposition"]
    assert resp.content == b'{"document_id": "doc_123"}'

    # Excel export
    mock_service.export_document.return_value = (
        b"PK\x03\x04fake_excel_bytes",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "doc_123_tables.xlsx",
    )
    resp_xlsx = client.get("/api/v1/documents/doc_123/export?format=xlsx")
    assert resp_xlsx.status_code == 200
    assert "spreadsheetml" in resp_xlsx.headers["content-type"]
    assert "doc_123_tables.xlsx" in resp_xlsx.headers["content-disposition"]

    # Unsupported format
    mock_service.export_document.side_effect = ValueError("Unsupported export format 'pdf'")
    resp_bad = client.get("/api/v1/documents/doc_123/export?format=pdf")
    assert resp_bad.status_code == 400
    assert "Unsupported export format" in resp_bad.json()["detail"]


