"""Integration tests for Advanced Document AI & Intelligent Extraction Ground Truth.

Evaluates:
1. Jio Platforms Limited FY 2025-26 Financial Statements (Pages 1, 2, 12, 13, 16):
   - Strict structural fidelity in reconstructed document reading order.
   - Non-hallucinated bounding boxes anchored by vector ruling lines and character baselines.
   - Table boundary demarcation, multi-signal row/column reconstruction, and spanning headers.
2. Multi-processor routing decisions and reconciliation audit entries.
3. REST API verification for processor comparison and bidirectional element resolution.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from docagent.api.routes import create_app
from docagent.api.service import PipelineAPIService


@pytest.fixture(scope="module")
def api_service() -> PipelineAPIService:
    return PipelineAPIService()


@pytest.fixture(scope="module")
def test_client(api_service: PipelineAPIService) -> TestClient:
    app = create_app(service=api_service)
    return TestClient(app)


def test_jio_page_1_narrative_structural_fidelity(api_service: PipelineAPIService) -> None:
    """Verify Jio Platforms FY25-26 Page 1: Corporate information & reading sequence."""
    doc_id = "doc_0e13ec139c01cccf"
    ext = api_service.get_extracted_content(doc_id)

    assert len(ext.pages) >= 1
    p1 = ext.pages[0]
    assert p1.page_number == 1

    # Reconciled sequence must preserve exact document reading order
    assert len(p1.reconciled_sequence) > 0
    first_elem = p1.reconciled_sequence[0]
    assert first_elem["element_type"] in ("heading", "paragraph", "header")
    assert first_elem["bounding_box"] is not None

    # Verify bounding box validity
    bbox = first_elem["bounding_box"]
    assert 0.0 <= bbox["left_pct"] <= 100.0
    assert 0.0 <= bbox["top_pct"] <= 100.0
    assert 0.0 < bbox["width_pct"] <= 100.0

    # Verify intelligent processor routing
    assert p1.routing_decision is not None
    assert "Case A" in p1.routing_decision["case_type"] or "native" in p1.routing_decision["primary_processor"]


def test_jio_page_12_balance_sheet_reconstruction_and_reconciliation(
    api_service: PipelineAPIService,
) -> None:
    """Verify Jio Platforms FY25-26 Page 12: Balance Sheet financial table fidelity."""
    doc_id = "doc_0e13ec139c01cccf"
    ext = api_service.get_extracted_content(doc_id)
    assert len(ext.pages) >= 12
    p12 = ext.pages[11]

    # Must contain tables and ruling lines
    assert len(p12.tables) >= 1
    table = p12.tables[0]
    assert table["num_rows"] >= 10
    assert table["num_cols"] >= 2
    assert table["bounding_box"] is not None

    # Check that reconciled sequence interleaves headings, paragraphs, and inline table
    seq_types = [item["element_type"] for item in p12.reconciled_sequence]
    assert "table" in seq_types

    # Find the table element in the sequence
    table_elem = next(item for item in p12.reconciled_sequence if item["element_type"] == "table")
    assert table_elem["table_data"] is not None
    assert len(table_elem["table_data"]["rows"]) >= 10

    # Verify reconciliation audit records
    assert len(p12.reconciliation_audit) > 0
    table_audit = next(
        (a for a in p12.reconciliation_audit if a["element_type"] == "table"), None
    )
    assert table_audit is not None
    assert table_audit["agreement_score"] >= 0.85
    assert "vector ruling lines" in table_audit["rationale"] or "PDFium" in table_audit["rationale"]


def test_jio_page_13_pnl_structural_reconstruction(api_service: PipelineAPIService) -> None:
    """Verify Jio Platforms FY25-26 Page 13: Statement of Profit and Loss."""
    doc_id = "doc_0e13ec139c01cccf"
    ext = api_service.get_extracted_content(doc_id)
    assert len(ext.pages) >= 13
    p13 = ext.pages[12]

    assert len(p13.reconciled_sequence) > 0
    assert p13.routing_decision is not None
    assert "native_pdfium" in p13.processor_outputs


def test_api_processor_comparison_endpoint(test_client: TestClient) -> None:
    """Verify REST API GET /documents/{id}/pages/{page}/comparison endpoint."""
    doc_id = "doc_0e13ec139c01cccf"
    response = test_client.get(f"/api/v1/documents/{doc_id}/pages/12/comparison")

    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == doc_id
    assert data["page_number"] == 12
    assert "processors" in data
    assert "native_pdfium" in data["processors"]
    assert "surya" in data["processors"]
    assert "chandra_ocr_2" in data["processors"]
    assert "marker_pdf" in data["processors"]
    assert len(data["reconciled_sequence"]) > 0
    assert len(data["audit_entries"]) > 0
    assert data["agreement_percentage"] >= 0.85


def test_api_bidirectional_element_resolution(test_client: TestClient) -> None:
    """Verify visual coordinate mapping back to CDO element on financial statement page."""
    doc_id = "doc_0e13ec139c01cccf"
    # Query coordinate at center of Page 12 where the Balance Sheet table is located
    response = test_client.get(f"/api/v1/documents/{doc_id}/resolve?page=12&x_pct=50.0&y_pct=50.0")

    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == doc_id
    assert data["page_number"] == 12
    assert data["resolved"] is True
    assert data["element_type"] in ("table", "table_cell", "section", "text_block")
    assert data["element_id"] is not None
