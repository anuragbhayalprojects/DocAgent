"""Unit Tests for Document Classification Engine (Phase 2C)."""

from docagent.document_intelligence.classification.classifier import (
    DEFAULT_UNKNOWN_LABEL,
    DocumentClassifier,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
)
from docagent.document_intelligence.identification.models import DocumentModality


def make_page(page_num: int, text_lines: list[str]) -> ExtractedPage:
    """Helper to build a mock ExtractedPage with text blocks."""
    blocks = [
        ExtractedBlock(
            block_id=f"blk_p{page_num}_{i + 1}",
            page_number=page_num,
            block_type=BlockType.PARAGRAPH,
            text=line,
            bbox=BoundingBox(l=50.0, b=100.0 + (i * 20.0), r=550.0, t=115.0 + (i * 20.0)),
            reading_order=i,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            evidence_ref=f"page:{page_num}#text:{i}",
        )
        for i, line in enumerate(text_lines)
    ]
    return ExtractedPage(
        page_number=page_num,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        engine_name="mock_test",
        engine_version="1.0",
        blocks=blocks,
    )


def test_classify_annual_report() -> None:
    """Verify high-confidence classification of an annual report."""
    classifier = DocumentClassifier()
    pages = [
        make_page(
            1,
            [
                "Integrated Annual Report 2023-24",
                "Management Discussion and Analysis",
                "Corporate Governance Report",
            ],
        ),
        make_page(2, ["Financial statements, notes to accounts, and balance sheet."]),
    ]

    res = classifier.classify_document(pages, document_title="Acme_Annual_Report_2024.pdf")
    assert res.primary_label.domain == "financial"
    assert res.primary_label.document_type == "annual_report"
    assert res.primary_label.confidence >= 0.60
    assert not res.is_mixed_document


def test_classify_annual_report_with_audit_report_not_mixed() -> None:
    """Verify an annual report containing audit report segments is not falsely flagged mixed."""
    classifier = DocumentClassifier()
    pages = [
        make_page(
            1,
            [
                "Integrated Annual Report 2023-24",
                "Management Discussion and Analysis",
                "Corporate Governance Report",
            ],
        ),
        make_page(
            2,
            [
                "Independent Auditor's Report to the Members of Acme Corp",
                "Audit Report on the Standalone Financial Statements",
                "Basis for Opinion and Key Audit Matters",
            ],
        ),
        make_page(
            3,
            [
                "Balance Sheet as at 31 March 2024",
                "Profit and Loss Statement for the year ended 31 March 2024",
                "Notes to Accounts and Financial Statements",
            ],
        ),
    ]

    res = classifier.classify_document(pages, document_title="Acme_Annual_Report_FY24.pdf")
    assert res.primary_label.domain == "financial"
    assert res.primary_label.document_type == "annual_report"
    # audit_report is in annual_report typical_segments; must not trigger mixed document
    assert not res.is_mixed_document


def test_classify_unknown_document() -> None:
    """Verify unclassified document defaults safely to general.other_unknown."""
    classifier = DocumentClassifier()
    pages = [
        make_page(
            1, ["Hello world, this is a random informal note with no formal corporate terms."]
        ),
    ]

    res = classifier.classify_document(pages, document_title="random_notes.txt")
    assert res.primary_label.domain == "general"
    assert res.primary_label.document_type == "other_unknown"
    assert res.primary_label.confidence == 0.0


def test_classify_multi_label() -> None:
    """Verify document containing prominent secondary elements receives secondary labels."""
    classifier = DocumentClassifier()
    pages = [
        make_page(
            1,
            [
                "Comprehensive Annual Report 2024",
                "Statutory Financial Statements and Standalone Balance Sheet",
                "Independent Auditors Report under CARO",
            ],
        ),
        make_page(2, ["Independent Auditors Report", "Basis for Opinion and Key Audit Matters"]),
    ]

    res = classifier.classify_document(pages, document_title="Annual_Report_With_Audit.pdf")
    assert res.primary_label.document_type == "annual_report"
    # Secondary label for audit report
    sec_types = [lbl.document_type for lbl in res.secondary_labels]
    assert "audit_report" in sec_types or "financial_statements" in sec_types


def test_classify_mixed_document_segments() -> None:
    """Verify segment detection partitions multi-document PDF into distinct segments."""
    classifier = DocumentClassifier()
    pages = [
        # Segment 1: Shareholders agreement
        make_page(
            1,
            [
                "Shareholders Agreement (SHA) between Promoters and Investors.",
                "Transfer restrictions and voting rights.",
            ],
        ),
        make_page(2, ["Tag along and drag along covenants under this Shareholders Agreement."]),
        # Segment 2: Financial statements
        make_page(
            3,
            [
                "Standalone Financial Statements and Balance Sheet.",
                "Profit and Loss account for the period ended March 2024.",
            ],
        ),
        make_page(4, ["Cash flow statement and notes to financial statements."]),
    ]

    res = classifier.classify_document(pages)
    assert res.is_mixed_document is True
    assert len(res.segment_classifications) >= 2
    assert res.segment_classifications[0].start_page == 1
    assert res.segment_classifications[0].end_page == 2
    assert res.segment_classifications[1].start_page == 3
    assert res.segment_classifications[1].end_page == 4


def test_empty_pages_classification() -> None:
    """Verify empty pages return default unknown classification without crashing."""
    classifier = DocumentClassifier()
    res = classifier.classify_document([])
    assert res.primary_label.taxonomy_id == DEFAULT_UNKNOWN_LABEL.taxonomy_id
    assert res.segment_classifications == []
    assert res.is_mixed_document is False
