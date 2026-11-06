"""Unit tests for CDO v1.1 -> v1.2 Migration Adapter and SQLite Persistence Integration."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from docagent.document_intelligence.canonical_document.migration import (
    CDOMigrationAdapter,
    IncompatibleSchemaDowngradeError,
)
from docagent.document_intelligence.canonical_document.models import (
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOEntity,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    CDOTable,
    CDOTableCell,
    CellState,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DomainAnnotation,
    ExtractedDate,
    ExtractedValue,
    FrozenDict,
    InconsistencyReport,
    NormalizedValue,
    PeriodInfo,
    ValidationStatus,
    ValueType,
    VerificationStatus,
)
from docagent.document_intelligence.extraction.models import BoundingBox, ExtractionMethod, TableCell
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def make_legacy_v1_1_dict() -> dict[str, Any]:
    """Create a dictionary conforming to legacy CDO v1.1.0 schema."""
    return {
        "identity": {
            "document_id": "doc_legacy_101",
            "original_filename": "legacy_filing.pdf",
            "content_hash": "c" * 64,
            "mime_type": "application/pdf",
            "detected_format": "pdf",
            "file_size_bytes": 8192,
            "ingested_at": "2026-01-01T10:00:00+00:00",
            "schema_version": "1.1.0",
        },
        "metadata": {
            "title": "Legacy Financial Report FY24",
            "document_type": "financial.annual_report",
            "domain": "financial",
            "jurisdiction": "US",
            "issuing_entity": "Legacy Holdings Corp",
            "relevant_dates": [
                {
                    "date_type": "filing_date",
                    "raw_text": "2024-03-31",
                    "iso_date": "2024-03-31",
                    "evidence_ref": "page:1#date",
                }
            ],
            "reporting_period": {
                "period_type": "fiscal_year",
                "fiscal_year": "2024",
                "raw_text": "FY 2024",
            },
        },
        "classification": {
            "primary_label": {
                "taxonomy_id": "financial.annual_report",
                "domain": "financial",
                "document_type": "annual_report",
                "confidence": 0.95,
            },
            "page_classifications": {},
            "segment_classifications": [],
        },
        "pages": [
            {
                "page_number": 1,
                "width_pts": 612.0,
                "height_pts": 792.0,
                "reading_order_blocks": ["b_1", "b_2"],
                "evidence_ref": "page:1",
            }
        ],
        "tables": [
            {
                "table_id": "tbl_legacy_01",
                "page_number": 1,
                "bbox": {"l": 50.0, "b": 100.0, "r": 500.0, "t": 400.0},
                "row_count": 2,
                "col_count": 2,
                "headers": ["Account", "Balance"],
                "cells": [
                    {
                        "cell_id": "c00",
                        "row_index": 0,
                        "col_index": 0,
                        "text": "Cash",
                        "is_header": False,
                        "is_blank": False,
                    },
                    {
                        "cell_id": "c01",
                        "row_index": 0,
                        "col_index": 1,
                        "text": "$1,000,000",
                        "is_header": False,
                        "is_blank": False,
                    },
                    {
                        "cell_id": "c10",
                        "row_index": 1,
                        "col_index": 0,
                        "text": "Notes",
                        "is_header": False,
                        "is_blank": False,
                    },
                    {
                        "cell_id": "c11",
                        "row_index": 1,
                        "col_index": 1,
                        "text": "",
                        "is_header": False,
                        "is_blank": True,
                    },
                ],
                "evidence_ref": "page:1#tbl_legacy_01",
            }
        ],
        "figures": [],
        "structure": {
            "sections": [
                {
                    "section_id": "sec_leg_1",
                    "title": "Assets",
                    "level": 1,
                    "page_range": [1, 1],
                    "evidence_ref": "page:1#sec_leg_1",
                }
            ],
            "headings": [],
            "clauses": [],
        },
        "entities": [],
        "relationships": [],
        "values": [
            {
                "value_id": "val_cash",
                "raw_text": "$1,000,000",
                "normalized_value": 1000000.0,
                "value_type": "monetary",
                "currency": "USD",
                "evidence_ref": "page:1#tbl_legacy_01",
                "result_classification": "extracted",
            }
        ],
    }


class TestCDOUpMigration:
    """Verifies loss-free up-conversion from CDO v1.1.0 to v1.2.0."""

    def test_migrate_dict_to_v1_2(self) -> None:
        data = make_legacy_v1_1_dict()
        migrated = CDOMigrationAdapter.migrate_dict_to_v1_2(data)

        # Core metadata & structure
        assert migrated["schema_version"] == CDO_SCHEMA_VERSION
        assert "evidence" in migrated
        assert "reconstruction" in migrated
        assert "derived_data" in migrated
        assert "interpretation" in migrated

        # Layer A: Source Evidence
        evidence = migrated["evidence"]
        assert len(evidence["fragments"]) > 0
        for frag in evidence["fragments"]:
            assert frag["extraction_method"] == "legacy_synthetic"
            assert "missing_legacy_provenance" in frag["uncertainty_flags"]
            assert frag["processor_name"] == "cdo_migration_adapter"

        # Layer B: Table & Cell States
        tables = migrated["reconstruction"]["tables"]
        assert len(tables) == 1
        tbl = tables[0]
        assert tbl["table_id"] == "tbl_legacy_01"
        assert len(tbl["cells"]) == 4

        cells_by_id = {c["cell_id"]: c for c in tbl["cells"]}
        assert cells_by_id["c00"]["state"] == CellState.POPULATED.value
        assert cells_by_id["c01"]["state"] == CellState.POPULATED.value
        assert cells_by_id["c10"]["state"] == CellState.POPULATED.value
        assert cells_by_id["c11"]["state"] == CellState.BLANK_CONFIRMED.value

        # Layer C: Values
        values = migrated["derived_data"]["values"]
        assert len(values) == 1
        assert values[0]["normalized_number"] == 1000000.0
        assert values[0]["status"] == VerificationStatus.EXTRACTED.value

        # Layer D: Interpretation
        interp = migrated["interpretation"]
        assert interp["primary_domain"] == "financial"
        assert interp["document_type"] == "financial.annual_report"

        # Metadata archive
        assert migrated["metadata"]["legacy_payload_archive"] is not None
        assert "pages" in migrated["metadata"]["legacy_payload_archive"]

    def test_cdo_model_validator_auto_migrates(self) -> None:
        data = make_legacy_v1_1_dict()
        # Direct instantiation with v1.1 dictionary automatically runs _migrate_legacy_input
        cdo = CanonicalDocumentObject.model_validate(data)
        assert isinstance(cdo, CanonicalDocumentObject)
        assert cdo.schema_version == CDO_SCHEMA_VERSION
        assert len(cdo.evidence.fragments) > 0
        assert len(cdo.tables) == 1
        assert cdo.tables[0].cells[3].state == CellState.BLANK_CONFIRMED


class TestCDODownMigration:
    """Verifies strict and asymmetric downgrade behavior to CDO v1.1.0."""

    def test_lossless_downgrade_succeeds(self) -> None:
        # Build clean v1.2 CDO without Layer D annotations or inconsistencies
        identity = DocumentIdentity(
            document_id="doc_down_clean",
            original_filename="clean.pdf",
            content_hash="d" * 64,
        )
        metadata = DocumentMetadata(title="Clean Report")
        evidence = CDOSourceEvidence(fragments=())
        cell = CDOTableCell(cell_id="c0", row_index=0, col_index=0, raw_text="Val", state=CellState.POPULATED)
        tbl = CDOTable(
            table_id="tbl_clean",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=1,
            col_count=1,
            cells=(cell,),
        )
        reconstruction = CDOReconstructedDocument(
            pages=(CDOPage(page_number=1, width_pts=612.0, height_pts=792.0),),
            tables=(tbl,),
            total_pages=1,
            total_tables=1,
        )
        derived = CDODerivedData(values=(), entities=(), relationships=())
        interpretation = CDOInterpretation(annotations=(), inconsistencies=())

        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=evidence,
            reconstruction=reconstruction,
            derived_data=derived,
            interpretation=interpretation,
        )

        res = CDOMigrationAdapter.downgrade_v1_2_to_v1_1(cdo)
        assert isinstance(res, dict)
        assert res["identity"]["schema_version"] == "1.1.0"
        assert len(res["tables"]) == 1

    def test_downgrade_fails_on_domain_annotations(self) -> None:
        identity = DocumentIdentity(document_id="doc_ann", original_filename="a.pdf", content_hash="e" * 64)
        metadata = DocumentMetadata()
        reconstruction = CDOReconstructedDocument()
        derived = CDODerivedData()
        ann = DomainAnnotation(
            annotation_id="ann_test",
            domain="legal",
            annotation_type="clause",
        )
        interpretation = CDOInterpretation(annotations=(ann,))

        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=CDOSourceEvidence(),
            reconstruction=reconstruction,
            derived_data=derived,
            interpretation=interpretation,
        )

        with pytest.raises(IncompatibleSchemaDowngradeError, match="domain annotations"):
            CDOMigrationAdapter.downgrade_v1_2_to_v1_1(cdo)

    def test_downgrade_fails_on_inconsistencies(self) -> None:
        identity = DocumentIdentity(document_id="doc_inc", original_filename="a.pdf", content_hash="f" * 64)
        metadata = DocumentMetadata()
        reconstruction = CDOReconstructedDocument()
        derived = CDODerivedData()
        incon = InconsistencyReport(
            inconsistency_id="inc_test",
            domain="compliance",
            description="Sanctions violation risk",
        )
        interpretation = CDOInterpretation(inconsistencies=(incon,))

        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=CDOSourceEvidence(),
            reconstruction=reconstruction,
            derived_data=derived,
            interpretation=interpretation,
        )

        with pytest.raises(IncompatibleSchemaDowngradeError, match="inconsistency reports"):
            CDOMigrationAdapter.downgrade_v1_2_to_v1_1(cdo)

    def test_downgrade_fails_on_unmapped_cell_state(self) -> None:
        identity = DocumentIdentity(document_id="doc_cell_fail", original_filename="a.pdf", content_hash="g" * 64)
        metadata = DocumentMetadata()
        cell = CDOTableCell(cell_id="c_unmap", row_index=0, col_index=0, raw_text="", state=CellState.UNMAPPED)
        tbl = CDOTable(
            table_id="tbl_unmap",
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=10, t=10),
            row_count=1,
            col_count=1,
            cells=(cell,),
        )
        reconstruction = CDOReconstructedDocument(tables=(tbl,))
        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=CDOSourceEvidence(),
            reconstruction=reconstruction,
            derived_data=CDODerivedData(),
            interpretation=CDOInterpretation(),
        )

        with pytest.raises(IncompatibleSchemaDowngradeError, match="cannot be represented losslessly"):
            CDOMigrationAdapter.downgrade_v1_2_to_v1_1(cdo)


class TestPersistenceIntegration:
    """Verifies SQLite repository save and load behavior for native v1.2 and legacy artifacts."""

    def test_save_and_load_native_v1_2_cdo(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test_cdo_repo.db"
        artifact_path = tmp_path / "artifacts" / "doc_persisted.json"
        repo = SQLiteTaskRepository(str(db_path))

        # First insert a DocumentRecord so foreign key matches
        from docagent.document_intelligence.ingestion.models import DocumentRecord
        doc_rec = DocumentRecord(
            document_id="doc_persisted_01",
            file_hash="h" * 64,
            original_filename="persisted.pdf",
            file_size_bytes=2048,
            mime_type="application/pdf",
            detected_format="pdf",
            storage_path=str(tmp_path / "persisted.pdf"),
        )
        repo.save_document(doc_rec)

        identity = DocumentIdentity(
            document_id="doc_persisted_01",
            original_filename="persisted.pdf",
            content_hash="h" * 64,
        )
        metadata = DocumentMetadata(title="Persisted Native Document")
        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=CDOSourceEvidence(),
            reconstruction=CDOReconstructedDocument(),
            derived_data=CDODerivedData(),
            interpretation=CDOInterpretation(),
        )

        # Save artifact
        saved_rec = repo.save_cdo_artifact(cdo, str(artifact_path))
        assert Path(saved_rec.artifact_path).exists()

        # Load artifact
        loaded_cdo = repo.load_cdo_artifact("doc_persisted_01")
        assert loaded_cdo is not None
        assert loaded_cdo.document_id == "doc_persisted_01"
        assert loaded_cdo.metadata.title == "Persisted Native Document"
        assert loaded_cdo.schema_version == CDO_SCHEMA_VERSION

    def test_load_legacy_v1_1_artifact_auto_migrates(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test_legacy_repo.db"
        legacy_artifact_path = tmp_path / "artifacts" / "doc_legacy_persisted.json"
        legacy_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        repo = SQLiteTaskRepository(str(db_path))

        from docagent.document_intelligence.ingestion.models import DocumentRecord
        from docagent.persistence.repository import CanonicalDocumentRecord
        doc_rec = DocumentRecord(
            document_id="doc_legacy_101",
            file_hash="c" * 64,
            original_filename="legacy_filing.pdf",
            file_size_bytes=8192,
            mime_type="application/pdf",
            detected_format="pdf",
            storage_path=str(tmp_path / "legacy_filing.pdf"),
        )
        repo.save_document(doc_rec)

        # Write legacy JSON payload directly to disk
        legacy_payload = make_legacy_v1_1_dict()
        legacy_artifact_path.write_text(json.dumps(legacy_payload, indent=2), encoding="utf-8")

        # Create canonical_documents record pointing to legacy artifact
        cdo_rec = CanonicalDocumentRecord(
            cdo_id="cdo_leg_1",
            document_id="doc_legacy_101",
            file_hash="c" * 64,
            schema_version="1.1.0",
            status="success",
            domain="financial",
            document_type="annual_report",
            subtype=None,
            page_count=1,
            section_count=1,
            entity_count=0,
            value_count=1,
            artifact_path=str(legacy_artifact_path),
        )
        repo.save_canonical_document(cdo_rec)

        # Loading artifact should auto-detect "1.1.0" and upgrade to v1.2.0
        loaded_cdo = repo.load_cdo_artifact("doc_legacy_101")
        assert loaded_cdo is not None
        assert loaded_cdo.document_id == "doc_legacy_101"
        assert loaded_cdo.schema_version == CDO_SCHEMA_VERSION
        assert len(loaded_cdo.evidence.fragments) > 0
        assert len(loaded_cdo.tables) == 1
        assert loaded_cdo.tables[0].cells[0].state == CellState.POPULATED
        assert loaded_cdo.tables[0].cells[3].state == CellState.BLANK_CONFIRMED
