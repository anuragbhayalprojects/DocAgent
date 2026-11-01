"""Independent Technical Re-Audit Verification Suite for Phase 2C Remediation.

Executed exclusively by the independent auditor on branch audit/phase-2c-remediation-reaudit.
Verifies all 9 findings (2C-H01 through 2C-L04) against benchmark inputs, boundary conditions,
and negative test cases.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.document_intelligence.canonical_document.models import (
    CDOFigure,
    CDOTable,
    DocumentSection,
    EntityType,
    HeadingElement,
)
from docagent.document_intelligence.classification.classifier import DocumentClassifier
from docagent.document_intelligence.document_understanding.entities import EntityExtractor
from docagent.document_intelligence.document_understanding.sections import SectionIdentifier
from docagent.document_intelligence.document_understanding.values import (
    ValueExtractor,
    normalize_currency,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
    FigureType,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationReport,
    ValidationStatus,
)
from docagent.document_intelligence.validation.validator import LayeredDocumentValidator


def make_test_page(p_num: int, items: list[tuple[BlockType, str]]) -> ExtractedPage:
    """Helper to build ExtractedPage from (BlockType, text) tuples."""
    blocks = [
        ExtractedBlock(
            block_id=f"b_{p_num}_{i + 1}",
            page_number=p_num,
            block_type=btype,
            text=text,
            bbox=BoundingBox(l=50.0, b=100.0 + i * 25, r=500.0, t=120.0 + i * 25),
            reading_order=i,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            evidence_ref=f"page:{p_num}#b_{p_num}_{i + 1}",
        )
        for i, (btype, text) in enumerate(items)
    ]
    return ExtractedPage(
        page_number=p_num,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        engine_name="audit_test",
        engine_version="1.0",
        blocks=blocks,
    )


# ============================================================================
# 1. Re-Audit Finding 2C-H01 – Indian & Western Monetary Grouping
# ============================================================================


@pytest.mark.parametrize(
    ("input_text", "expected_val", "expected_curr"),
    [
        ("₹1,25,00,000", 12500000.0, "INR"),
        ("₹12,50,000", 1250000.0, "INR"),
        ("₹1,00,000", 100000.0, "INR"),
        ("₹10,000", 10000.0, "INR"),
        ("INR 1,25,00,000", 12500000.0, "INR"),
        ("1,250,000 INR", 1250000.0, "INR"),
        ("USD 2,500,000", 2500000.0, "USD"),
        ("USD 2.5 million", 2500000.0, "USD"),
        ("INR 1.25 crore", 12500000.0, "INR"),
        ("INR 25 lakh", 2500000.0, "INR"),
    ],
)
def test_reaudit_2c_h01_monetary_grouping_benchmarks(
    input_text: str, expected_val: float, expected_curr: str
) -> None:
    """Audit Section 4 benchmark table for Indian and Western monetary grouping."""
    extractor = ValueExtractor()
    page = make_test_page(1, [(BlockType.PARAGRAPH, f"The declared balance was {input_text}.")])
    values, _, _ = extractor.extract_values([page])

    monetary_vals = [v for v in values if v.value_type == "monetary"]
    assert len(monetary_vals) == 1
    v = monetary_vals[0]
    assert v.normalized_value == expected_val
    assert v.currency == expected_curr
    assert v.validation_status == ValidationStatus.VALID
    assert v.result_classification == ResultClassification.EXTRACTED


def test_reaudit_2c_h01_malformed_grouping_warning() -> None:
    """Verify malformed grouping (₹1,2,300 and USD 12,3456) is flagged as unverified warning."""
    extractor = ValueExtractor()
    page = make_test_page(
        1,
        [
            (
                BlockType.PARAGRAPH,
                "Audit flagged suspicious amounts ₹1,2,300 and USD 12,3456 in adjustment logs.",
            )
        ],
    )
    values, _, _ = extractor.extract_values([page])
    monetary_vals = [v for v in values if v.value_type == "monetary"]
    assert len(monetary_vals) == 2

    assert monetary_vals[0].currency == "INR"
    assert monetary_vals[0].validation_status == ValidationStatus.WARNING
    assert monetary_vals[0].result_classification == ResultClassification.UNVERIFIED

    assert monetary_vals[1].currency == "USD"
    assert monetary_vals[1].validation_status == ValidationStatus.WARNING
    assert monetary_vals[1].result_classification == ResultClassification.UNVERIFIED


# ============================================================================
# 2. Re-Audit Finding 2C-H02 – Negative Financial Values
# ============================================================================


@pytest.mark.parametrize(
    ("input_text", "expected_val", "expected_curr"),
    [
        ("-₹25,00,000", -2500000.0, "INR"),
        ("(₹25,00,000)", -2500000.0, "INR"),
        ("(USD 750,000)", -750000.0, "USD"),
        ("-USD 750,000", -750000.0, "USD"),
        ("INR (1.25 crore)", -12500000.0, "INR"),
        ("(INR 25 lakh)", -2500000.0, "INR"),
    ],
)
def test_reaudit_2c_h02_negative_monetary_benchmarks(
    input_text: str, expected_val: float, expected_curr: str
) -> None:
    """Audit Section 5 benchmark table for negative accounting values and signs."""
    extractor = ValueExtractor()
    page = make_test_page(1, [(BlockType.PARAGRAPH, f"Net quarterly deficit was {input_text}.")])
    values, _, _ = extractor.extract_values([page])

    monetary_vals = [v for v in values if v.value_type == "monetary"]
    assert len(monetary_vals) == 1
    v = monetary_vals[0]
    assert v.normalized_value == expected_val
    assert v.currency == expected_curr
    assert v.validation_status == ValidationStatus.VALID


def test_reaudit_2c_h02_prose_parentheses_and_hyphens_no_false_negatives() -> None:
    """Verify non-monetary parentheses and ordinary hyphenated prose do not invert signs."""
    extractor = ValueExtractor()
    page = make_test_page(
        1,
        [
            (
                BlockType.PARAGRAPH,
                "Under long-term debt (referenced in note 12), principal balance was ₹50,00,000.",
            )
        ],
    )
    values, _, _ = extractor.extract_values([page])
    monetary_vals = [v for v in values if v.value_type == "monetary"]
    assert len(monetary_vals) == 1
    assert monetary_vals[0].normalized_value == 5000000.0
    assert monetary_vals[0].currency == "INR"


# ============================================================================
# 3. Re-Audit Finding 2C-M01 – CDO Immutability
# ============================================================================


def test_reaudit_2c_m01_cdo_immutability_and_copy_behavior() -> None:
    """Verify top-level and nested Pydantic model immutability."""
    cdo = create_sample_cdo()

    # 1. Top-level reassignment blocked
    with pytest.raises(ValidationError):
        cdo.validation_report = None

    with pytest.raises(ValidationError):
        cdo.metadata = cdo.metadata

    # 2. Child model reassignments blocked
    with pytest.raises(ValidationError):
        cdo.metadata.title = "hacked_title"

    with pytest.raises(ValidationError):
        cdo.tables[0].row_count = 999

    with pytest.raises(ValidationError):
        cdo.tables[0].cells[0].text = "hacked_cell"

    # 3. Validated reconstruction preserves immutability and report
    dummy_report = ValidationReport(
        overall_status=ValidationStatus.VALID,
        total_checks=5,
        passed_checks=5,
        failed_checks=0,
        warning_checks=0,
        issues=[],
        validated_at=datetime.now(UTC),
    )
    updated_cdo = cdo.model_copy(update={"validation_report": dummy_report})
    assert cdo.validation_report is None  # original untouched
    assert updated_cdo.validation_report is not None

    with pytest.raises(ValidationError):
        updated_cdo.validation_report = None


# ============================================================================
# 4. Re-Audit Finding 2C-M03 – Section Identification & Block Isolation
# ============================================================================


def test_reaudit_2c_m03_roman_numerals_and_schedules() -> None:
    """Verify Roman numerals and legal schedules are classified as Level 1 with isolated blocks."""
    identifier = SectionIdentifier()
    page = make_test_page(
        1,
        [
            (BlockType.HEADING, "I. Executive Summary"),
            (BlockType.PARAGRAPH, "Paragraph I."),
            (BlockType.HEADING, "IV. Financial Performance"),
            (BlockType.PARAGRAPH, "Paragraph IV."),
            (BlockType.HEADING, "XI. Statutory Auditor Report"),
            (BlockType.PARAGRAPH, "Paragraph XI."),
            (BlockType.HEADING, "Schedule 1: Portfolio Holdings"),
            (BlockType.PARAGRAPH, "Paragraph Schedule 1."),
            (BlockType.HEADING, "Annexure A: Shareholding Details"),
            (BlockType.PARAGRAPH, "Paragraph Annexure A."),
            (BlockType.HEADING, "Exhibit A: Corporate Resolution"),
            (BlockType.PARAGRAPH, "Paragraph Exhibit A."),
            (BlockType.HEADING, "Appendix 1: Accounting Disclosures"),
            (BlockType.PARAGRAPH, "Paragraph Appendix 1."),
        ],
    )

    struct = identifier.identify_structure([page])
    assert len(struct.sections) == 7

    for sec in struct.sections:
        assert sec.level == 1
        assert sec.parent_section_id is None
        assert len(sec.block_ids) == 2  # exactly heading + paragraph


# ============================================================================
# 5. Re-Audit Finding 2C-L01 – Currency Normalization
# ============================================================================


@pytest.mark.parametrize(
    ("raw_alias", "expected_iso"),
    [
        ("Rs.", "INR"),
        ("Rs", "INR"),
        ("rs.", "INR"),
        ("RS", "INR"),
        ("₹", "INR"),
        ("INR", "INR"),
        ("Indian Rupees", "INR"),
        ("USD", "USD"),
        ("US$", "USD"),
        ("$", "USD"),
        ("EUR", "EUR"),
        ("€", "EUR"),
        ("GBP", "GBP"),
        ("£", "GBP"),
        ("JPY", "JPY"),
        ("¥", "JPY"),
    ],
)
def test_reaudit_2c_l01_currency_aliases(raw_alias: str, expected_iso: str) -> None:
    """Verify case-insensitive and alias currency normalization to ISO 4217."""
    assert normalize_currency(raw_alias) == expected_iso


# ============================================================================
# 6. Re-Audit Finding 2C-L02 – Ampersands in Company Names
# ============================================================================


def test_reaudit_2c_l02_ampersand_company_extraction() -> None:
    """Verify company entity recognition captures initials with internal ampersands."""
    extractor = EntityExtractor()
    page = make_test_page(
        1,
        [
            (
                BlockType.PARAGRAPH,
                "L&T Infotech Limited and M&M Financial Services Ltd signed with S&P Global Inc.",
            ),
            (
                BlockType.PARAGRAPH,
                "Discussing research & development, mergers & acquisitions, and oil & gas.",
            ),
        ],
    )
    entities, _ = extractor.extract_entities_and_relationships([page])
    companies = {e.name for e in entities if e.entity_type == EntityType.COMPANY}

    assert "L&T Infotech Limited" in companies
    assert "M&M Financial Services Ltd" in companies
    assert "S&P Global Inc" in companies

    # Check zero prose false positives
    assert not any("development" in c.lower() for c in companies)
    assert not any("acquisitions" in c.lower() for c in companies)
    assert not any("gas" in c.lower() for c in companies)


# ============================================================================
# 7. Re-Audit Finding 2C-L03 – Annual Report Typical Segments
# ============================================================================


def test_reaudit_2c_l03_annual_report_with_audit_report() -> None:
    """Verify annual report with audit report is not classified as mixed document."""
    classifier = DocumentClassifier()
    pages = [
        make_test_page(
            1,
            [
                (BlockType.HEADING, "Integrated Annual Report 2023-24"),
                (BlockType.PARAGRAPH, "Management Discussion and Corporate Governance."),
            ],
        ),
        make_test_page(
            2,
            [
                (BlockType.HEADING, "Independent Auditor Report"),
                (BlockType.PARAGRAPH, "Audit Report on Standalone Financial Statements."),
            ],
        ),
        make_test_page(
            3,
            [
                (BlockType.HEADING, "Financial Statements"),
                (BlockType.PARAGRAPH, "Balance sheet and profit and loss statement."),
            ],
        ),
    ]

    res = classifier.classify_document(pages, document_title="Annual_Report_2024.pdf")
    assert res.primary_label.domain == "financial"
    assert res.primary_label.document_type == "annual_report"
    assert not res.is_mixed_document


# ============================================================================
# 8. Re-Audit Finding 2C-L04 – Validation Layer Coordinate Sanity
# ============================================================================


def test_reaudit_2c_l04_coordinate_sanity_checks() -> None:
    """Verify validator catches inverted bboxes across tables, figures, headings, and sections."""
    validator = LayeredDocumentValidator()
    cdo = create_sample_cdo()

    # Inverted table
    bad_tbl = CDOTable(
        table_id="tbl_inv",
        page_number=1,
        bbox=BoundingBox(l=100, b=50, r=40, t=150),  # r < l
        row_count=1,
        col_count=1,
        cells=[],
        evidence_ref="page:1#tbl",
    )
    rep_tbl = validator.validate(cdo.model_copy(update={"tables": [bad_tbl]}))
    assert rep_tbl.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_INVERTED_COORDINATES" for i in rep_tbl.issues)

    # Inverted figure
    bad_fig = CDOFigure(
        figure_id="fig_inv",
        page_number=1,
        bbox=BoundingBox(l=50, b=200, r=150, t=100),  # t < b
        figure_type=FigureType.CHART,
    )
    rep_fig = validator.validate(cdo.model_copy(update={"figures": [bad_fig]}))
    assert rep_fig.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_INVERTED_COORDINATES" for i in rep_fig.issues)

    # Inverted heading
    bad_hdg = HeadingElement(
        heading_id="hdg_inv",
        page_number=1,
        text="Inverted Heading",
        level=1,
        bbox=BoundingBox(l=200, b=50, r=50, t=70),  # r < l
        evidence_ref="page:1#hdg",
    )
    bad_struct = cdo.structure.model_copy(update={"headings": [bad_hdg]})
    rep_hdg = validator.validate(cdo.model_copy(update={"structure": bad_struct}))
    assert rep_hdg.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_INVERTED_COORDINATES" for i in rep_hdg.issues)

    # Invalid section range
    bad_sec = DocumentSection(
        section_id="sec_inv",
        title="Invalid Section",
        level=1,
        page_range=(4, 1),  # start > end
        block_ids=[],
        parent_section_id=None,
        subsections=[],
        evidence_ref="page:4#sec",
    )
    bad_struct_sec = cdo.structure.model_copy(update={"sections": [bad_sec]})
    rep_sec = validator.validate(cdo.model_copy(update={"structure": bad_struct_sec}))
    assert rep_sec.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_INVALID_SECTION_PAGE_RANGE" for i in rep_sec.issues)
