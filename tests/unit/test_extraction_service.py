"""Unit tests for Document Extraction Service and Persistence (Phase 2B)."""

import json
from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_mixed_pdf,
    create_structured_digital_pdf,
)

from docagent.document_intelligence.config import ExtractionConfig
from docagent.document_intelligence.extraction.models import (
    DocumentExtractionResult,
    ExtractionStatus,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.persistence.sqlite_repository import SQLiteTaskRepository


def test_extraction_service_end_to_end_digital(tmp_path: Path) -> None:
    """Verify full extraction pipeline runs on digital PDF and persists artifacts and DB records."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    db_path = tmp_path / "docagent.db"
    repo = SQLiteTaskRepository(db_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(
        config=config,
        repository=repo,
        ocr_adapter=MockOCRAdapter(),
    )

    doc_id = "test_doc_001"
    result = service.extract_document(pdf_path, document_id=doc_id)

    assert result.document_id == doc_id
    assert result.status == ExtractionStatus.SUCCESS
    assert result.page_count == 2
    assert result.total_blocks > 0
    assert result.total_tables >= 1

    # Verify JSON artifact was written atomically to disk
    artifact_path = tmp_path / "extractions" / f"{doc_id}.json"
    assert artifact_path.exists()
    saved_data = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert saved_data["document_id"] == doc_id
    assert saved_data["page_count"] == 2

    # Verify roundtrip deserialization into DocumentExtractionResult
    loaded_result = DocumentExtractionResult.model_validate(saved_data)
    assert loaded_result.document_id == doc_id
    assert len(loaded_result.pages) == 2

    # Verify SQLite database record
    record = repo.get_document_extraction_by_doc_id(doc_id)
    assert record is not None
    assert record.document_id == doc_id
    assert record.status == "success"
    assert record.page_count == 2
    assert record.total_blocks == result.total_blocks
    assert record.total_tables == result.total_tables
    assert record.artifact_path == str(artifact_path.as_posix())

    # Lookup by extraction_id
    by_ext = repo.get_document_extraction(record.extraction_id)
    assert by_ext is not None
    assert by_ext.extraction_id == record.extraction_id


def test_extraction_service_page_range(tmp_path: Path) -> None:
    """Verify page_range parameter restricts extraction to specified page subset."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(config=config, ocr_adapter=MockOCRAdapter())

    result = service.extract_document(pdf_path, page_range=(1, 1))
    assert result.page_count == 1
    assert result.pages[0].page_number == 1


def test_extraction_service_mixed_pdf(tmp_path: Path) -> None:
    """Verify mixed PDF extraction extracts both text blocks and figures."""
    pdf_path = tmp_path / "mixed.pdf"
    create_minimal_mixed_pdf(pdf_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(config=config, ocr_adapter=MockOCRAdapter())

    result = service.extract_document(pdf_path)
    assert result.status == ExtractionStatus.SUCCESS
    assert result.page_count == 2
    # At least 1 figure on page 2
    assert result.total_figures >= 1
