"""Unit Tests for Document Structure, Entities, and Value Normalization (Phase 2C)."""

from docagent.document_intelligence.canonical_document.models import EntityType
from docagent.document_intelligence.document_understanding.entities import EntityExtractor
from docagent.document_intelligence.document_understanding.sections import SectionIdentifier
from docagent.document_intelligence.document_understanding.values import ValueExtractor
from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationStatus,
)


def build_page_with_blocks(
    page_num: int, blocks_spec: list[tuple[BlockType, str]]
) -> ExtractedPage:
    """Helper to build ExtractedPage from (BlockType, text) tuples."""
    blocks = [
        ExtractedBlock(
            block_id=f"b_{page_num}_{i}",
            page_number=page_num,
            block_type=btype,
            text=text,
            bbox=BoundingBox(l=50.0, b=100.0 + (i * 25.0), r=500.0, t=120.0 + (i * 25.0)),
            reading_order=i,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            evidence_ref=f"page:{page_num}#b_{i}",
        )
        for i, (btype, text) in enumerate(blocks_spec)
    ]
    return ExtractedPage(
        page_number=page_num,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        engine_name="unit_test",
        engine_version="1.0",
        blocks=blocks,
    )


def test_section_and_clause_identification() -> None:
    """Verify hierarchical sections, clauses, and headings are extracted."""
    identifier = SectionIdentifier()
    pages = [
        build_page_with_blocks(
            1,
            [
                (BlockType.HEADING, "1. Executive Summary"),
                (BlockType.PARAGRAPH, "This document summarizes operational performance."),
                (BlockType.HEADING, "Section 1.1 Definitions"),
                (BlockType.PARAGRAPH, "The terms used herein shall have the defined meanings."),
                (BlockType.LIST_ITEM, "- First priority covenant"),
                (BlockType.HEADING, "2. Governance and Compliance"),
                (BlockType.PARAGRAPH, "The board met quarterly."),
            ],
        )
    ]

    structure = identifier.identify_structure(pages)
    assert len(structure.sections) >= 2
    assert structure.sections[0].title == "1. Executive Summary"
    assert structure.sections[0].level == 1
    assert len(structure.clauses) == 1
    assert structure.clauses[0].clause_number == "1.1"
    assert structure.clauses[0].title == "Definitions"
    assert structure.paragraphs_count == 3
    assert structure.lists_count == 1


def test_entity_extraction_and_mentions() -> None:
    """Verify named entity recognition across companies, regulators, and persons."""
    extractor = EntityExtractor()
    pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "Acme Technologies Pvt Ltd entered into an agreement under SEBI regulations.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Mr. Arthur Dent, Managing Director of Acme Technologies Pvt Ltd, signed.",
                ),
            ],
        )
    ]

    entities, relationships = extractor.extract_entities_and_relationships(pages)

    entity_names = {e.name for e in entities}
    assert any("Acme Technologies" in n for n in entity_names)
    assert any("SEBI" in n or "Securities and Exchange Board" in n for n in entity_names)
    assert any("Arthur Dent" in n for n in entity_names)

    # Check mention grounding
    acme_ent = next(e for e in entities if "Acme Technologies" in e.name)
    assert len(acme_ent.mentions) >= 1
    assert acme_ent.mentions[0].page_number == 1
    assert acme_ent.mentions[0].evidence_ref.startswith("page:1")


def test_relationship_extraction_only_when_asserted() -> None:
    """Verify relationships are extracted ONLY when asserted, not from co-occurrence."""
    extractor = EntityExtractor()

    # Document 1: Two entities in same document with NO relationship asserted
    co_occur_pages = [
        build_page_with_blocks(
            1,
            [
                (BlockType.PARAGRAPH, "Global Horizon Corp operates in renewable energy."),
                (BlockType.PARAGRAPH, "Vertex Holdings LLC announced a new logistics facility."),
            ],
        )
    ]
    _, co_occur_rels = extractor.extract_entities_and_relationships(co_occur_pages)
    assert len(co_occur_rels) == 0, "Entities merely co-occurring must not generate relationships!"

    # Document 2: Explicit asserted relationship
    asserted_pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "Global Horizon Corp is a wholly owned subsidiary of Vertex Holdings LLC.",
                ),
            ],
        )
    ]
    ents, asserted_rels = extractor.extract_entities_and_relationships(asserted_pages)
    assert len(asserted_rels) == 1
    assert asserted_rels[0].relation_type == "subsidiary_of"


def test_value_extraction_and_normalization() -> None:
    """Verify extraction and normalization of currencies, percentages, dates, and periods."""
    extractor = ValueExtractor()
    pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "Total revenue for FY 2023-24 was USD 50 million, growing 18.5% YoY.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "The board meeting was on 15 March 2024 with a debt equity ratio of 1.2:1.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Net profit reached ₹25 crores compared to Rs. 18 crores in previous period.",
                ),
            ],
        )
    ]

    values, dates, period = extractor.extract_values(pages)

    # 1. Period
    assert period is not None
    assert period.fiscal_year is not None
    assert "FY 2023-24" in period.fiscal_year

    # 2. Monetary amounts
    monetary_vals = [v for v in values if v.value_type == "monetary"]
    assert len(monetary_vals) >= 2
    usd_val = next(v for v in monetary_vals if v.currency == "USD")
    assert usd_val.normalized_value == 50_000_000.0  # 50 million

    inr_val = next(v for v in monetary_vals if v.currency == "INR")
    assert inr_val.normalized_value == 250_000_000.0  # 25 crores = 25 * 10^7 = 250,000,000

    # 3. Percentages
    pct_vals = [v for v in values if v.value_type == "percentage"]
    assert len(pct_vals) >= 1
    assert pct_vals[0].normalized_value == 18.5

    # 4. Dates
    date_vals = [v for v in values if v.value_type == "date"]
    assert len(date_vals) >= 1
    assert date_vals[0].normalized_value == "2024-03-15"


def test_indian_comma_grouping_and_negative_monetary_extraction() -> None:
    """Verify Indian comma grouping, accounting parentheses, negatives, and trailing currencies."""
    extractor = ValueExtractor()
    pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "Total domestic revenue reached ₹1,25,00,000 while sales were ₹12,50,000.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Quarterly deficit was (USD 750,000) and tax deficit was (₹25,00,000).",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Net loss of INR (1.25 crore) recognized alongside -USD 500,000 writeoff.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Capital expenditure stood at 1,250,000 INR; outflow was (750,000) USD.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Normalized operating profit was Rs. 25 lakh for the audited period.",
                ),
            ],
        )
    ]

    values, _, _ = extractor.extract_values(pages)
    monetary = {v.raw_text: v for v in values if v.value_type == "monetary"}

    # 1. Indian comma grouping
    assert "₹1,25,00,000" in monetary
    assert monetary["₹1,25,00,000"].normalized_value == 12_500_000.0
    assert monetary["₹1,25,00,000"].currency == "INR"
    assert monetary["₹1,25,00,000"].validation_status == ValidationStatus.VALID

    assert "₹12,50,000" in monetary
    assert monetary["₹12,50,000"].normalized_value == 1_250_000.0
    assert monetary["₹12,50,000"].currency == "INR"

    # 2. Accounting parentheses (negative values)
    assert "(USD 750,000)" in monetary
    assert monetary["(USD 750,000)"].normalized_value == -750_000.0
    assert monetary["(USD 750,000)"].currency == "USD"

    assert "(₹25,00,000)" in monetary
    assert monetary["(₹25,00,000)"].normalized_value == -2_500_000.0
    assert monetary["(₹25,00,000)"].currency == "INR"

    assert "INR (1.25 crore)" in monetary
    assert monetary["INR (1.25 crore)"].normalized_value == -12_500_000.0
    assert monetary["INR (1.25 crore)"].currency == "INR"

    # 3. Leading minus sign
    assert "-USD 500,000" in monetary
    assert monetary["-USD 500,000"].normalized_value == -500_000.0
    assert monetary["-USD 500,000"].currency == "USD"

    # 4. Trailing currencies
    assert "1,250,000 INR" in monetary
    assert monetary["1,250,000 INR"].normalized_value == 1_250_000.0
    assert monetary["1,250,000 INR"].currency == "INR"

    assert "(750,000) USD" in monetary
    assert monetary["(750,000) USD"].normalized_value == -750_000.0
    assert monetary["(750,000) USD"].currency == "USD"

    # 5. Currency normalization for Rs.
    assert "Rs. 25 lakh" in monetary
    assert monetary["Rs. 25 lakh"].normalized_value == 2_500_000.0
    assert monetary["Rs. 25 lakh"].currency == "INR"


def test_malformed_comma_grouping_flagged_as_warning() -> None:
    """Verify malformed or ambiguous comma grouping is flagged as unverified warning."""
    extractor = ValueExtractor()
    pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "Irregular transaction amount ₹1,2,300 detected in audit ledger.",
                ),
            ],
        )
    ]

    values, _, _ = extractor.extract_values(pages)
    assert len(values) == 1
    val = values[0]
    assert val.raw_text == "₹1,2,300"
    assert val.currency == "INR"
    assert val.validation_status == ValidationStatus.WARNING
    assert val.result_classification == ResultClassification.UNVERIFIED
    assert val.confidence == 0.50


def test_company_entity_extraction_with_ampersands() -> None:
    """Verify company names with unspaced internal ampersands are extracted in full."""
    extractor = EntityExtractor()
    pages = [
        build_page_with_blocks(
            1,
            [
                (
                    BlockType.PARAGRAPH,
                    "L&T Infotech Limited joined with M&M Financial Services Ltd.",
                ),
                (
                    BlockType.PARAGRAPH,
                    "Ratings report was published by S&P Global Inc in New York.",
                ),
            ],
        )
    ]

    entities, _ = extractor.extract_entities_and_relationships(pages)
    company_names = {e.name for e in entities if e.entity_type == EntityType.COMPANY}

    assert "L&T Infotech Limited" in company_names
    assert "M&M Financial Services Ltd" in company_names
    assert "S&P Global Inc" in company_names


def test_section_identification_roman_numerals_and_schedules() -> None:
    """Verify multi-letter Roman numerals and legal schedules form distinct Level 1 sections."""
    identifier = SectionIdentifier()
    pages = [
        build_page_with_blocks(
            1,
            [
                (BlockType.HEADING, "IV. Financial Overview"),
                (BlockType.PARAGRAPH, "Overview paragraph describing operating metrics."),
                (BlockType.HEADING, "Schedule 1: Portfolio Breakdown"),
                (BlockType.PARAGRAPH, "Schedule line item details and disclosures."),
                (BlockType.HEADING, "Annexure A - Risk Management"),
                (BlockType.PARAGRAPH, "Detailed risk factors and hedging policies."),
            ],
        )
    ]

    structure = identifier.identify_structure(pages)
    sec_titles = [s.title for s in structure.sections]

    assert "IV. Financial Overview" in sec_titles
    assert "Schedule 1: Portfolio Breakdown" in sec_titles
    assert "Annexure A - Risk Management" in sec_titles

    # Verify all 3 are top-level Level 1 sections
    sec_map = {s.title: s for s in structure.sections}
    assert sec_map["IV. Financial Overview"].level == 1
    assert sec_map["Schedule 1: Portfolio Breakdown"].level == 1
    assert sec_map["Annexure A - Risk Management"].level == 1

    # Verify Schedule 1 did NOT get swallowed into IV. Financial Overview
    iv_sec = sec_map["IV. Financial Overview"]
    sched_sec = sec_map["Schedule 1: Portfolio Breakdown"]
    assert iv_sec.section_id != sched_sec.section_id
    assert sched_sec.parent_section_id is None
