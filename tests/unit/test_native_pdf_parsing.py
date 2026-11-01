"""Unit tests for Native PDF Parsing engine (Phase 2B)."""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_scanned_pdf,
    create_structured_digital_pdf,
)

from docagent.document_intelligence.extraction.models import (
    ExtractionMethod,
)
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser


def test_parse_digital_pdf_single_page(tmp_path: Path) -> None:
    """Verify digital PDF text, bounding boxes, spans, and reading order are extracted."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Hello DocAgent Digital")

    parser = NativePDFParser()
    page = parser.parse_page(pdf_path, page_number=1)

    assert page.page_number == 1
    assert page.width_pts == 612.0
    assert page.height_pts == 792.0
    assert len(page.blocks) >= 1

    first_block = page.blocks[0]
    assert "Hello DocAgent Digital" in first_block.text
    assert first_block.bbox.l >= 0.0
    assert first_block.bbox.r > first_block.bbox.l
    assert first_block.bbox.t > first_block.bbox.b
    assert first_block.reading_order == 0
    assert first_block.extraction_method in (ExtractionMethod.NATIVE_PDF, ExtractionMethod.FALLBACK)
    assert first_block.evidence_ref.startswith("page:1#")


def test_parse_structured_document(tmp_path: Path) -> None:
    """Verify multi-page structured document extraction."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    parser = NativePDFParser()
    pages = parser.parse_document(pdf_path)

    assert len(pages) == 2
    assert pages[0].page_number == 1
    assert pages[1].page_number == 2

    p1_text = " ".join(b.text for b in pages[0].blocks)
    assert "Overview" in p1_text
    assert "Quarter" in p1_text

    p2_text = " ".join(b.text for b in pages[1].blocks)
    assert "Technical Performance" in p2_text


def test_parse_scanned_pdf_yields_zero_text(tmp_path: Path) -> None:
    """Verify scanned PDF returns empty blocks from native digital parser."""
    pdf_path = tmp_path / "scanned.pdf"
    create_minimal_scanned_pdf(pdf_path)

    parser = NativePDFParser()
    page = parser.parse_page(pdf_path, page_number=1)

    assert page.page_number == 1
    # Scanned PDF has no font text streams
    assert len(page.blocks) == 0


def test_parse_invalid_page_number_raises(tmp_path: Path) -> None:
    """Verify requesting page out of bounds raises ValueError."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path)

    parser = NativePDFParser()
    with pytest.raises(ValueError, match="out of range"):
        parser.parse_page(pdf_path, page_number=0)

    with pytest.raises(ValueError, match="out of range"):
        parser.parse_page(pdf_path, page_number=999)


def test_fallback_pure_python_parser(tmp_path: Path) -> None:
    """Verify fallback parser executes when force_fallback is True."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Fallback Extracted Text")

    parser = NativePDFParser(force_fallback=True)
    page = parser.parse_page(pdf_path, page_number=1)

    assert page.page_number == 1
    assert len(page.blocks) >= 1
    assert "Fallback Extracted Text" in page.blocks[0].text
    assert page.blocks[0].extraction_method == ExtractionMethod.FALLBACK


def test_fallback_stream_count_limit(tmp_path: Path) -> None:
    """Verify fallback parser halts stream inspection when max_inspected_streams is reached."""
    from docagent.document_intelligence.config import IngestionConfig

    pdf_path = tmp_path / "stream_count.pdf"
    create_structured_digital_pdf(pdf_path)

    cfg = IngestionConfig(max_inspected_streams=1)
    parser = NativePDFParser(force_fallback=True, config=cfg)
    pages = parser.parse_document(pdf_path)
    assert len(pages) == 2
    assert any("Maximum stream inspection limit reached" in w for w in pages[0].warnings)


def test_fallback_time_limit_reached(tmp_path: Path) -> None:
    """Verify fallback parser halts stream inspection when time limit is exceeded."""
    from docagent.document_intelligence.config import IngestionConfig

    pdf_path = tmp_path / "time_limit.pdf"
    create_structured_digital_pdf(pdf_path)

    cfg = IngestionConfig(max_inspection_time_seconds=0.000001)
    parser = NativePDFParser(force_fallback=True, config=cfg)
    pages = parser.parse_document(pdf_path)
    assert len(pages) == 2
    assert any("Parsing inspection time limit reached" in w for w in pages[0].warnings)
