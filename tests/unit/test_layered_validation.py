"""Unit Tests for Layered Document Validation Engine (Phase 2C)."""

from datetime import UTC, datetime

from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOEntity,
    CDOFigure,
    CDOPage,
    CDORelationship,
    CDOTable,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DocumentStructure,
    EntityMention,
    EntityType,
    ExtractedValue,
    HeadingElement,
    RelationType,
    ValueType,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionMethod,
    FigureType,
    TableCell,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.validation.models import (
    ValidationStatus,
)
from docagent.document_intelligence.validation.validator import LayeredDocumentValidator


def create_minimal_valid_cdo() -> CanonicalDocumentObject:
    """Helper creating a minimal valid CDO."""
    valid_bbox = BoundingBox(l=50.0, b=50.0, r=200.0, t=150.0)

    identity = DocumentIdentity(
        document_id="doc_valid_1",
        original_filename="sample.pdf",
        content_hash="a" * 64,
        mime_type="application/pdf",
        detected_format="pdf",
        file_size_bytes=1000,
        ingested_at=datetime.now(UTC),
    )

    primary_label = ClassificationLabel(
        taxonomy_id="general.other_unknown",
        domain="general",
        document_type="other_unknown",
    )

    page = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        provenance=ExtractionMethod.NATIVE_PDF,
        evidence_ref="page:1",
    )

    entity = CDOEntity(
        entity_id="ent_valid_1",
        name="Valid Corp",
        entity_type=EntityType.COMPANY,
        mentions=[
            EntityMention(
                mention_id="mnt_1",
                page_number=1,
                bbox=valid_bbox,
                text="Valid Corp",
                evidence_ref="page:1#text:0",
            )
        ],
    )

    val = ExtractedValue(
        value_id="val_1",
        raw_text="2024-03-31",
        normalized_value="2024-03-31",
        value_type=ValueType.DATE,
        evidence_ref="page:1#date",
    )

    table = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=valid_bbox,
        row_count=2,
        col_count=2,
        cells=[
            TableCell(cell_id="c_0_0", row_index=0, col_index=0, text="H1"),
            TableCell(cell_id="c_0_1", row_index=0, col_index=1, text="H2"),
            TableCell(cell_id="c_1_0", row_index=1, col_index=0, text="D1"),
            TableCell(cell_id="c_1_1", row_index=1, col_index=1, text="D2"),
        ],
        evidence_ref="page:1#tbl_1",
    )

    return CanonicalDocumentObject(
        identity=identity,
        metadata=DocumentMetadata(),
        classification=DocumentClassification(primary_label=primary_label),
        pages=[page],
        structure=DocumentStructure(),
        tables=[table],
        figures=[],
        entities=[entity],
        relationships=[],
        values=[val],
    )


def test_validator_on_valid_cdo() -> None:
    """Verify validator passes clean CDO with VALID status and zero issues."""
    cdo = create_minimal_valid_cdo()
    validator = LayeredDocumentValidator()
    report = validator.validate(cdo)

    assert report.overall_status == ValidationStatus.VALID
    assert report.is_valid is True
    assert report.failed_checks == 0
    assert report.warning_checks == 0
    assert len(report.issues) == 0


def test_validator_catches_inverted_coordinates() -> None:
    """Verify validator flags inverted bounding boxes (r < l or t < b)."""
    cdo = create_minimal_valid_cdo()
    # Invert entity mention coordinates: left=200, right=50
    inverted_bbox = BoundingBox(l=200.0, b=50.0, r=50.0, t=150.0)
    bad_mention = EntityMention(
        mention_id="mnt_bad",
        page_number=1,
        bbox=inverted_bbox,
        text="Bad Bbox Corp",
        evidence_ref="page:1#bad",
    )
    bad_entity = CDOEntity(
        entity_id="ent_bad",
        name="Bad Corp",
        mentions=[bad_mention],
    )
    cdo_bad = cdo.model_copy(update={"entities": [bad_entity]})

    validator = LayeredDocumentValidator()
    report = validator.validate(cdo_bad)

    assert report.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_INVERTED_COORDINATES" for i in report.issues)


def test_validator_catches_page_out_of_bounds() -> None:
    """Verify validator flags evidence references pointing to non-existent pages."""
    cdo = create_minimal_valid_cdo()
    # Mention on page 99 when document only has page 1
    bad_mention = EntityMention(
        mention_id="mnt_oob",
        page_number=99,
        bbox=BoundingBox(l=10, b=10, r=50, t=50),
        text="Ghost Corp",
        evidence_ref="page:99#ghost",
    )
    bad_entity = CDOEntity(entity_id="ent_ghost", name="Ghost Corp", mentions=[bad_mention])
    cdo_bad = cdo.model_copy(update={"entities": [bad_entity]})

    validator = LayeredDocumentValidator()
    report = validator.validate(cdo_bad)

    assert report.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_PAGE_OUT_OF_BOUNDS" for i in report.issues)


def test_validator_catches_dangling_relationships() -> None:
    """Verify validator catches relationships referencing missing entity IDs."""
    cdo = create_minimal_valid_cdo()
    # Relationship referencing ent_missing
    dangling_rel = CDORelationship(
        relationship_id="rel_dangling",
        source_entity_id="ent_valid_1",
        target_entity_id="ent_non_existent_xyz",
        relation_type=RelationType.OWNS,
        evidence_ref="page:1#rel",
    )
    cdo_bad = cdo.model_copy(update={"relationships": [dangling_rel]})

    validator = LayeredDocumentValidator()
    report = validator.validate(cdo_bad)

    assert report.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_RELATION_MISSING_TARGET" for i in report.issues)


def test_validator_catches_cell_out_of_table_grid() -> None:
    """Verify validator catches cell coordinates that exceed table row/column dimensions."""
    cdo = create_minimal_valid_cdo()
    # Table has row_count=2, col_count=2, but cell is at row=5
    bad_cell = TableCell(cell_id="c_5_0", row_index=5, col_index=0, text="Overflow")
    bad_table = CDOTable(
        table_id="tbl_overflow",
        page_number=1,
        bbox=BoundingBox(l=10, b=10, r=50, t=50),
        row_count=2,
        col_count=2,
        cells=[bad_cell],
        evidence_ref="page:1#tbl",
    )
    cdo_bad = cdo.model_copy(update={"tables": [bad_table]})

    validator = LayeredDocumentValidator()
    report = validator.validate(cdo_bad)

    assert report.overall_status == ValidationStatus.INVALID
    assert any(i.code == "ERR_CELL_COORDINATES_OUT_OF_BOUNDS" for i in report.issues)


def test_validator_catches_inverted_coordinates_in_tables_figures_and_headings() -> None:
    """Verify validator catches inverted bounding boxes across tables, figures, and headings."""
    cdo = create_minimal_valid_cdo()
    validator = LayeredDocumentValidator()

    # 1. Inverted Table BBox (r < l)
    bad_table = CDOTable(
        table_id="tbl_inv",
        page_number=1,
        bbox=BoundingBox(l=100, b=50, r=40, t=150),  # r < l
        row_count=1,
        col_count=1,
        cells=[],
        evidence_ref="page:1#tbl_inv",
    )
    report_tbl = validator.validate(cdo.model_copy(update={"tables": [bad_table]}))
    assert report_tbl.overall_status == ValidationStatus.INVALID
    assert any(
        i.code == "ERR_INVERTED_COORDINATES" and i.field_name == "tbl_inv"
        for i in report_tbl.issues
    )

    # 2. Inverted Figure BBox (t < b)
    bad_fig = CDOFigure(
        figure_id="fig_inv",
        page_number=1,
        bbox=BoundingBox(l=50, b=200, r=150, t=100),  # t < b
        figure_type=FigureType.CHART,
    )
    report_fig = validator.validate(cdo.model_copy(update={"figures": [bad_fig]}))
    assert report_fig.overall_status == ValidationStatus.INVALID
    assert any(
        i.code == "ERR_INVERTED_COORDINATES" and i.field_name == "fig_inv"
        for i in report_fig.issues
    )

    # 3. Inverted Heading BBox (r < l)
    bad_hdg = HeadingElement(
        heading_id="hdg_inv",
        page_number=1,
        text="Sample Inverted Heading",
        level=1,
        bbox=BoundingBox(l=200, b=50, r=50, t=70),  # r < l
        evidence_ref="page:1#hdg_inv",
    )
    bad_struct = cdo.structure.model_copy(update={"headings": [bad_hdg]})
    report_hdg = validator.validate(cdo.model_copy(update={"structure": bad_struct}))
    assert report_hdg.overall_status == ValidationStatus.INVALID
    assert any(
        i.code == "ERR_INVERTED_COORDINATES" and i.field_name == "hdg_inv"
        for i in report_hdg.issues
    )

    # 4. Invalid Section Page Range (start > end)
    bad_sec = DocumentSection(
        section_id="sec_inv_range",
        title="Invalid Section",
        level=1,
        page_range=(5, 2),  # start > end
        block_ids=[],
        parent_section_id=None,
        subsections=[],
        evidence_ref="page:5#sec",
    )
    bad_struct_sec = cdo.structure.model_copy(update={"sections": [bad_sec]})
    report_sec = validator.validate(cdo.model_copy(update={"structure": bad_struct_sec}))
    assert report_sec.overall_status == ValidationStatus.INVALID
    assert any(
        i.code == "ERR_INVALID_SECTION_PAGE_RANGE" and i.field_name == "sec_inv_range"
        for i in report_sec.issues
    )
