"""Unit Tests for Canonical Document Object (CDO) Models (Phase 2C)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from docagent.document_intelligence.canonical_document.models import (
    CDO_PROCESSING_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDOEntity,
    CDOFigure,
    CDOPage,
    CDORelationship,
    CDOTable,
    ClassificationLabel,
    ClauseElement,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DocumentStructure,
    EntityMention,
    EntityType,
    ExtractedDate,
    ExtractedValue,
    HeadingElement,
    PeriodInfo,
    RelationType,
    ValueType,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionMethod,
    ExtractionStatus,
    FigureType,
    TableCell,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.validation.models import (
    ResultClassification,
)


def create_sample_cdo() -> CanonicalDocumentObject:
    """Helper creating a fully populated sample CDO."""
    bbox = BoundingBox(l=50.0, b=100.0, r=550.0, t=700.0)

    identity = DocumentIdentity(
        document_id="doc_test_123",
        original_filename="annual_filing_2024.pdf",
        content_hash="abc123def4567890" * 4,
        mime_type="application/pdf",
        detected_format="pdf",
        file_size_bytes=102400,
        ingested_at=datetime.now(UTC),
        storage_ref="data/raw/annual_filing_2024.pdf",
    )

    primary_label = ClassificationLabel(
        taxonomy_id="financial.annual_report",
        domain="financial",
        document_type="annual_report",
        subtype="integrated_report",
        confidence=0.95,
        evidence_ref="page:1#text",
        method="deterministic_rule",
    )

    classification = DocumentClassification(
        primary_label=primary_label,
        secondary_labels=[],
        page_classifications={1: [primary_label]},
        segment_classifications=[],
        is_mixed_document=False,
    )

    metadata = DocumentMetadata(
        title="Acme Corp Integrated Annual Report 2024",
        document_type="financial.annual_report",
        domain="financial",
        relevant_dates=[
            ExtractedDate(date_type="filing_date", raw_text="31 March 2024", iso_date="2024-03-31")
        ],
        reporting_period=PeriodInfo(
            fiscal_year="FY24", start_date="2023-04-01", end_date="2024-03-31"
        ),
        currency="USD",
        language="en",
        confidence=0.95,
    )

    page1 = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        provenance=ExtractionMethod.NATIVE_PDF,
        status="success",
        reading_order_blocks=["blk_1_1", "blk_1_2"],
        classification=[primary_label],
        sections=["sec_1"],
        evidence_ref="page:1",
    )

    structure = DocumentStructure(
        sections=[
            DocumentSection(
                section_id="sec_1",
                title="Management Discussion",
                level=1,
                page_range=(1, 1),
                block_ids=["blk_1_1"],
                evidence_ref="page:1#text:0",
            )
        ],
        headings=[
            HeadingElement(
                heading_id="hdg_1",
                page_number=1,
                text="Management Discussion",
                level=1,
                bbox=bbox,
                evidence_ref="page:1#hdg_1",
            )
        ],
        clauses=[
            ClauseElement(
                clause_id="cls_1",
                page_number=1,
                clause_number="1.1",
                title="Definitions",
                text="Section 1.1 Definitions",
                bbox=bbox,
                evidence_ref="page:1#cls_1",
            )
        ],
        paragraphs_count=5,
    )

    table = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=bbox,
        row_count=2,
        col_count=2,
        headers=["Year", "Revenue"],
        cells=[
            TableCell(cell_id="c_0_0", row_index=0, col_index=0, text="Year", is_header=True),
            TableCell(cell_id="c_0_1", row_index=0, col_index=1, text="Revenue", is_header=True),
            TableCell(cell_id="c_1_0", row_index=1, col_index=0, text="2024"),
            TableCell(cell_id="c_1_1", row_index=1, col_index=1, text="$5,000,000"),
        ],
        evidence_ref="page:1#table:tbl_1",
    )

    figure = CDOFigure(
        figure_id="fig_1",
        page_number=1,
        figure_type=FigureType.IMAGE,
        bbox=bbox,
        artifact_path="data/artifacts/figures/ab/sample.png",
        content_hash="hash123",
    )

    entity1 = CDOEntity(
        entity_id="ent_1",
        name="Acme Corp Ltd",
        entity_type=EntityType.COMPANY,
        mentions=[
            EntityMention(
                mention_id="mnt_1",
                page_number=1,
                bbox=bbox,
                text="Acme Corp Ltd",
                evidence_ref="page:1#blk_1_1",
            )
        ],
        aliases=["Acme Corp"],
        result_classification=ResultClassification.EXTRACTED,
    )

    entity2 = CDOEntity(
        entity_id="ent_2",
        name="Beta Holdings LLC",
        entity_type=EntityType.COMPANY,
        mentions=[
            EntityMention(
                mention_id="mnt_2",
                page_number=1,
                bbox=bbox,
                text="Beta Holdings LLC",
                evidence_ref="page:1#blk_1_1",
            )
        ],
        aliases=["Beta Holdings"],
        result_classification=ResultClassification.EXTRACTED,
    )

    relationship = CDORelationship(
        relationship_id="rel_1",
        source_entity_id="ent_1",
        target_entity_id="ent_2",
        relation_type=RelationType.SUBSIDIARY_OF,
        evidence_ref="page:1#blk_1_1",
        confidence=0.90,
        result_classification=ResultClassification.EXTRACTED,
    )

    val = ExtractedValue(
        value_id="val_1",
        raw_text="$5,000,000",
        normalized_value=5000000.0,
        value_type=ValueType.MONETARY,
        currency="USD",
        unit="currency",
        evidence_ref="page:1#blk_1_2",
        confidence=0.98,
        result_classification=ResultClassification.EXTRACTED,
    )

    return CanonicalDocumentObject(
        identity=identity,
        metadata=metadata,
        classification=classification,
        pages=[page1],
        structure=structure,
        tables=[table],
        figures=[figure],
        entities=[entity1, entity2],
        relationships=[relationship],
        values=[val],
    )


def test_cdo_schema_and_properties() -> None:
    """Verify CDO basic properties, schema versioning, and structure."""
    cdo = create_sample_cdo()

    assert cdo.document_id == "doc_test_123"
    assert cdo.total_pages == 1
    assert cdo.identity.schema_version == CDO_SCHEMA_VERSION
    assert cdo.identity.processing_version == CDO_PROCESSING_VERSION
    assert cdo.identity.overall_status == ExtractionStatus.SUCCESS
    assert cdo.metadata.domain == "financial"
    assert len(cdo.entities) == 2
    assert len(cdo.relationships) == 1
    assert len(cdo.values) == 1
    assert len(cdo.tables) == 1
    assert len(cdo.figures) == 1


def test_cdo_json_serialization_roundtrip() -> None:
    """Verify lossless serialization to JSON and full deserialization back to model."""
    cdo = create_sample_cdo()

    json_str = cdo.model_dump_json(indent=2)
    assert "doc_test_123" in json_str
    assert "Acme Corp Ltd" in json_str
    assert "$5,000,000" in json_str

    deserialized = CanonicalDocumentObject.model_validate_json(json_str)
    assert deserialized.document_id == cdo.document_id
    assert deserialized.metadata.title == cdo.metadata.title
    assert deserialized.classification.primary_label.taxonomy_id == "financial.annual_report"
    assert len(deserialized.pages) == 1
    assert deserialized.pages[0].width_pts == 612.0
    assert len(deserialized.entities) == 2
    assert deserialized.entities[0].name == "Acme Corp Ltd"
    assert deserialized.entities[0].result_classification == ResultClassification.EXTRACTED
    assert deserialized.relationships[0].relation_type == RelationType.SUBSIDIARY_OF
    assert deserialized.values[0].normalized_value == 5000000.0


def test_result_classification_semantics() -> None:
    """Verify explicit ResultClassification enum values and semantics."""
    assert ResultClassification.EXTRACTED.value == "extracted"
    assert ResultClassification.CALCULATED.value == "calculated"
    assert ResultClassification.INFERRED.value == "inferred"
    assert ResultClassification.CORRECTED.value == "corrected"
    assert ResultClassification.UNVERIFIED.value == "unverified"


def test_cdo_validation_rejections() -> None:
    """Verify Pydantic enforces required fields and non-negative constraints."""
    # Negative page number
    with pytest.raises(ValidationError):
        CDOPage(
            page_number=0,  # ge=1
            width_pts=612.0,
            height_pts=792.0,
            rotation=0,
            modality=DocumentModality.DIGITAL,
            provenance=ExtractionMethod.NATIVE_PDF,
            evidence_ref="page:0",
        )

    # Inverted confidence bounds
    with pytest.raises(ValidationError):
        ClassificationLabel(
            taxonomy_id="financial.annual_report",
            domain="financial",
            document_type="annual_report",
            confidence=1.5,  # le=1.0
        )


def test_cdo_immutability_and_immutable_copy() -> None:
    """Verify CanonicalDocumentObject is strictly immutable and enforces copy updates."""
    cdo = create_sample_cdo()

    # Direct mutation of top-level attribute must raise ValidationError
    with pytest.raises(ValidationError):
        cdo.validation_report = None

    # Direct mutation of metadata must raise ValidationError
    with pytest.raises(ValidationError):
        cdo.metadata = cdo.metadata

    # Immutably update via model_copy
    from docagent.document_intelligence.validation.models import ValidationReport, ValidationStatus

    dummy_report = ValidationReport(
        overall_status=ValidationStatus.VALID,
        total_checks=10,
        passed_checks=10,
        failed_checks=0,
        warning_checks=0,
        issues=[],
        validated_at=datetime.now(UTC),
    )

    updated_cdo = cdo.model_copy(update={"validation_report": dummy_report})

    assert cdo.validation_report is None  # original remains unchanged
    assert updated_cdo.validation_report is not None
    assert updated_cdo.validation_report.overall_status == ValidationStatus.VALID

    # Updated CDO is also frozen
    with pytest.raises(ValidationError):
        updated_cdo.validation_report = None
