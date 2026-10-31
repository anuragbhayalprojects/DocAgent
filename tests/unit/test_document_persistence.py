"""Unit Tests for Document and Ingestion Job SQLite Persistence."""

from pathlib import Path

from docagent.document_intelligence.ingestion.models import (
    DocumentRecord,
    DocumentStatus,
)
from docagent.persistence.repository import DocumentJobRecord
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def test_document_persistence_crud(tmp_path: Path) -> None:
    """Verify storing, retrieving, and updating document records in SQLite."""
    repo = SQLiteTaskRepository(tmp_path / "test.db")

    doc = DocumentRecord(
        document_id="doc_1234567890abcdef",
        file_hash="1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
        original_filename="sample_contract.pdf",
        file_size_bytes=45230,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path=Path("data/processed/12/1234567890abcdef.pdf"),
        status=DocumentStatus.INGESTED,
        metadata={"uploader": "audit_analyst"},
    )

    # 1. Save document
    repo.save_document(doc)

    # 2. Get by document_id
    retrieved = repo.get_document("doc_1234567890abcdef")
    assert retrieved is not None
    assert retrieved.document_id == doc.document_id
    assert retrieved.file_hash == doc.file_hash
    assert retrieved.original_filename == "sample_contract.pdf"
    assert retrieved.file_size_bytes == 45230
    assert retrieved.mime_type == "application/pdf"
    assert retrieved.detected_format == "pdf"
    assert retrieved.status == DocumentStatus.INGESTED
    assert retrieved.metadata["uploader"] == "audit_analyst"

    # 3. Get by hash
    retrieved_by_hash = repo.get_document_by_hash(doc.file_hash)
    assert retrieved_by_hash is not None
    assert retrieved_by_hash.document_id == doc.document_id

    # 4. List documents
    docs = repo.list_documents()
    assert len(docs) == 1
    assert docs[0].document_id == doc.document_id

    # Non-existent lookups
    assert repo.get_document("non_existent_doc") is None
    assert repo.get_document_by_hash("non_existent_hash") is None


def test_document_job_lifecycle_persistence(tmp_path: Path) -> None:
    """Verify document processing job creation, retrieval, and status updates."""
    repo = SQLiteTaskRepository(tmp_path / "test.db")

    # Parent document
    doc = DocumentRecord(
        document_id="doc_job_test",
        file_hash="hash_job_test_12345",
        original_filename="financials.pdf",
        file_size_bytes=1000,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path=Path("data/processed/ha/financials.pdf"),
        status=DocumentStatus.INGESTED,
    )
    repo.save_document(doc)

    job = DocumentJobRecord(
        job_id="job_001",
        document_id="doc_job_test",
        stage="IDENTIFICATION",
        status="RUNNING",
        started_at="2026-10-31T12:00:00Z",
        config_version="1.0",
    )
    repo.save_document_job(job)

    # Retrieve job
    retrieved = repo.get_document_job("job_001")
    assert retrieved is not None
    assert retrieved.job_id == "job_001"
    assert retrieved.document_id == "doc_job_test"
    assert retrieved.stage == "IDENTIFICATION"
    assert retrieved.status == "RUNNING"

    # Update job status to completed
    repo.update_document_job_status(
        job_id="job_001",
        status="COMPLETED",
        stage="PARSED",
        result_json='{"pages": 5, "modality": "DIGITAL"}',
    )

    updated = repo.get_document_job("job_001")
    assert updated is not None
    assert updated.status == "COMPLETED"
    assert updated.stage == "PARSED"
    assert updated.result_json == '{"pages": 5, "modality": "DIGITAL"}'
