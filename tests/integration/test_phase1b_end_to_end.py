"""
DocAgent Phase 1B End-to-End Integration Test.

Covers the full pipeline lifecycle:
1. Document registration / extraction
2. CDO v1.2 construction (Layers A-D)
3. Validation & Content Hash verification
4. SQLite & Artifact persistence (Revision 1)
5. Authoritative retrieval via Repository
6. Schema-aware API inspection:
   - GET /documents/{id}/cdo (Revision 1)
   - GET /documents/{id}/revisions
   - GET /documents/{id}/metadata
   - GET /documents/{id}/extracted
7. Snapshot revision creation (Revision 2 with cryptographic lineage)
8. Multi-revision persistence & verification:
   - Specific revision loading (rev 1 vs rev 2)
   - Default latest revision loading
   - Revision lineage linking (parent_cdo_hash)
   - Conflict rejection on content tampering
   - Idempotent re-save on matching content hash
"""

from datetime import UTC, datetime
from pathlib import Path
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docagent.api.routes import create_application_router
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import (
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
)
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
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
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


class TestPhase1BEndToEndPipeline:
    """End-to-End integration test for CDO v1.2 authoritativeness and multi-revision persistence."""

    def test_complete_cdo_lifecycle(self, tmp_path: Path) -> None:
        # --- 0. Infrastructure Setup ---
        db_path = tmp_path / "docagent_e2e.db"
        artifacts_dir = tmp_path / "artifacts" / "cdos"
        artifacts_dir.mkdir(parents=True, exist_ok=True)

        repo = SQLiteTaskRepository(db_path)
        understanding_service = DocumentUnderstandingService(
            repository=repo, artifacts_dir=artifacts_dir
        )
        api_service = PipelineAPIService(repository=repo)

        app = FastAPI(title="Phase 1B E2E Test App")
        app.include_router(create_application_router(api_service))
        client = TestClient(app)

        doc_id = "doc_e2e_phase1b_001"
        source_pdf = tmp_path / f"{doc_id}.pdf"
        source_pdf.write_bytes(b"%PDF-1.4 Mock Document for Phase 1B E2E Pipeline Testing")

        # --- 1. Extraction Pipeline Output Simulation ---
        block_1 = ExtractedBlock(
            block_id="b_p1_01",
            page_number=1,
            block_type=BlockType.HEADING,
            text="Annual Compliance Report 2026",
            bbox=BoundingBox(l=72.0, b=720.0, r=400.0, t=750.0),
            reading_order=1,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=0.99,
        )
        block_2 = ExtractedBlock(
            block_id="b_p1_02",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="The audit committee has reviewed the regulatory posture and verified all operational controls.",
            bbox=BoundingBox(l=72.0, b=650.0, r=500.0, t=700.0),
            reading_order=2,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=0.98,
        )
        page_1 = ExtractedPage(
            page_number=1,
            width_pts=612.0,
            height_pts=792.0,
            blocks=[block_1, block_2],
            tables=[],
            figures=[],
            extraction_method=ExtractionMethod.NATIVE_PDF,
        )

        extraction_result = DocumentExtractionResult(
            extraction_id="ext_e2e_001",
            document_id=doc_id,
            file_path=str(source_pdf),
            original_filename="Annual_Compliance_Report_2026.pdf",
            file_format="pdf",
            sha256="a" * 64,
            file_size_bytes=len(source_pdf.read_bytes()),
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            status=ExtractionStatus.SUCCESS,
            pages=[page_1],
            page_count=1,
        )

        # --- 2. CDO v1.2 Construction (Layers A-D) ---
        cdo_v1 = understanding_service.build_cdo_from_extraction(
            extraction=extraction_result,
            file_path=source_pdf,
        )

        # Verify Layer A (Evidence)
        assert len(cdo_v1.evidence.fragments) == 2
        assert cdo_v1.evidence.fragments[0].evidence_id == f"doc:{doc_id}#p1_bb_p1_01"
        assert cdo_v1.evidence.fragments[0].raw_text == "Annual Compliance Report 2026"
        assert cdo_v1.evidence.fragments[1].raw_text.startswith("The audit committee")

        # Verify Layer B (Reconstruction)
        assert len(cdo_v1.reconstruction.pages) == 1
        assert cdo_v1.reconstruction.pages[0].page_number == 1
        assert cdo_v1.reconstruction.pages[0].width_pts == 612.0
        assert cdo_v1.reconstruction.pages[0].height_pts == 792.0

        # Verify Layer C (Derived Data) & Layer D (Interpretation)
        assert cdo_v1.derived_data is not None
        assert cdo_v1.interpretation is not None
        assert cdo_v1.interpretation.primary_domain is not None

        # Verify Immutability & Revisions
        assert cdo_v1.revision_number == 1
        assert cdo_v1.parent_cdo_hash is None
        assert cdo_v1.identity.overall_status == ExtractionStatus.SUCCESS

        # --- 3. Repository Persistence Verification (Revision 1) ---
        rec_v1 = repo.get_canonical_document_by_doc_id(doc_id)
        assert rec_v1 is not None
        assert rec_v1.document_id == doc_id
        assert rec_v1.revision_number == 1
        assert rec_v1.cdo_id == f"cdo_{doc_id}_r1"
        assert rec_v1.file_hash == cdo_v1.compute_content_hash()
        assert Path(rec_v1.artifact_path).exists()

        # Load CDO artifact through repository and verify integrity
        loaded_cdo_v1 = repo.load_cdo_artifact(doc_id, revision_number=1)
        assert loaded_cdo_v1 is not None
        assert loaded_cdo_v1.schema_version == CDO_SCHEMA_VERSION
        assert loaded_cdo_v1.compute_content_hash() == cdo_v1.compute_content_hash()

        # --- 4. API Schema-Aware Access & Contract Verification ---
        # 4a. GET /documents/{id}/cdo (default latest -> rev 1)
        resp_cdo = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp_cdo.status_code == 200
        cdo_api_data = resp_cdo.json()
        assert cdo_api_data["identity"]["document_id"] == doc_id
        assert cdo_api_data["revision_number"] == 1
        assert cdo_api_data["interpretation"]["primary_domain"] == cdo_v1.interpretation.primary_domain
        assert len(cdo_api_data["reconstruction"]["pages"]) == 1

        # 4b. GET /documents/{id}/revisions
        resp_revs = client.get(f"/api/v1/documents/{doc_id}/revisions")
        assert resp_revs.status_code == 200
        revs_data = resp_revs.json()
        assert len(revs_data) == 1
        assert revs_data[0]["revision_number"] == 1
        assert revs_data[0]["file_hash"] == cdo_v1.compute_content_hash()
        assert revs_data[0]["parent_cdo_hash"] is None

        # 4c. GET /documents/{id}/metadata
        resp_meta = client.get(f"/api/v1/documents/{doc_id}/metadata")
        assert resp_meta.status_code == 200
        meta_data = resp_meta.json()
        assert meta_data["document_id"] == doc_id
        assert meta_data["domain"] == cdo_v1.metadata.domain
        assert meta_data["document_type"] == cdo_v1.metadata.document_type
        assert meta_data["has_cdo"] is True

        # 4d. GET /documents/{id}/extracted (backward-compatible view)
        resp_ext = client.get(f"/api/v1/documents/{doc_id}/extracted")
        assert resp_ext.status_code == 200
        ext_data = resp_ext.json()
        assert ext_data["document_id"] == doc_id
        assert len(ext_data["pages"]) == 1
        assert ext_data["pages"][0]["page_number"] == 1
        assert len(ext_data["pages"][0]["blocks"]) == 2
        assert ext_data["pages"][0]["blocks"][0]["text"] == "Annual Compliance Report 2026"

        # --- 5. Snapshot Revision (Revision 2 with Cryptographic Lineage) ---
        cdo_v2 = cdo_v1.snapshot(
            metadata_updates={"title": "Approved Annual Compliance Report 2026"}
        )
        assert cdo_v2.revision_number == 2
        assert cdo_v2.parent_cdo_hash == cdo_v1.compute_content_hash()
        assert cdo_v2.metadata.title == "Approved Annual Compliance Report 2026"

        # Original CDO v1 remains completely unaltered
        assert cdo_v1.revision_number == 1
        assert cdo_v1.metadata.title != "Approved Annual Compliance Report 2026"

        # Persist Revision 2 via repository
        art_path_v2 = artifacts_dir / f"{doc_id}_r2.json"
        rec_v2 = repo.save_cdo_artifact(cdo_v2, str(art_path_v2))
        assert rec_v2.revision_number == 2
        assert rec_v2.cdo_id == f"cdo_{doc_id}_r2"
        assert rec_v2.parent_cdo_hash == cdo_v1.compute_content_hash()

        # --- 6. Multi-Revision Retrieval & Lineage Verification ---
        # 6a. Direct Repository Access
        rev1_retrieved = repo.load_cdo_artifact(doc_id, revision_number=1)
        assert rev1_retrieved is not None
        assert rev1_retrieved.revision_number == 1

        rev2_retrieved = repo.load_cdo_artifact(doc_id, revision_number=2)
        assert rev2_retrieved is not None
        assert rev2_retrieved.revision_number == 2
        assert rev2_retrieved.metadata.title == "Approved Annual Compliance Report 2026"
        assert rev2_retrieved.parent_cdo_hash == rev1_retrieved.compute_content_hash()

        # Default load returns latest revision (rev 2)
        latest_cdo = repo.load_cdo_artifact(doc_id)
        assert latest_cdo is not None
        assert latest_cdo.revision_number == 2

        # 6b. Revision List & Lineage
        history = repo.list_canonical_document_revisions(doc_id)
        assert len(history) == 2
        assert history[0].revision_number == 1
        assert history[1].revision_number == 2
        assert history[1].parent_cdo_hash == history[0].file_hash

        # 6c. API Multi-Revision Endpoints
        # Revisions list endpoint
        resp_revs2 = client.get(f"/api/v1/documents/{doc_id}/revisions")
        assert resp_revs2.status_code == 200
        revs2_json = resp_revs2.json()
        assert len(revs2_json) == 2
        assert revs2_json[0]["revision_number"] == 1
        assert revs2_json[1]["revision_number"] == 2

        # Query specific revisions via API
        resp_cdo_r1 = client.get(f"/api/v1/documents/{doc_id}/cdo?revision=1")
        assert resp_cdo_r1.status_code == 200
        assert resp_cdo_r1.json()["revision_number"] == 1

        resp_cdo_r2 = client.get(f"/api/v1/documents/{doc_id}/cdo?revision=2")
        assert resp_cdo_r2.status_code == 200
        assert resp_cdo_r2.json()["revision_number"] == 2
        assert resp_cdo_r2.json()["metadata"]["title"] == "Approved Annual Compliance Report 2026"

        # Latest CDO endpoint without query param returns rev 2
        resp_cdo_latest = client.get(f"/api/v1/documents/{doc_id}/cdo")
        assert resp_cdo_latest.status_code == 200
        assert resp_cdo_latest.json()["revision_number"] == 2

        # Non-existent revision returns 404
        resp_cdo_r99 = client.get(f"/api/v1/documents/{doc_id}/cdo?revision=99")
        assert resp_cdo_r99.status_code == 404

        # --- 7. Immutability Protection & Idempotence ---
        # 7a. Idempotent re-save of Revision 2 succeeds without error
        rec_v2_resave = repo.save_cdo_artifact(cdo_v2, str(art_path_v2))
        assert rec_v2_resave.revision_number == 2
        assert rec_v2_resave.file_hash == rec_v2.file_hash

        # 7b. Tampered content attempting to overwrite Revision 2 is strictly rejected
        tampered_cdo = cdo_v2.model_copy(
            update={
                "metadata": cdo_v2.metadata.model_copy(
                    update={"title": "Fraudulent Unauthorized Change"}
                )
            }
        )
        with pytest.raises(ValueError, match="Cannot overwrite immutable revision 2"):
            repo.save_cdo_artifact(tampered_cdo, str(art_path_v2))
