"""End-to-End Ground Truth Integration Tests for Stage 2.

Validates Visual Layout Understanding, Multi-Signal Table Reconstruction,
Multi-Label Classification, and Composable Page Planning across the benchmark PDFs:
- Jio Platforms Limited FY 2025-26 Financial Statements (51 pages)
- Startup India Founders' Shareholders' Agreement (13 pages)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from docagent.api.routes import create_app
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.classification.page_classifier import PageClassifier
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedPage,
)
from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine
from docagent.document_intelligence.planning.page_processing_planner import PageProcessingPlanBuilder
from docagent.document_intelligence.tables.enhanced_reconstructor import EnhancedTableReconstructor


@pytest.fixture(scope="module")
def api_service() -> PipelineAPIService:
    return PipelineAPIService()


@pytest.fixture(scope="module")
def client(api_service: PipelineAPIService) -> TestClient:
    app = create_app(service=api_service)
    return TestClient(app)


def test_jio_financial_report_ground_truth(api_service: PipelineAPIService) -> None:
    """Validate Stage 2 pipeline on Jio Platforms FY 25-26 financial benchmark."""
    doc_id = "doc_0e13ec139c01cccf"
    content = api_service.get_extracted_content(doc_id)

    assert content.document_id == doc_id
    assert len(content.pages) >= 51

    # 1. Page 1: Cover Page
    p1 = next(p for p in content.pages if p.page_number == 1)
    assert p1.page_type in ("cover_page", "title_page", "body")
    assert len(p1.layout_regions) >= 1

    # 2. Page 2: Auditor Report
    p2 = next(p for p in content.pages if p.page_number == 2)
    assert p2.page_type == "auditor_report"
    assert p2.page_classification is not None
    assert p2.page_classification["primary_type"] == "auditor_report"

    # 3. Page 12: Standalone Balance Sheet
    p12 = next(p for p in content.pages if p.page_number == 12)
    assert p12.page_type == "balance_sheet"
    assert p12.geometry is not None
    assert p12.geometry["orientation"] == "portrait"
    assert len(p12.ruling_lines) >= 10
    assert len(p12.tables) >= 1

    main_tbl_p12 = max(p12.tables, key=lambda t: t["num_rows"])
    assert main_tbl_p12["num_rows"] == 43
    assert main_tbl_p12["num_cols"] in (4, 5)

    # 4. Page 13: Statement of Profit and Loss
    p13 = next(p for p in content.pages if p.page_number == 13)
    assert p13.page_type == "profit_and_loss"
    assert len(p13.tables) >= 1
    main_tbl_p13 = max(p13.tables, key=lambda t: t["num_rows"])
    assert main_tbl_p13["num_rows"] == 26
    assert main_tbl_p13["num_cols"] in (4, 5)

    # 5. Page 16: Notes to Accounts
    p16 = next(p for p in content.pages if p.page_number == 16)
    assert p16.page_type in ("notes_to_accounts", "body")


def test_startup_sha_legal_contract_ground_truth(api_service: PipelineAPIService) -> None:
    """Validate Stage 2 pipeline on Startup India SHA legal benchmark."""
    doc_id = "doc_b94e6b7d7915f5ef"
    content = api_service.get_extracted_content(doc_id)

    assert content.document_id == doc_id
    assert len(content.pages) >= 13

    # Page 1: Agreement
    p1 = next(p for p in content.pages if p.page_number == 1)
    assert p1.page_type in ("legal_agreement", "title_page", "body")

    # Page 8: Signature Page
    p8 = next(p for p in content.pages if p.page_number == 8)
    assert p8.page_type == "signature_page"
    assert any(
        r["region_type"] == "signature" for r in p8.layout_regions
    ) or "signature" in p8.page_type

    # Page 12: Exhibit D capitalization schedule
    p12 = next(p for p in content.pages if p.page_number == 12)
    assert p12.page_type in ("annexure_schedule", "table_dense", "body")


def test_api_layout_and_plan_endpoints(client: TestClient) -> None:
    """Validate HTTP API endpoints for /layout and /plan on both benchmarks."""
    for doc_id, p_num in [("doc_0e13ec139c01cccf", 12), ("doc_b94e6b7d7915f5ef", 8)]:
        # Layout endpoint
        res_layout = client.get(f"/api/v1/documents/{doc_id}/pages/{p_num}/layout")
        assert res_layout.status_code == 200
        l_data = res_layout.json()
        assert l_data["document_id"] == doc_id
        assert l_data["page_number"] == p_num
        assert "geometry" in l_data
        assert "regions" in l_data
        assert "ruling_lines" in l_data
        assert isinstance(l_data["regions"], list)

        # Plan endpoint
        res_plan = client.get(f"/api/v1/documents/{doc_id}/pages/{p_num}/plan")
        assert res_plan.status_code == 200
        p_data = res_plan.json()
        assert p_data["document_id"] == doc_id
        assert p_data["page_number"] == p_num
        assert "operations" in p_data
        assert p_data["available_operations_count"] >= 1
        assert p_data["unavailable_operations_count"] >= 1
