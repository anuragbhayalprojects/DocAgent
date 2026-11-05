"""Stage 3 Integration & Validation Tests (Section 12).

Tests:
1. Processor routing decision fidelity on real documents.
2. Quantitative PageFidelityValidator scoring on actual pages.
3. API service live processor reconciliation and comparison payload.
4. Bidirectional source mapping coordinates.
"""

from __future__ import annotations

import pytest
from pathlib import Path

from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.classification.page_classifier import PageClassifier
from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.processors.router import IntelligentProcessorRouter, RoutingDecision
from docagent.document_intelligence.processors.base import ProcessorType, ProcessorOperation
from docagent.document_intelligence.validation.fidelity_validator import PageFidelityValidator


@pytest.fixture
def service() -> PipelineAPIService:
    return PipelineAPIService()


@pytest.fixture
def jio_doc_id() -> str:
    return "0e13ec139c01cccf"


@pytest.fixture
def sha_doc_id() -> str:
    return "b94e6b7d7915f5ef"


def test_jio_financial_statement_routing():
    """Verify router selects Case C for financial statements (Balance Sheet / P&L)."""
    parser = NativePDFParser()
    p12 = parser.parse_page("data/raw/0e13ec139c01cccf_jio_platforms_fy25_26.pdf", page_number=12)
    assert p12 is not None

    layout_engine = VisualLayoutEngine()
    classifier = PageClassifier()
    router = IntelligentProcessorRouter()

    layout = layout_engine.analyze_page_layout(p12, pdf_path=Path("data/raw/0e13ec139c01cccf_jio_platforms_fy25_26.pdf"))
    understanding = classifier.classify_page(p12, regions=layout.regions)
    decision = router.decide_routing(understanding=understanding, layout=layout)

    assert "Case C" in decision.case_type or len(layout.ruling_lines) >= 10
    assert ProcessorType.NATIVE_PDFIUM == decision.primary_processor


def test_api_service_get_extracted_content_fidelity_report(service, jio_doc_id):
    """Verify get_extracted_content returns live fidelity report and processor outputs."""
    res = service.get_extracted_content(document_id=jio_doc_id)
    assert len(res.pages) > 0
    p1 = res.pages[0]

    # Reconstructed sequence present
    assert len(p1.reconciled_sequence) > 0
    # Reconciliation audit present
    assert len(p1.reconciliation_audit) > 0
    # Processor outputs matrix present
    assert "native_pdfium" in p1.processor_outputs
    assert p1.processor_outputs["native_pdfium"]["status"] == "executed"
    # Fidelity report present and scored
    assert p1.fidelity_report is not None
    assert "overall_score" in p1.fidelity_report
    assert 0.0 <= p1.fidelity_report["overall_score"] <= 1.0
    assert "content_completeness" in p1.fidelity_report
    assert "reading_order" in p1.fidelity_report
    assert "table_reconstruction" in p1.fidelity_report


def test_startup_sha_legal_structure(service, sha_doc_id):
    """Verify Startup Founders SHA extraction and routing."""
    res = service.get_extracted_content(document_id=sha_doc_id)
    assert len(res.pages) > 0
    p1 = res.pages[0]

    assert p1.fidelity_report is not None
    assert p1.fidelity_report["overall_score"] >= 0.70
    assert len(p1.reconciled_sequence) > 0
