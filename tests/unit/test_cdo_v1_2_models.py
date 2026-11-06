"""Unit tests for CDO v1.2 Core Models, Deep Immutability, Table Geometry, and Snapshots."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from docagent.document_intelligence.canonical_document.models import (
    CDO_PROCESSING_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOEntity,
    CDOFigure,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDORelationship,
    CDOSourceEvidence,
    CDOTable,
    CDOTableCell,
    CellState,
    ClauseElement,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DomainAnnotation,
    EntityMention,
    EntityType,
    EvidenceFragment,
    FrozenDict,
    HeadingElement,
    InconsistencyReport,
    NormalizedValue,
    RelationType,
    ValidationStatus,
    ValueType,
    VerificationStatus,
    WordBox,
)
from docagent.document_intelligence.extraction.models import BoundingBox, FigureType


def make_valid_cdo_v1_2() -> CanonicalDocumentObject:
    """Construct a complete, valid CDO v1.2 instance spanning Layers A-D."""
    identity = DocumentIdentity(
        document_id="doc_test_100",
        original_filename="sample_financial.pdf",
        content_hash="b" * 64,
        mime_type="application/pdf",
        detected_format="pdf",
        file_size_bytes=4096,
        ingested_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
    )
    metadata = DocumentMetadata(
        title="Quarterly Earnings Report",
        document_type="financial.quarterly_report",
        domain="financial",
        jurisdiction="US",
        issuing_entity="Acme Global",
    )

    wb1 = WordBox(text="Total", bbox=BoundingBox(l=50.0, b=100.0, r=90.0, t=115.0), confidence=0.99)
    wb2 = WordBox(text="Revenue", bbox=BoundingBox(l=95.0, b=100.0, r=150.0, t=115.0), confidence=0.98)
    frag1 = EvidenceFragment(
        evidence_id="doc_test_100#p1_frag_0001",
        page_number=1,
        raw_text="Total Revenue",
        bbox=BoundingBox(l=50.0, b=100.0, r=150.0, t=115.0),
        word_boxes=(wb1, wb2),
        extraction_method="native_pdf",
        processor_name="pypdfium2",
        processor_version="4.30.0",
        confidence=0.99,
    )
    frag2 = EvidenceFragment(
        evidence_id="doc_test_100#p1_frag_0002",
        page_number=1,
        raw_text="$5,000,000",
        bbox=BoundingBox(l=200.0, b=100.0, r=280.0, t=115.0),
        word_boxes=(),
        extraction_method="native_pdf",
        processor_name="pypdfium2",
        processor_version="4.30.0",
        confidence=0.99,
    )
    evidence = CDOSourceEvidence(fragments=(frag1, frag2))

    c00 = CDOTableCell(
        cell_id="c_0_0",
        row_index=0,
        col_index=0,
        raw_text="Line Item",
        state=CellState.POPULATED,
        is_header=True,
    )
    c01 = CDOTableCell(
        cell_id="c_0_1",
        row_index=0,
        col_index=1,
        raw_text="Amount",
        state=CellState.POPULATED,
        is_header=True,
    )
    c10 = CDOTableCell(
        cell_id="c_1_0",
        row_index=1,
        col_index=0,
        raw_text="Total Revenue",
        state=CellState.POPULATED,
        evidence_refs=("doc_test_100#p1_frag_0001",),
    )
    c11 = CDOTableCell(
        cell_id="c_1_1",
        row_index=1,
        col_index=1,
        raw_text="$5,000,000",
        state=CellState.POPULATED,
        evidence_refs=("doc_test_100#p1_frag_0002",),
    )
    tbl = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=BoundingBox(l=50.0, b=80.0, r=300.0, t=200.0),
        row_count=2,
        col_count=2,
        cells=(c00, c01, c10, c11),
        headers=("Line Item", "Amount"),
        evidence_ref="page:1#tbl_1",
    )
    page1 = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        evidence_ref="page:1",
    )
    sec1 = DocumentSection(
        section_id="sec_1",
        title="Financial Summary",
        level=1,
        page_range=(1, 1),
        evidence_ref="page:1#sec_1",
    )
    hdg1 = HeadingElement(
        heading_id="hdg_1",
        page_number=1,
        text="Financial Summary",
        level=1,
        bbox=BoundingBox(l=50.0, b=50.0, r=250.0, t=75.0),
        evidence_ref="page:1#hdg_1",
    )
    reconstruction = CDOReconstructedDocument(
        pages=(page1,),
        tables=(tbl,),
        sections=(sec1,),
        headings=(hdg1,),
        total_pages=1,
        total_tables=1,
    )

    nv1 = NormalizedValue(
        value_id="val_rev",
        value_type=ValueType.MONETARY,
        raw_text_snippet="$5,000,000",
        normalized_number=5000000.0,
        currency="USD",
        evidence_refs=("doc_test_100#p1_frag_0002",),
        status=VerificationStatus.EXTRACTED,
    )
    ent1 = CDOEntity(
        entity_id="ent_acme",
        name="Acme Global",
        entity_type=EntityType.COMPANY,
        mentions=(
            EntityMention(
                mention_id="mnt_1",
                page_number=1,
                bbox=BoundingBox(l=50.0, b=20.0, r=120.0, t=40.0),
                text="Acme Global",
                evidence_ref="page:1#ent_acme",
            ),
        ),
    )
    derived = CDODerivedData(
        values=(nv1,),
        entities=(ent1,),
    )

    annot1 = DomainAnnotation(
        annotation_id="ann_rev",
        domain="financial",
        annotation_type="revenue_metric",
        title="Total Revenue Reported",
        target_element_ids=("tbl_1",),
        evidence_refs=("doc_test_100#p1_frag_0001", "doc_test_100#p1_frag_0002"),
        payload=FrozenDict({"period": "Q1", "currency": "USD"}),
    )
    interpretation = CDOInterpretation(
        primary_domain="financial",
        document_type="quarterly_report",
        annotations=(annot1,),
    )

    return CanonicalDocumentObject(
        identity=identity,
        metadata=metadata,
        evidence=evidence,
        reconstruction=reconstruction,
        derived_data=derived,
        interpretation=interpretation,
    )


class TestCDOModelsLayers:
    """Validates structural layer definitions across Layers A-D."""

    def test_layer_a_models(self) -> None:
        wb = WordBox(text="Audit", bbox=BoundingBox(l=10, b=10, r=50, t=25), confidence=0.95)
        assert wb.text == "Audit"
        assert wb.confidence == 0.95

        frag = EvidenceFragment(
            evidence_id="frag_1",
            page_number=1,
            raw_text="Audit Report",
            bbox=BoundingBox(l=10, b=10, r=100, t=25),
            word_boxes=(wb,),
        )
        assert frag.evidence_id == "frag_1"
        assert len(frag.word_boxes) == 1

        evidence = CDOSourceEvidence(fragments=(frag,))
        assert evidence.get_fragment("frag_1") == frag
        assert evidence.get_fragment("nonexistent") is None

    def test_layer_b_models(self) -> None:
        cell = CDOTableCell(cell_id="c0", row_index=0, col_index=0, raw_text="Header", state=CellState.POPULATED)
        assert cell.is_header is False
        assert cell.is_blank is False
        assert cell.text == "Header"

        tbl = CDOTable(
            table_id="tbl_test",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=1,
            col_count=1,
            cells=(cell,),
        )
        assert tbl.row_count == 1
        assert tbl.cells[0].cell_id == "c0"

    def test_layer_c_models(self) -> None:
        nv = NormalizedValue(
            value_id="val_1",
            value_type=ValueType.PERCENTAGE,
            raw_text_snippet="25%",
            normalized_number=25.0,
            status=VerificationStatus.CALCULATED,
        )
        assert nv.normalized_value == 25.0
        assert nv.result_classification.value == "calculated"

        ent = CDOEntity(
            entity_id="ent_1",
            name="Alpha Corp",
            entity_type=EntityType.COMPANY,
        )
        assert ent.entity_id == "ent_1"

        rel = CDORelationship(
            relationship_id="rel_1",
            source_entity_id="ent_1",
            target_entity_id="ent_2",
            relation_type=RelationType.SUBSIDIARY_OF,
            evidence_ref="page:1#rel",
        )
        assert rel.relation_type == RelationType.SUBSIDIARY_OF

    def test_layer_d_models(self) -> None:
        ann = DomainAnnotation(
            annotation_id="ann_1",
            domain="legal",
            annotation_type="jurisdiction_clause",
            title="Governing Law",
            payload=FrozenDict({"governing_law": "Delaware"}),
        )
        assert ann.domain == "legal"
        assert ann.payload["governing_law"] == "Delaware"

        incon = InconsistencyReport(
            inconsistency_id="inc_1",
            domain="financial",
            description="Balance sheet totals mismatch",
            severity="CRITICAL",
        )
        assert incon.severity == "CRITICAL"


class TestDeepImmutability:
    """Verifies strict deep immutability guarantees across CDO v1.2."""

    def test_top_level_setattr_forbidden(self) -> None:
        cdo = make_valid_cdo_v1_2()
        with pytest.raises(ValidationError):
            cdo.schema_version = "2.0.0"  # type: ignore[misc]

    def test_nested_model_setattr_forbidden(self) -> None:
        cdo = make_valid_cdo_v1_2()
        with pytest.raises(ValidationError):
            cdo.evidence.fragments[0].raw_text = "Mutated"  # type: ignore[misc]
        with pytest.raises(ValidationError):
            cdo.reconstruction.tables[0].cells[0].raw_text = "Mutated"  # type: ignore[misc]
        with pytest.raises(ValidationError):
            cdo.derived_data.values[0].normalized_number = 999.0  # type: ignore[misc]

    def test_tuple_collections_mutation_forbidden(self) -> None:
        cdo = make_valid_cdo_v1_2()
        with pytest.raises(AttributeError):
            cdo.evidence.fragments.append(None)  # type: ignore[attr-defined]
        with pytest.raises(TypeError):
            cdo.reconstruction.tables[0].cells[0] = None  # type: ignore[index]
        with pytest.raises(AttributeError):
            cdo.derived_data.values.pop()  # type: ignore[attr-defined]

    def test_frozen_dict_mutation_forbidden(self) -> None:
        fd = FrozenDict({"a": 1, "b": [1, 2, {"c": 3}]})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd["a"] = 10
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            del fd["a"]
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.pop("a")
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.clear()
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.update({"x": 9})

        # Nested dictionaries inside FrozenDict are recursively frozen
        nested_dict = fd["b"][2]
        assert isinstance(nested_dict, FrozenDict)
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            nested_dict["c"] = 99

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            WordBox(text="Word", bbox=BoundingBox(l=0, b=0, r=1, t=1), injected_field="malicious")  # type: ignore[call-arg]


class TestTableCellStateSemantics:
    """Verifies all 5 table CellState enum values and properties."""

    def test_cell_states(self) -> None:
        states = [
            (CellState.BLANK_CONFIRMED, "", True),
            (CellState.POPULATED, "Value", False),
            (CellState.UNKNOWN, "Possible", False),
            (CellState.UNMAPPED, "", False),
            (CellState.EXTRACTION_FAILED, "", False),
        ]
        for idx, (state, text, is_blank_expected) in enumerate(states):
            cell = CDOTableCell(
                cell_id=f"c_{idx}",
                row_index=0,
                col_index=idx,
                raw_text=text,
                state=state,
            )
            assert cell.state == state
            assert cell.is_blank is is_blank_expected


class TestTableGridGeometryValidation:
    """Verifies the 5 deterministic rules of CDOTable.validate_grid_geometry()."""

    def test_valid_grid_passes(self) -> None:
        c00 = CDOTableCell(cell_id="c00", row_index=0, col_index=0, raw_text="A", state=CellState.POPULATED)
        c01 = CDOTableCell(cell_id="c01", row_index=0, col_index=1, raw_text="B", state=CellState.POPULATED)
        c10 = CDOTableCell(cell_id="c10", row_index=1, col_index=0, raw_text="C", state=CellState.POPULATED)
        c11 = CDOTableCell(cell_id="c11", row_index=1, col_index=1, raw_text="D", state=CellState.POPULATED)
        tbl = CDOTable(
            table_id="tbl_ok",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=2,
            col_count=2,
            cells=(c00, c01, c10, c11),
        )
        errors = tbl.validate_grid_geometry()
        assert errors == []

    def test_rule_1_negative_indices_rejected(self) -> None:
        # Negative row index should be caught by Field(ge=0) in CDOTableCell
        with pytest.raises(ValidationError):
            CDOTableCell(cell_id="c_bad", row_index=-1, col_index=0, raw_text="", state=CellState.BLANK_CONFIRMED)

    def test_rule_2_non_positive_spans_rejected(self) -> None:
        with pytest.raises(ValidationError):
            CDOTableCell(cell_id="c_bad", row_index=0, col_index=0, row_span=0, raw_text="", state=CellState.BLANK_CONFIRMED)

    def test_rule_3_cells_exceeding_declared_dimensions(self) -> None:
        cell = CDOTableCell(
            cell_id="c_out",
            row_index=1,
            col_index=1,
            row_span=2,  # 1 + 2 = 3 > row_count of 2
            raw_text="Over",
            state=CellState.POPULATED,
        )
        tbl = CDOTable(
            table_id="tbl_exceed",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=2,
            col_count=2,
            cells=(cell,),
        )
        errors = tbl.validate_grid_geometry()
        assert len(errors) > 0
        assert any("row span extends beyond grid" in err for err in errors)

    def test_rule_4_overlapping_colliding_cells(self) -> None:
        c1 = CDOTableCell(cell_id="c1", row_index=0, col_index=0, row_span=2, raw_text="Spanning", state=CellState.POPULATED)
        c2 = CDOTableCell(cell_id="c2", row_index=1, col_index=0, raw_text="Collision", state=CellState.POPULATED)
        c3 = CDOTableCell(cell_id="c3", row_index=0, col_index=1, raw_text="Col1", state=CellState.POPULATED)
        c4 = CDOTableCell(cell_id="c4", row_index=1, col_index=1, raw_text="Col2", state=CellState.POPULATED)
        tbl = CDOTable(
            table_id="tbl_coll",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=2,
            col_count=2,
            cells=(c1, c2, c3, c4),
        )
        errors = tbl.validate_grid_geometry()
        assert len(errors) > 0
        assert any("collision" in err.lower() for err in errors)

    def test_rule_5_unaccounted_holes_in_grid(self) -> None:
        c00 = CDOTableCell(cell_id="c00", row_index=0, col_index=0, raw_text="A", state=CellState.POPULATED)
        c11 = CDOTableCell(cell_id="c11", row_index=1, col_index=1, raw_text="D", state=CellState.POPULATED)
        tbl = CDOTable(
            table_id="tbl_holes",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=2,
            col_count=2,
            cells=(c00, c11),  # Missing (0, 1) and (1, 0)
        )
        errors = tbl.validate_grid_geometry()
        assert len(errors) > 0
        assert any("Unaccounted grid position" in err for err in errors)

    def test_cell_state_text_consistency(self) -> None:
        # BLANK_CONFIRMED with text fails
        c_bad_blank = CDOTableCell(cell_id="cb", row_index=0, col_index=0, raw_text="Not Blank", state=CellState.BLANK_CONFIRMED)
        tbl1 = CDOTable(
            table_id="tbl_bad_b",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=1,
            col_count=1,
            cells=(c_bad_blank,),
        )
        errors1 = tbl1.validate_grid_geometry()
        assert len(errors1) > 0
        assert any("marked BLANK_CONFIRMED but contains non-empty text" in err for err in errors1)

        # POPULATED with empty text fails
        c_bad_pop = CDOTableCell(cell_id="cp", row_index=0, col_index=0, raw_text="   ", state=CellState.POPULATED)
        tbl2 = CDOTable(
            table_id="tbl_bad_p",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=1,
            col_count=1,
            cells=(c_bad_pop,),
        )
        errors2 = tbl2.validate_grid_geometry()
        assert len(errors2) > 0
        assert any("marked POPULATED but contains empty text" in err for err in errors2)


class TestSnapshotAndHashMechanism:
    """Verifies content hashing and revision snapshotting."""

    def test_deterministic_content_hash(self) -> None:
        cdo1 = make_valid_cdo_v1_2()
        hash1 = cdo1.compute_content_hash()
        assert isinstance(hash1, str)
        assert len(hash1) == 64

        # Re-hashing the same instance gives the identical hash
        assert cdo1.compute_content_hash() == hash1

    def test_content_hash_changes_with_mutation(self) -> None:
        cdo1 = make_valid_cdo_v1_2()
        hash1 = cdo1.compute_content_hash()

        # Update metadata title
        cdo2 = cdo1.model_copy(update={"metadata": cdo1.metadata.model_copy(update={"title": "Different Title"})})
        hash2 = cdo2.compute_content_hash()
        assert hash1 != hash2

    def test_create_snapshot_lifecycle(self) -> None:
        cdo1 = make_valid_cdo_v1_2()
        assert cdo1.revision_number == 1
        assert cdo1.parent_cdo_hash is None
        hash1 = cdo1.compute_content_hash()

        # Create revision 2
        new_annot = DomainAnnotation(
            annotation_id="ann_2",
            domain="compliance",
            annotation_type="sox_review",
            title="SOX Section 404 Completed",
        )
        new_interp = cdo1.interpretation.model_copy(
            update={"annotations": cdo1.interpretation.annotations + (new_annot,)}
        )

        cdo2 = cdo1.create_snapshot(
            interpretation=new_interp,
            processing_history_entry={"step": "compliance_tagging", "agent": "auditor_agent"},
        )

        assert cdo2.revision_number == 2
        assert cdo2.parent_cdo_hash == hash1
        assert len(cdo2.interpretation.annotations) == 2
        assert len(cdo2.processing_history) == 1
        assert cdo2.processing_history[0]["step"] == "compliance_tagging"

        # Verify parent cdo1 remained untouched
        assert cdo1.revision_number == 1
        assert len(cdo1.interpretation.annotations) == 1


class TestSerializationRoundtrip:
    """Verifies serialization to JSON and deserialization back into CDO v1.2."""

    def test_json_roundtrip(self) -> None:
        cdo = make_valid_cdo_v1_2()
        json_str = cdo.model_dump_json(indent=2)
        assert isinstance(json_str, str)

        loaded = CanonicalDocumentObject.model_validate_json(json_str)
        assert loaded.identity.document_id == cdo.identity.document_id
        assert loaded.schema_version == CDO_SCHEMA_VERSION
        assert len(loaded.evidence.fragments) == len(cdo.evidence.fragments)
        assert len(loaded.reconstruction.tables) == len(cdo.reconstruction.tables)
        assert loaded.compute_content_hash() == cdo.compute_content_hash()
