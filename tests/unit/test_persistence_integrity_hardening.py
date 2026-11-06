"""
Unit and Integration Tests for Phase 1B.1 Persistence Integrity Hardening.

Covers:
- AUD-01: CDO artifact cryptographic integrity verification during loading (tamper detection,
  revision alignment, backward-compatible legacy hash fallback).
- AUD-02: Staged-write failure-safe dual-write protocol, orphan file cleanup and crash recovery.
- AUD-03: Elimination of unreachable legacy fallback code in API layer and HTTP 500 error mapping.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docagent.api.routes import create_application_router
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import (
    CDO_PROCESSING_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentModality,
    DocumentSection,
    EvidenceFragment,
    FrozenDict,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    DocumentExtractionResult,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.persistence.repository import (
    CDOIntegrityError,
    CanonicalDocumentRecord,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def make_cdo_fixture(
    document_id: str,
    revision: int = 1,
    title: str = "Quarterly Financial Analysis",
    content_hash: str | None = None,
) -> CanonicalDocumentObject:
    """Helper to generate a valid, fully typed CDO v1.2."""
    raw_hash = content_hash or ("a" * 64)
    frag = EvidenceFragment(
        evidence_id=f"doc:{document_id}#p1_frag_1",
        page_number=1,
        raw_text=title,
        bbox=BoundingBox(l=50.0, b=700.0, r=400.0, t=720.0),
        extraction_method="native_pdf",
        processor_name="pdfium",
        processor_version="1.0.0",
        confidence=0.99,
    )
    page = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        rotation=0,
        modality=DocumentModality.DIGITAL,
        sequence_element_ids=(frag.evidence_id,),
    )
    section = DocumentSection(
        section_id=f"sec_{document_id}_1",
        title=title,
        level=1,
        page_range=(1, 1),
        page_number=1,
        bbox=BoundingBox(l=50.0, b=700.0, r=400.0, t=720.0),
        block_ids=(frag.evidence_id,),
    )
    ident = DocumentIdentity(
        document_id=document_id,
        original_filename=f"{document_id}.pdf",
        content_hash=raw_hash,
        mime_type="application/pdf",
        detected_format="pdf",
        file_size_bytes=2048,
        ingested_at=datetime.now(UTC),
        storage_ref=f"data/raw/{document_id}.pdf",
        schema_version=CDO_SCHEMA_VERSION,
        processing_version=CDO_PROCESSING_VERSION,
        overall_status=ExtractionStatus.SUCCESS,
    )
    meta = DocumentMetadata(
        title=title,
        domain="regulatory",
        document_type="audit_report",
        author="Audit Committee",
    )
    evidence = CDOSourceEvidence(fragments=(frag,))
    reconstruction = CDOReconstructedDocument(pages=(page,), sections=(section,))
    derived_data = CDODerivedData()
    interpretation = CDOInterpretation(
        primary_domain="regulatory",
        document_type="audit_report",
        classification=DocumentClassification(
            primary_label=ClassificationLabel(
                taxonomy_id="audit_report",
                domain="regulatory",
                document_type="audit_report",
                confidence=0.98,
            ),
        ),
    )
    return CanonicalDocumentObject(
        identity=ident,
        metadata=meta,
        evidence=evidence,
        reconstruction=reconstruction,
        derived_data=derived_data,
        interpretation=interpretation,
        revision_number=revision,
    )


# ============================================================================
# AUD-01: Cryptographic Integrity Verification & Hash Invariance
# ============================================================================


class TestPersistenceIntegrityVerificationAUD01:
    """Verifies AUD-01: CDO artifact hash verification during loading."""

    def test_valid_artifact_integrity_verification_succeeds(self, tmp_path: Path) -> None:
        """Loading a pristine artifact succeeds and passes cryptographic verification."""
        repo = SQLiteTaskRepository(tmp_path / "valid_test.db")
        cdo = make_cdo_fixture("doc_valid_01", revision=1)
        art_path = tmp_path / "doc_valid_01_r1.json"

        rec = repo.save_cdo_artifact(cdo, str(art_path))
        assert rec.file_hash == cdo.compute_content_hash()

        loaded = repo.load_cdo_artifact("doc_valid_01", revision_number=1)
        assert loaded is not None
        assert loaded.identity.document_id == "doc_valid_01"
        assert loaded.revision_number == 1
        assert loaded.compute_content_hash() == rec.file_hash

    def test_tampered_json_artifact_raises_cdo_integrity_error(self, tmp_path: Path) -> None:
        """Tampering with an on-disk artifact raises CDOIntegrityError with expected/actual hashes."""
        repo = SQLiteTaskRepository(tmp_path / "tamper_test.db")
        cdo = make_cdo_fixture("doc_tamper_01", revision=1)
        art_path = tmp_path / "doc_tamper_01_r1.json"

        rec = repo.save_cdo_artifact(cdo, str(art_path))
        expected_hash = rec.file_hash

        # Maliciously modify title on disk
        data = json.loads(art_path.read_text(encoding="utf-8"))
        data["metadata"]["title"] = "Fraudulent Alteration"
        art_path.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(CDOIntegrityError) as exc_info:
            repo.load_cdo_artifact("doc_tamper_01", revision_number=1)

        err = exc_info.value
        assert err.document_id == "doc_tamper_01"
        assert err.revision_number == 1
        assert err.expected_hash == expected_hash
        assert err.actual_hash != expected_hash
        assert "Integrity verification failed" in str(err)

    def test_revision_mismatch_raises_cdo_integrity_error(self, tmp_path: Path) -> None:
        """An artifact with a mismatched internal revision_number is rejected."""
        repo = SQLiteTaskRepository(tmp_path / "rev_test.db")
        cdo = make_cdo_fixture("doc_rev_01", revision=1)
        art_path = tmp_path / "doc_rev_01_r1.json"

        repo.save_cdo_artifact(cdo, str(art_path))

        # Manually alter revision in file to revision 2
        data = json.loads(art_path.read_text(encoding="utf-8"))
        data["revision_number"] = 2
        art_path.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(CDOIntegrityError) as exc_info:
            repo.load_cdo_artifact("doc_rev_01", revision_number=1)

        err = exc_info.value
        assert "Revision mismatch" in str(err)

    def test_legacy_record_with_empty_hash_loads_successfully(self, tmp_path: Path) -> None:
        """Legacy records without a file_hash (empty string) load safely without raising integrity errors."""
        repo = SQLiteTaskRepository(tmp_path / "legacy_empty.db")
        cdo = make_cdo_fixture("doc_legacy_01", revision=1)
        art_path = tmp_path / "doc_legacy_01_r1.json"

        repo.save_cdo_artifact(cdo, str(art_path))

        # Simulate legacy record by setting file_hash to empty string in SQLite
        with repo.connection() as conn:
            conn.execute(
                "UPDATE canonical_documents SET file_hash = '' WHERE document_id = ?",
                ("doc_legacy_01",),
            )

        loaded = repo.load_cdo_artifact("doc_legacy_01", revision_number=1)
        assert loaded is not None
        assert loaded.identity.document_id == "doc_legacy_01"

    def test_legacy_record_with_source_hash_loads_successfully(self, tmp_path: Path) -> None:
        """Pre-Phase-1B records storing source PDF hash in file_hash load safely."""
        repo = SQLiteTaskRepository(tmp_path / "legacy_source.db")
        source_hash = "f" * 64
        cdo = make_cdo_fixture("doc_legacy_source", revision=1, content_hash=source_hash)
        art_path = tmp_path / "doc_legacy_source_r1.json"

        repo.save_cdo_artifact(cdo, str(art_path))

        # Set file_hash to source content hash
        with repo.connection() as conn:
            conn.execute(
                "UPDATE canonical_documents SET file_hash = ? WHERE document_id = ?",
                (source_hash, "doc_legacy_source"),
            )

        loaded = repo.load_cdo_artifact("doc_legacy_source", revision_number=1)
        assert loaded is not None
        assert loaded.identity.content_hash == source_hash

    def test_content_hash_invariance_across_lineage_and_metadata(self, tmp_path: Path) -> None:
        """Ensure compute_content_hash excludes volatile lineage fields but covers semantic fields."""
        cdo_base = make_cdo_fixture("doc_hash_inv", revision=1)
        h_base = cdo_base.compute_content_hash()

        # Mutate parent_cdo_hash -> hash MUST NOT change (volatile lineage)
        cdo_lineage = cdo_base.model_copy(update={"parent_cdo_hash": "parent_deadbeef"})
        assert cdo_lineage.compute_content_hash() == h_base

        # Mutate processing_history -> hash MUST NOT change (volatile lineage)
        cdo_history = cdo_base.model_copy(
            update={"processing_history": ({"step": "routing", "timestamp": "2026-01-01"},)}
        )
        assert cdo_history.compute_content_hash() == h_base

        # Mutate metadata -> hash MUST change
        cdo_meta = cdo_base.model_copy(
            update={"metadata": DocumentMetadata(title="Altered Title")}
        )
        assert cdo_meta.compute_content_hash() != h_base


# ============================================================================
# AUD-02: Staged-Write Protocol, Orphan Cleanup & Crash Recovery
# ============================================================================


class TestPersistenceStagedWriteProtocolAUD02:
    """Verifies AUD-02: Failure-safe staged-write protocol and orphan recovery."""

    def test_successful_save_cleans_up_staging_and_creates_final_file(self, tmp_path: Path) -> None:
        """A normal save atomically creates the final artifact and leaves zero staging files."""
        repo = SQLiteTaskRepository(tmp_path / "stage_success.db")
        cdo = make_cdo_fixture("doc_stage_01", revision=1)
        art_path = tmp_path / "artifacts" / "doc_stage_01_r1.json"

        rec = repo.save_cdo_artifact(cdo, str(art_path))
        assert art_path.exists()
        assert rec.file_hash == cdo.compute_content_hash()

        # Ensure no .stage_* or .tmp_* files remain in the artifacts directory
        staging_files = list(art_path.parent.glob(".stage_*")) + list(art_path.parent.glob(".tmp_*"))
        assert staging_files == []

    def test_db_failure_cleans_up_staging_file_immediately(self, tmp_path: Path) -> None:
        """If SQLite insert fails during transaction, staging file is unlinked immediately."""
        repo = SQLiteTaskRepository(tmp_path / "stage_fail.db")
        cdo = make_cdo_fixture("doc_db_fail_01", revision=1)
        art_path = tmp_path / "doc_db_fail_01_r1.json"

        with patch.object(
            repo, "save_canonical_document", side_effect=sqlite3.OperationalError("Simulated disk error")
        ):
            with pytest.raises(sqlite3.OperationalError):
                repo.save_cdo_artifact(cdo, str(art_path))

        # Staging file should be unlinked immediately upon DB failure
        staging_files = list(tmp_path.glob(".stage_*"))
        assert staging_files == []
        assert not art_path.exists()

    def test_crash_recovery_promotes_staged_file_when_db_committed(self, tmp_path: Path) -> None:
        """If process crash occurs between DB commit and atomic rename, load_cdo_artifact recovers it."""
        repo = SQLiteTaskRepository(tmp_path / "crash_recovery.db")
        cdo = make_cdo_fixture("doc_crash_01", revision=1)
        art_path = tmp_path / "doc_crash_01_r1.json"
        target_hash = cdo.compute_content_hash()

        # Register record in SQLite database as if DB commit completed
        rec = CanonicalDocumentRecord(
            cdo_id="cdo_crash_01",
            document_id="doc_crash_01",
            file_hash=target_hash,
            schema_version=CDO_SCHEMA_VERSION,
            status="verified",
            domain="regulatory",
            document_type="audit_report",
            subtype=None,
            page_count=1,
            section_count=1,
            entity_count=0,
            value_count=0,
            artifact_path=str(art_path),
            revision_number=1,
        )
        repo.save_canonical_document(rec)

        # Ensure target file does NOT exist yet
        assert not art_path.exists()

        # Simulate staged file left by interrupted rename
        staged_file = tmp_path / f".stage_{art_path.name}_c999"
        staged_file.write_text(
            json.dumps(cdo.model_dump(mode="json")), encoding="utf-8"
        )

        # Loading the artifact should discover the staged file, verify hash, and promote it to art_path
        loaded = repo.load_cdo_artifact("doc_crash_01", revision_number=1)
        assert loaded is not None
        assert loaded.identity.document_id == "doc_crash_01"
        assert art_path.exists()
        assert not staged_file.exists()

    def test_reconcile_orphans_prunes_expired_staging_files_safely(self, tmp_path: Path) -> None:
        """reconcile_orphans prunes staging/temp files older than max_age_seconds without touching committed artifacts."""
        repo = SQLiteTaskRepository(tmp_path / "orphan_test.db")
        art_dir = tmp_path / "artifacts"
        art_dir.mkdir(parents=True, exist_ok=True)

        committed_file = art_dir / "doc_committed.json"
        committed_file.write_text('{"committed": true}', encoding="utf-8")

        fresh_stage = art_dir / ".stage_fresh_abc"
        fresh_stage.write_text('{"fresh": true}', encoding="utf-8")

        expired_stage = art_dir / ".stage_expired_def"
        expired_stage.write_text('{"expired": true}', encoding="utf-8")

        expired_tmp = art_dir / ".tmp_expired_ghi"
        expired_tmp.write_text('{"expired": true}', encoding="utf-8")

        # Artificially age the expired files by 1000 seconds
        past_time = time.time() - 1000
        os.utime(expired_stage, (past_time, past_time))
        os.utime(expired_tmp, (past_time, past_time))

        # Reconcile with max_age_seconds = 300
        pruned_count = repo.reconcile_orphans(directory=str(art_dir), max_age_seconds=300)
        assert pruned_count == 2

        # Expired staged and tmp files should be removed
        assert not expired_stage.exists()
        assert not expired_tmp.exists()

        # Committed file and fresh staging file must be preserved
        assert committed_file.exists()
        assert fresh_stage.exists()

    def test_reconcile_orphans_runs_on_repository_initialization(self, tmp_path: Path) -> None:
        """SQLiteTaskRepository._init_db() invokes reconcile_orphans() safely upon startup."""
        with patch.object(SQLiteTaskRepository, "reconcile_orphans", autospec=True) as mock_rec:
            SQLiteTaskRepository(tmp_path / "init_test.db")
            mock_rec.assert_called_once()

    def test_committed_staging_file_not_deleted_by_expired_orphan_cleanup_and_recovers(
        self, tmp_path: Path
    ) -> None:
        """
        Regression test:
        1. Database transaction commits a record for a CDO revision.
        2. Filesystem promotion fails / terminates; staging file remains.
        3. Staging file is artificially aged beyond max_age_seconds.
        4. Repository restarts (or reconcile_orphans runs).
        5. The staging file is NOT deleted, and recovery restores the committed artifact.
        """
        db_file = tmp_path / "recovery_test.db"
        repo1 = SQLiteTaskRepository(db_file)
        doc_id = "doc_persist_guarantee_01"
        cdo = make_cdo_fixture(doc_id, revision=1, title="Guaranteed Recovery Doc")
        art_path = tmp_path / f"{doc_id}_r1.json"
        cdo_hash = cdo.compute_content_hash()

        # Step 1: Commit record to database
        rec = CanonicalDocumentRecord(
            cdo_id=f"cdo_{doc_id}_r1",
            document_id=doc_id,
            file_hash=cdo_hash,
            schema_version=CDO_SCHEMA_VERSION,
            status="verified",
            domain="regulatory",
            document_type="audit_report",
            subtype=None,
            page_count=1,
            section_count=1,
            entity_count=0,
            value_count=0,
            artifact_path=str(art_path),
            revision_number=1,
        )
        repo1.save_canonical_document(rec)

        # Step 2: Write staging file only (promotion simulated as failed/interrupted)
        staged_file = tmp_path / f".stage_{art_path.name}_simfail1"
        staged_file.write_text(json.dumps(cdo.model_dump(mode="json")), encoding="utf-8")
        assert not art_path.exists()
        assert staged_file.exists()

        # Step 3: Artificially age the staging file beyond max_age_seconds (e.g. 1000s old)
        past_time = time.time() - 1000
        os.utime(staged_file, (past_time, past_time))

        # Step 4: Run reconcile_orphans with max_age_seconds=300
        pruned = repo1.reconcile_orphans(directory=str(tmp_path), max_age_seconds=300)
        # It should NOT be pruned as an orphan; it should be recovered and promoted!
        assert pruned == 0
        assert art_path.exists()

        # Step 5: Verify loaded artifact matches the committed CDO
        loaded = repo1.load_cdo_artifact(doc_id, revision_number=1)
        assert loaded is not None
        assert loaded.identity.document_id == doc_id
        assert loaded.compute_content_hash() == cdo_hash


# ============================================================================
# AUD-03: API Fallback Cleanliness & HTTP Error Mapping
# ============================================================================


class TestAPIFallbackCleanlinessAUD03:
    """Verifies AUD-03: Elimination of dead cdo_data fallback code and HTTP 500 error mapping."""

    def test_get_extracted_content_uses_cdo_v1_2_directly(self, tmp_path: Path) -> None:
        """get_extracted_content parses sections, tables, and pages directly from CDO v1.2."""
        db_path = tmp_path / "api_test.db"
        repo = SQLiteTaskRepository(db_path)
        svc = PipelineAPIService(repository=repo)

        doc_id = "doc_api_01"
        cdo = make_cdo_fixture(doc_id, revision=1, title="Revenue Projections")
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo, str(art_path))

        res = svc.get_extracted_content(doc_id)
        assert res.document_id == doc_id
        assert len(res.sections) == 1
        assert res.sections[0]["title"] == "Revenue Projections"
        assert res.page_count == 1
        assert res.raw_json is not None
        assert res.raw_json["schema_version"] == CDO_SCHEMA_VERSION

    def test_get_document_cdo_returns_500_on_cdo_integrity_error(self, tmp_path: Path) -> None:
        """Tampered artifact loaded via GET /documents/{id}/cdo triggers HTTP 500 (Internal Server Error)."""
        db_path = tmp_path / "api_tamper.db"
        repo = SQLiteTaskRepository(db_path)
        svc = PipelineAPIService(repository=repo)

        doc_id = "doc_api_tamper"
        cdo = make_cdo_fixture(doc_id, revision=1, title="Original Clean Title")
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo, str(art_path))

        # Tamper with the artifact file
        data = json.loads(art_path.read_text(encoding="utf-8"))
        data["metadata"]["title"] = "Unauthorized Modification"
        art_path.write_text(json.dumps(data), encoding="utf-8")

        app = FastAPI()
        app.include_router(create_application_router(svc))
        client = TestClient(app)

        response = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert response.status_code == 500
        detail = response.json()["detail"]
        assert f"Integrity verification failed for document '{doc_id}'" in detail

    def test_get_document_cdo_returns_422_on_unsupported_version(self, tmp_path: Path) -> None:
        """Artifact with unsupported schema version returns HTTP 422 Unprocessable Entity."""
        db_path = tmp_path / "api_unsupported.db"
        repo = SQLiteTaskRepository(db_path)
        svc = PipelineAPIService(repository=repo)

        doc_id = "doc_api_unsupported"
        cdo = make_cdo_fixture(doc_id, revision=1)
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo, str(art_path))

        # Tamper schema version to unsupported major version
        data = json.loads(art_path.read_text(encoding="utf-8"))
        data["schema_version"] = "9.9.0"
        art_path.write_text(json.dumps(data), encoding="utf-8")

        app = FastAPI()
        app.include_router(create_application_router(svc))
        client = TestClient(app)

        response = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert response.status_code == 422

    def test_get_document_cdo_returns_404_when_not_found(self, tmp_path: Path) -> None:
        """Non-existent document returns HTTP 404."""
        db_path = tmp_path / "api_404.db"
        repo = SQLiteTaskRepository(db_path)
        svc = PipelineAPIService(repository=repo)

        app = FastAPI()
        app.include_router(create_application_router(svc))
        client = TestClient(app)

        response = client.get("/api/v1/documents/non_existent_doc/cdo")
        assert response.status_code == 404
