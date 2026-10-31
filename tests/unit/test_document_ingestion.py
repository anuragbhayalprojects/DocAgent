"""Unit Tests for Document Ingestion and Content-Addressed Storage."""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_jpeg,
    create_minimal_png,
)

from docagent.document_intelligence.config import IngestionConfig
from docagent.document_intelligence.ingestion.models import DocumentStatus
from docagent.document_intelligence.ingestion.service import (
    DocumentIngestionService,
    IngestionError,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def test_ingest_digital_pdf_success(tmp_path: Path) -> None:
    """Verify clean ingestion, SHA-256 calculation, and content-addressed storage for PDF."""
    pdf_file = create_minimal_digital_pdf(tmp_path / "uploads" / "annual_report.pdf")
    repo = SQLiteTaskRepository(tmp_path / "test.db")
    config = IngestionConfig(
        storage_root=tmp_path / "storage",
        staging_root=tmp_path / "staging",
    )
    service = DocumentIngestionService(repository=repo, config=config)

    result = service.ingest_file(pdf_file, custom_metadata={"source": "user_upload"})

    assert result.is_duplicate is False
    assert result.document.document_id.startswith("doc_")
    assert result.document.file_hash == result.document.metadata["file_hash_sha256"]
    assert result.document.original_filename == "annual_report.pdf"
    assert result.document.mime_type == "application/pdf"
    assert result.document.detected_format == "pdf"
    assert result.document.status == DocumentStatus.INGESTED
    assert result.document.storage_path.exists()

    # Content-addressed directory layout: storage_root / hash[:2] / hash.pdf
    expected_bucket = result.document.file_hash[:2]
    assert result.document.storage_path.parent.name == expected_bucket
    assert result.document.storage_path.name == f"{result.document.file_hash}.pdf"

    # Verify original file is intact and not deleted or moved
    assert pdf_file.exists()


def test_duplicate_document_detection(tmp_path: Path) -> None:
    """Verify that ingesting identical file returns is_duplicate=True without overwriting."""
    pdf_file = create_minimal_digital_pdf(tmp_path / "uploads" / "doc1.pdf")
    repo = SQLiteTaskRepository(tmp_path / "test.db")
    config = IngestionConfig(storage_root=tmp_path / "storage")
    service = DocumentIngestionService(repository=repo, config=config)

    # First ingestion
    first_result = service.ingest_file(pdf_file)
    assert first_result.is_duplicate is False

    # Second ingestion with same content (even under different name)
    copy_file = tmp_path / "uploads" / "doc1_copy.pdf"
    copy_file.write_bytes(pdf_file.read_bytes())

    second_result = service.ingest_file(copy_file)
    assert second_result.is_duplicate is True
    assert second_result.document.document_id == first_result.document.document_id
    assert second_result.document.file_hash == first_result.document.file_hash


def test_ingest_png_and_jpeg_success(tmp_path: Path) -> None:
    """Verify image formats (PNG, JPEG) are properly identified and stored."""
    png_file = create_minimal_png(tmp_path / "test.png", width=120, height=80)
    jpeg_file = create_minimal_jpeg(tmp_path / "test.jpg", width=90, height=70)

    repo = SQLiteTaskRepository(tmp_path / "test.db")
    config = IngestionConfig(storage_root=tmp_path / "storage")
    service = DocumentIngestionService(repository=repo, config=config)

    res_png = service.ingest_file(png_file)
    assert res_png.document.mime_type == "image/png"
    assert res_png.document.detected_format == "png"

    res_jpeg = service.ingest_file(jpeg_file)
    assert res_jpeg.document.mime_type == "image/jpeg"
    assert res_jpeg.document.detected_format == "jpeg"


def test_file_size_limit_enforcement(tmp_path: Path) -> None:
    """Verify files exceeding max_file_size_bytes are rejected."""
    large_file = tmp_path / "large.pdf"
    large_file.write_bytes(b"%PDF-1.4\n" + b"A" * 2000 + b"\n%%EOF\n")

    config = IngestionConfig(
        storage_root=tmp_path / "storage",
        max_file_size_bytes=500,  # Enforce tiny 500 byte limit
    )
    service = DocumentIngestionService(config=config)

    with pytest.raises(IngestionError, match="exceeds maximum allowable limit"):
        service.ingest_file(large_file)


def test_empty_and_missing_file_rejection(tmp_path: Path) -> None:
    """Verify 0-byte files and missing file paths raise IngestionError."""
    service = DocumentIngestionService()

    # Missing file
    with pytest.raises(IngestionError, match="does not exist"):
        service.ingest_file(tmp_path / "non_existent.pdf")

    # Empty file
    empty_file = tmp_path / "empty.pdf"
    empty_file.write_bytes(b"")
    with pytest.raises(IngestionError, match="Cannot ingest empty file"):
        service.ingest_file(empty_file)


def test_disallowed_mime_type_rejection(tmp_path: Path) -> None:
    """Verify files with unsupported or disallowed signatures are rejected."""
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Hello plain text")

    service = DocumentIngestionService()
    with pytest.raises(
        IngestionError, match="integrity validation failed|Unrecognized file signature"
    ):
        service.ingest_file(txt_file)


def test_ingest_document_tool_direct(tmp_path: Path) -> None:
    """Verify IngestDocumentTool direct execution, validation, and custom storage/db options."""
    from docagent.document_intelligence.tools.ingest_tool import IngestDocumentTool

    tool = IngestDocumentTool()

    # Missing source_path
    with pytest.raises(ValueError, match="Parameter 'source_path' is required"):
        tool.execute({"source_path": ""})

    # Ingestion with custom storage root and db path
    pdf_file = create_minimal_digital_pdf(tmp_path / "report.pdf")
    custom_storage = tmp_path / "custom_storage"
    custom_db = tmp_path / "custom.db"

    out = tool.execute(
        {
            "source_path": str(pdf_file),
            "original_filename": "final_report.pdf",
            "storage_root": str(custom_storage),
            "db_path": str(custom_db),
            "metadata": {"user": "analyst"},
        }
    )

    assert out["document"]["original_filename"] == "final_report.pdf"
    assert out["is_duplicate"] is False
    assert Path(out["document"]["storage_path"]).exists()

    # Verify document record was persisted in custom_db
    repo = SQLiteTaskRepository(custom_db)
    doc_record = repo.get_document(out["document"]["document_id"])
    assert doc_record is not None
    assert doc_record.original_filename == "final_report.pdf"
