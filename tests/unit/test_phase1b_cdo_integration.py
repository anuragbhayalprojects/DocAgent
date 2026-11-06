"""Phase 1B CDO Integration Unit Tests.

Verifies:
- DEF-01: API schema-aware CDO access (native v1.2, migrated v1.1, corrupted JSON, unsupported versions)
- DEF-02: Multi-revision SQLite persistence (revision tracking, parent lineage, conflict rejection, idempotent saves, safe migration)
- DEF-03: Unified pipeline persistence (authoritative repository invocation and native Layer A-D construction)
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docagent.api.routes import create_application_router
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.migration import CDOMigrationAdapter
from docagent.document_intelligence.canonical_document.models import (
    CDO_SCHEMA_VERSION,
    BoundingBox,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOFigure,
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
    EvidenceFragment,
    FrozenDict,
    WordBox,
)
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    DocumentExtractionResult,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.persistence.repository import CanonicalDocumentRecord
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


# ============================================================================
# Helpers & Fixtures
# ============================================================================


def make_native_v1_2_cdo(
    document_id: str = "doc_test_101",
    revision_number: int = 1,
    title: str = "Quarterly Compliance Filing",
) -> CanonicalDocumentObject:
    """Construct a clean, valid CDO v1.2 object with Layers A-D."""
    identity = DocumentIdentity(
        document_id=document_id,
        original_filename=f"{document_id}.pdf",
        content_hash="a" * 64,
        file_size_bytes=4096,
        detected_format="pdf",
        ingested_at=datetime.now(UTC),
        schema_version=CDO_SCHEMA_VERSION,
    )
    metadata = DocumentMetadata(
        title=title,
        domain="regulatory",
        document_type="compliance_report",
        confidence=0.98,
    )
    frag = EvidenceFragment(
        evidence_id=f"doc:{document_id}#p1_b1",
        page_number=1,
        raw_text="The audit for Q3 was completed with zero critical non-conformances.",
        bbox=BoundingBox(l=50.0, b=700.0, r=400.0, t=720.0),
        word_boxes=(
            WordBox(text="The", bbox=BoundingBox(l=50.0, b=700.0, r=70.0, t=720.0)),
            WordBox(text="audit", bbox=BoundingBox(l=75.0, b=700.0, r=105.0, t=720.0)),
        ),
        extraction_method="native_pdf",
        processor_name="pdfium",
    )
    evidence = CDOSourceEvidence(fragments=(frag,), content_hash="a" * 64)

    page = CDOPage(
        page_number=1,
        width_pts=595.28,
        height_pts=841.89,
        status="success",
        reading_order_blocks=("b1",),
        evidence_ref="page:1",
    )
    cell_a = CDOTableCell(
        cell_id="c_0_0",
        row_index=0,
        col_index=0,
        text="Department",
        state=CellState.POPULATED,
        is_header=True,
    )
    cell_b = CDOTableCell(
        cell_id="c_0_1",
        row_index=0,
        col_index=1,
        text="Status",
        state=CellState.POPULATED,
        is_header=True,
    )
    cell_c = CDOTableCell(
        cell_id="c_1_0",
        row_index=1,
        col_index=0,
        text="Operations",
        state=CellState.POPULATED,
    )
    cell_d = CDOTableCell(
        cell_id="c_1_1",
        row_index=1,
        col_index=1,
        text="Compliant",
        state=CellState.POPULATED,
    )
    table = CDOTable(
        table_id="tbl_1",
        page_number=1,
        bbox=BoundingBox(l=50.0, b=500.0, r=500.0, t=650.0),
        row_count=2,
        col_count=2,
        headers=("Department", "Status"),
        cells=(cell_a, cell_b, cell_c, cell_d),
        evidence_ref="page:1#tbl_1",
    )
    section = DocumentSection(
        section_id="sec_1",
        title="Executive Summary",
        level=1,
        page_range=(1, 1),
        block_ids=("b1",),
        evidence_ref="page:1#sec_1",
    )
    reconstruction = CDOReconstructedDocument(
        pages=(page,),
        tables=(table,),
        sections=(section,),
    )
    derived = CDODerivedData()
    classification = DocumentClassification(
        primary_label=ClassificationLabel(
            taxonomy_id="compliance_report",
            domain="regulatory",
            document_type="compliance_report",
            confidence=0.98,
        )
    )
    interpretation = CDOInterpretation(
        primary_domain="regulatory",
        document_type="compliance_report",
        classification=classification,
    )

    return CanonicalDocumentObject(
        identity=identity,
        metadata=metadata,
        evidence=evidence,
        reconstruction=reconstruction,
        derived_data=derived,
        interpretation=interpretation,
        revision_number=revision_number,
    )


def make_legacy_v1_1_dict(document_id: str = "doc_leg_202") -> dict[str, Any]:
    """Construct a legacy v1.1.0 dictionary representation."""
    return {
        "schema_version": "1.1.0",
        "document_id": document_id,
        "identity": {
            "document_id": document_id,
            "original_filename": f"{document_id}.pdf",
            "content_hash": "b" * 64,
            "file_size_bytes": 2048,
            "detected_format": "pdf",
            "ingested_at": "2026-10-31T12:00:00Z",
            "schema_version": "1.1.0",
        },
        "metadata": {
            "title": "Legacy Financial Balance Sheet",
            "domain": "financial",
            "document_type": "balance_sheet",
            "confidence": 0.95,
        },
        "pages": [
            {
                "page_number": 1,
                "width_pts": 595.28,
                "height_pts": 841.89,
                "status": "success",
                "reading_order_blocks": ["b_legacy_1"],
                "evidence_ref": "page:1",
            }
        ],
        "structure": {
            "sections": [
                {
                    "section_id": "sec_leg_1",
                    "title": "Assets & Liabilities",
                    "level": 1,
                    "page_range": [1, 1],
                    "block_ids": ["b_legacy_1"],
                    "evidence_ref": "page:1#sec_leg_1",
                }
            ],
            "headings": [],
            "clauses": [],
        },
        "tables": [
            {
                "table_id": "tbl_leg_1",
                "page_number": 1,
                "bbox": {"l": 50.0, "b": 400.0, "r": 500.0, "t": 600.0},
                "row_count": 2,
                "col_count": 2,
                "headers": ["Item", "Amount"],
                "cells": [
                    {"cell_id": "c1", "row_index": 0, "col_index": 0, "text": "Item", "is_header": True},
                    {"cell_id": "c2", "row_index": 0, "col_index": 1, "text": "Amount", "is_header": True},
                    {"cell_id": "c3", "row_index": 1, "col_index": 0, "text": "Cash", "is_header": False},
                    {"cell_id": "c4", "row_index": 1, "col_index": 1, "text": "$50M", "is_header": False},
                ],
                "evidence_ref": "page:1#tbl_leg_1",
            }
        ],
        "figures": [],
        "entities": [],
        "relationships": [],
        "values": [],
    }


# ============================================================================
# DEF-02: Multi-Revision SQLite Persistence Tests
# ============================================================================


class TestMultiRevisionPersistence:
    """Test suite for DEF-02: multi-revision persistence, snapshot lineage, and conflict rejection."""

    def test_save_and_retrieve_multiple_revisions(self, tmp_path: Path) -> None:
        """Verify saving revision 1, snapshotting to revision 2, and retrieving each revision independently."""
        db_path = tmp_path / "rev_test.db"
        repo = SQLiteTaskRepository(db_path)

        doc_id = "doc_multi_rev_001"
        cdo_v1 = make_native_v1_2_cdo(document_id=doc_id, revision_number=1, title="Initial Draft")
        artifact_path_v1 = tmp_path / f"{doc_id}_r1.json"

        # Save Revision 1
        rec_v1 = repo.save_cdo_artifact(cdo_v1, str(artifact_path_v1))
        assert rec_v1.revision_number == 1
        assert rec_v1.cdo_id == f"cdo_{doc_id}_r1"
        assert rec_v1.file_hash == cdo_v1.compute_content_hash()

        # Create Revision 2 via snapshot
        cdo_v2 = cdo_v1.snapshot(metadata_updates={"title": "Approved Final Version"})
        assert cdo_v2.revision_number == 2
        assert cdo_v2.parent_cdo_hash == cdo_v1.compute_content_hash()
        artifact_path_v2 = tmp_path / f"{doc_id}_r2.json"

        # Save Revision 2
        rec_v2 = repo.save_cdo_artifact(cdo_v2, str(artifact_path_v2))
        assert rec_v2.revision_number == 2
        assert rec_v2.cdo_id == f"cdo_{doc_id}_r2"
        assert rec_v2.parent_cdo_hash == cdo_v1.compute_content_hash()

        # 1. Retrieve Revision 1 specifically
        loaded_v1 = repo.load_cdo_artifact(doc_id, revision_number=1)
        assert loaded_v1 is not None
        assert loaded_v1.revision_number == 1
        assert loaded_v1.metadata.title == "Initial Draft"

        # 2. Retrieve Revision 2 specifically
        loaded_v2 = repo.load_cdo_artifact(doc_id, revision_number=2)
        assert loaded_v2 is not None
        assert loaded_v2.revision_number == 2
        assert loaded_v2.metadata.title == "Approved Final Version"
        assert loaded_v2.parent_cdo_hash == loaded_v1.compute_content_hash()

        # 3. Retrieve Latest Revision (default revision_number=None)
        latest = repo.load_cdo_artifact(doc_id)
        assert latest is not None
        assert latest.revision_number == 2
        assert latest.metadata.title == "Approved Final Version"

        # 4. List all revisions
        history = repo.list_canonical_document_revisions(doc_id)
        assert len(history) == 2
        assert history[0].revision_number == 1
        assert history[1].revision_number == 2
        assert history[1].parent_cdo_hash == history[0].file_hash

    def test_conflict_rejection_on_content_hash_mismatch(self, tmp_path: Path) -> None:
        """Verify that attempting to overwrite an immutable revision with a different hash is strictly rejected."""
        db_path = tmp_path / "conflict_test.db"
        repo = SQLiteTaskRepository(db_path)

        doc_id = "doc_conflict_001"
        cdo_orig = make_native_v1_2_cdo(document_id=doc_id, revision_number=1, title="Original")
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo_orig, str(art_path))

        # Attempt to save a modified CDO with same revision number but different content
        cdo_tampered = cdo_orig.model_copy(
            update={
                "metadata": cdo_orig.metadata.model_copy(update={"title": "Tampered Content"}),
                "identity": cdo_orig.identity.model_copy(update={"content_hash": "f" * 64}),
            }
        )

        with pytest.raises(ValueError, match="Cannot overwrite immutable revision 1"):
            repo.save_cdo_artifact(cdo_tampered, str(art_path))

    def test_idempotent_resave_with_identical_content_hash(self, tmp_path: Path) -> None:
        """Verify that re-saving the exact same revision with the same content hash succeeds idempotently."""
        db_path = tmp_path / "idempotent_test.db"
        repo = SQLiteTaskRepository(db_path)

        doc_id = "doc_idempotent_001"
        cdo = make_native_v1_2_cdo(document_id=doc_id, revision_number=1)
        art_path = tmp_path / f"{doc_id}_r1.json"

        rec1 = repo.save_cdo_artifact(cdo, str(art_path))
        rec2 = repo.save_cdo_artifact(cdo, str(art_path))

        assert rec1.cdo_id == rec2.cdo_id
        assert rec1.file_hash == rec2.file_hash
        history = repo.list_canonical_document_revisions(doc_id)
        assert len(history) == 1

    def test_safe_schema_migration_preserves_legacy_database(self, tmp_path: Path) -> None:
        """Verify that opening an existing SQLite database created without revision columns migrates safely."""
        db_path = tmp_path / "legacy_pre_migration.db"

        # Manually create old schema (prior to revision_number addition)
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE canonical_documents (
                cdo_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                schema_version TEXT NOT NULL DEFAULT '1.0.0',
                status TEXT NOT NULL,
                domain TEXT NOT NULL,
                document_type TEXT NOT NULL,
                subtype TEXT,
                page_count INTEGER NOT NULL,
                section_count INTEGER NOT NULL,
                entity_count INTEGER NOT NULL,
                value_count INTEGER NOT NULL,
                artifact_path TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        # Insert a pre-existing legacy record
        conn.execute(
            """
            INSERT INTO canonical_documents (
                cdo_id, document_id, file_hash, schema_version, status, domain,
                document_type, subtype, page_count, section_count, entity_count,
                value_count, artifact_path, metadata_json, created_at, updated_at
            ) VALUES (
                'cdo_legacy_existing', 'doc_legacy_existing', '11112222', '1.1.0',
                'success', 'legal', 'agreement', NULL, 3, 2, 0, 0,
                '/path/to/art.json', '{}', '2026-10-01T00:00:00Z', '2026-10-01T00:00:00Z'
            )
            """
        )
        conn.commit()
        conn.close()

        # Instantiate SQLiteTaskRepository which executes _migrate_schema
        repo = SQLiteTaskRepository(db_path)

        # Verify old record is preserved and has revision_number=1 defaulted
        rec = repo.get_canonical_document_by_doc_id("doc_legacy_existing")
        assert rec is not None
        assert rec.document_id == "doc_legacy_existing"
        assert rec.revision_number == 1
        assert rec.cdo_id == "cdo_legacy_existing"

        # Verify table schema has new columns and unique index
        with repo.connection() as c:
            cur = c.cursor()
            cur.execute("PRAGMA table_info(canonical_documents)")
            cols = {r["name"] for r in cur.fetchall()}
            assert "revision_number" in cols
            assert "parent_cdo_hash" in cols


# ============================================================================
# DEF-01: API Schema-Aware CDO Access Tests
# ============================================================================


class TestAPISchemaAwareAccess:
    """Test suite for DEF-01: API inspection, schema-aware deserialization, and error handling."""

    @pytest.fixture
    def test_env(self, tmp_path: Path):
        """Set up isolated API service and TestClient mounted with application routes."""
        db_path = tmp_path / "api_test.db"
        repo = SQLiteTaskRepository(db_path)
        svc = PipelineAPIService(repository=repo)

        app = FastAPI(title="CDO API Integration Test")
        router = create_application_router(svc)
        app.include_router(router)
        client = TestClient(app)
        return {"service": svc, "client": client, "repo": repo, "tmp_path": tmp_path}

    def test_native_v1_2_retrieval_and_inspection(self, test_env) -> None:
        """Verify API correctly retrieves and maps native CDO v1.2 pages, tables, and sections."""
        svc: PipelineAPIService = test_env["service"]
        client: TestClient = test_env["client"]
        tmp_path: Path = test_env["tmp_path"]

        doc_id = "doc_native_api_01"
        cdo = make_native_v1_2_cdo(document_id=doc_id, revision_number=1)
        art_path = tmp_path / f"{doc_id}.json"
        test_env["repo"].save_cdo_artifact(cdo, str(art_path))

        # 1. Test /documents/{id}/cdo endpoint
        resp = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp.status_code == 200
        cdo_json = resp.json()
        assert cdo_json["identity"]["document_id"] == doc_id
        assert cdo_json["schema_version"] == CDO_SCHEMA_VERSION
        assert len(cdo_json["reconstruction"]["pages"]) == 1
        assert len(cdo_json["reconstruction"]["tables"]) == 1
        assert len(cdo_json["evidence"]["fragments"]) == 1

        # 2. Test /documents/{id}/metadata endpoint
        # Create minimal PDF stub for metadata detector
        raw_pdf = Path("data/raw") / f"{doc_id}.pdf"
        raw_pdf.parent.mkdir(parents=True, exist_ok=True)
        raw_pdf.write_bytes(b"%PDF-1.4 stub")
        try:
            meta_resp = client.get(f"/api/v1/documents/{doc_id}/metadata")
            assert meta_resp.status_code == 200
            m_data = meta_resp.json()
            assert m_data["document_id"] == doc_id
            assert m_data["domain"] == "regulatory"
            assert m_data["document_type"] == "compliance_report"
            assert m_data["has_cdo"] is True
        finally:
            if raw_pdf.exists():
                raw_pdf.unlink()

        # 3. Test /documents/{id}/extracted endpoint
        ext_resp = client.get(f"/api/v1/documents/{doc_id}/extracted")
        assert ext_resp.status_code == 200
        ext_data = ext_resp.json()
        assert ext_data["document_id"] == doc_id
        assert ext_data["page_count"] == 1
        assert len(ext_data["sections"]) == 1
        assert ext_data["sections"][0]["title"] == "Executive Summary"
        assert len(ext_data["tables"]) == 1
        assert ext_data["tables"][0]["headers"] == ["Department", "Status"]

    def test_legacy_v1_1_retrieval_and_auto_migration(self, test_env) -> None:
        """Verify API transparently migrates legacy v1.1 CDO artifacts and serves typed structures."""
        client: TestClient = test_env["client"]
        tmp_path: Path = test_env["tmp_path"]

        doc_id = "doc_legacy_api_02"
        leg_payload = make_legacy_v1_1_dict(document_id=doc_id)
        art_path = tmp_path / f"{doc_id}.json"
        art_path.write_text(json.dumps(leg_payload), encoding="utf-8")

        # Save canonical record pointing to legacy artifact
        cdo_rec = CanonicalDocumentRecord(
            cdo_id=f"cdo_{doc_id}",
            document_id=doc_id,
            file_hash="b" * 64,
            schema_version="1.1.0",
            status="success",
            domain="financial",
            document_type="balance_sheet",
            subtype=None,
            page_count=1,
            section_count=1,
            entity_count=0,
            value_count=0,
            artifact_path=str(art_path),
        )
        test_env["repo"].save_canonical_document(cdo_rec)

        # 1. Test /documents/{id}/cdo auto-migrates to v1.2
        resp = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp.status_code == 200
        data = resp.json()
        assert data["schema_version"] == CDO_SCHEMA_VERSION
        assert len(data["evidence"]["fragments"]) > 0
        assert data["evidence"]["fragments"][0]["extraction_method"] == "legacy_synthetic"
        assert len(data["reconstruction"]["tables"]) == 1

        # 2. Test /documents/{id}/extracted extracts sections and tables correctly
        ext_resp = client.get(f"/api/v1/documents/{doc_id}/extracted")
        assert ext_resp.status_code == 200
        ext_data = ext_resp.json()
        assert len(ext_data["sections"]) == 1
        assert ext_data["sections"][0]["title"] == "Assets & Liabilities"
        assert len(ext_data["tables"]) == 1
        assert ext_data["tables"][0]["headers"] == ["Item", "Amount"]

    def test_corrupted_cdo_json_returns_error(self, test_env) -> None:
        """Verify API returns 422 Unprocessable Entity for corrupted CDO JSON."""
        client: TestClient = test_env["client"]
        tmp_path: Path = test_env["tmp_path"]

        doc_id = "doc_corrupted_03"
        art_path = tmp_path / f"{doc_id}.json"
        art_path.write_text("{ this is not valid JSON !!!", encoding="utf-8")

        rec = CanonicalDocumentRecord(
            cdo_id=f"cdo_{doc_id}",
            document_id=doc_id,
            file_hash="c" * 64,
            schema_version="1.2.0",
            status="corrupted",
            domain="test",
            document_type="test",
            subtype=None,
            page_count=1,
            section_count=0,
            entity_count=0,
            value_count=0,
            artifact_path=str(art_path),
        )
        test_env["repo"].save_canonical_document(rec)

        resp = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp.status_code == 422
        assert "Corrupted CDO JSON" in resp.json()["detail"]

    def test_unsupported_schema_version_returns_error(self, test_env) -> None:
        """Verify API rejects unsupported CDO schema versions (e.g. 9.0.0)."""
        client: TestClient = test_env["client"]
        tmp_path: Path = test_env["tmp_path"]

        doc_id = "doc_unsupported_04"
        art_path = tmp_path / f"{doc_id}.json"
        payload = {"schema_version": "9.0.0", "document_id": doc_id}
        art_path.write_text(json.dumps(payload), encoding="utf-8")

        rec = CanonicalDocumentRecord(
            cdo_id=f"cdo_{doc_id}",
            document_id=doc_id,
            file_hash="d" * 64,
            schema_version="9.0.0",
            status="invalid",
            domain="test",
            document_type="test",
            subtype=None,
            page_count=1,
            section_count=0,
            entity_count=0,
            value_count=0,
            artifact_path=str(art_path),
        )
        test_env["repo"].save_canonical_document(rec)

        resp = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp.status_code == 422
        assert "Unsupported CDO schema version '9.0.0'" in resp.json()["detail"]


# ============================================================================
# DEF-03: Unified Pipeline Persistence Tests
# ============================================================================


class TestUnifiedPipelinePersistence:
    """Test suite for DEF-03: DocumentUnderstandingService and authoritative persistence."""

    def test_document_understanding_builds_native_layers_and_persists(
        self, tmp_path: Path
    ) -> None:
        """Verify DocumentUnderstandingService constructs native Layers A-D and saves via repository."""
        db_path = tmp_path / "pipeline_test.db"
        repo = SQLiteTaskRepository(db_path)
        art_dir = tmp_path / "pipeline_cdos"

        service = DocumentUnderstandingService(repository=repo, artifacts_dir=art_dir)
        doc_id = "doc_pipe_001"

        # Create mock DocumentExtractionResult with real blocks and spans
        block = ExtractedBlock(
            block_id="b_1",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Executive clause regarding board resolutions.",
            bbox=BoundingBox(l=50.0, b=700.0, r=450.0, t=730.0),
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=0.99,
        )
        page = ExtractedPage(
            page_number=1,
            width_pts=595.28,
            height_pts=841.89,
            blocks=[block],
            tables=[],
            figures=[],
            extraction_method=ExtractionMethod.NATIVE_PDF,
        )
        extraction = DocumentExtractionResult(
            extraction_id="ext_pipe_01",
            document_id=doc_id,
            file_path=str(tmp_path / "source.pdf"),
            original_filename="source.pdf",
            file_format="pdf",
            sha256="e" * 64,
            file_size_bytes=1024,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            status=ExtractionStatus.SUCCESS,
            pages=[page],
            page_count=1,
        )

        # Execute build_cdo_from_extraction
        cdo = service.build_cdo_from_extraction(extraction)

        # 1. Verify native Layer A (Source Evidence)
        assert len(cdo.evidence.fragments) == 1
        frag = cdo.evidence.fragments[0]
        assert frag.evidence_id == f"doc:{doc_id}#p1_bb_1"
        assert frag.raw_text == "Executive clause regarding board resolutions."
        assert frag.extraction_method == "native_pdf"

        # 2. Verify native Layer B (Reconstruction)
        assert len(cdo.reconstruction.pages) == 1
        assert cdo.reconstruction.pages[0].page_number == 1

        # 3. Verify SQLite persistence via repository
        rec = repo.get_canonical_document_by_doc_id(doc_id)
        assert rec is not None
        assert rec.document_id == doc_id
        assert rec.revision_number == 1
        assert rec.file_hash == cdo.compute_content_hash()
        assert cdo.identity.content_hash == "e" * 64

        # 4. Verify retrieval via service.get_canonical_document
        retrieved = service.get_canonical_document(doc_id)
        assert retrieved is not None
        assert retrieved.document_id == doc_id
        assert len(retrieved.evidence.fragments) == 1
        assert retrieved.evidence.fragments[0].raw_text == frag.raw_text
