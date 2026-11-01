"""Unit tests for OCR Adapters and Routing Engine (Phase 2B)."""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
    create_minimal_png,
    create_minimal_scanned_pdf,
)

from docagent.document_intelligence.extraction.models import (
    ExtractionMethod,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.router import OCRRouter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser


def test_mock_ocr_adapter(tmp_path: Path) -> None:
    """Verify MockOCRAdapter produces structured OCR lines, words, and confidences."""
    img_path = tmp_path / "sample.png"
    create_minimal_png(img_path)

    adapter = MockOCRAdapter(canned_text="Mocked Header Mocked Body Paragraph")
    output = adapter.ocr_image(img_path)

    assert output.engine_name == "mock_ocr"
    assert "Mocked Header" in output.text
    assert len(output.blocks) >= 1
    assert output.confidence is not None
    assert output.confidence >= 90.0

    # Test word-level detail
    first_block = output.blocks[0]
    assert len(first_block.lines) >= 1
    assert len(first_block.lines[0].words) >= 1
    word = first_block.lines[0].words[0]
    assert word.confidence >= 90.0


def test_tesseract_tsv_parsing() -> None:
    """Verify TSV output from Tesseract is parsed with genuine confidence and bbox scaling."""
    tsv_content = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "1\t1\t0\t0\t0\t0\t0\t0\t612\t792\t-1\t\n"
        "2\t1\t1\t0\t0\t0\t50\t50\t200\t100\t-1\t\n"
        "3\t1\t1\t1\t0\t0\t50\t50\t200\t100\t-1\t\n"
        "4\t1\t1\t1\t1\t0\t50\t50\t200\t20\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t50\t50\t80\t20\t95.5\tTesseract\n"
        "5\t1\t1\t1\t1\t2\t140\t50\t110\t20\t92.0\tExtracted\n"
    )
    adapter = TesseractOCRAdapter()
    output = adapter._parse_tsv(
        tsv_text=tsv_content,
        language="eng",
        page_width_pts=612.0,
        page_height_pts=792.0,
        image_dpi=150,
    )

    assert output.text == "Tesseract Extracted"
    assert output.confidence == pytest.approx(93.75, abs=0.1)
    assert len(output.blocks) == 1

    blk = output.blocks[0]
    assert len(blk.lines) >= 1
    # Check transformed coordinates (150 DPI to 72 DPI PDF points)
    # left = 50 * (72 / 150) = 24.0
    first_word = blk.lines[0].words[0]
    assert first_word.bbox.l == pytest.approx(50.0 * (72.0 / 150.0), abs=0.1)
    assert first_word.bbox.t > first_word.bbox.b


def test_ocr_router_digital_routes_to_native(tmp_path: Path) -> None:
    """Verify digital PDF page is routed directly to native parser without OCR overhead."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Pure Digital Text")

    router = OCRRouter(
        native_parser=NativePDFParser(),
        ocr_adapter=MockOCRAdapter(),
    )
    page = router.extract_page(pdf_path, page_number=1, modality=DocumentModality.DIGITAL)

    assert page.page_number == 1
    assert page.extraction_method == ExtractionMethod.NATIVE_PDF
    assert "Pure Digital Text" in page.blocks[0].text
    assert page.engine_name.startswith("pypdfium2") or page.engine_name.startswith("pure_python")


def test_ocr_router_scanned_routes_to_ocr(tmp_path: Path) -> None:
    """Verify scanned PDF page is rendered and routed to OCR adapter."""
    pdf_path = tmp_path / "scanned.pdf"
    create_minimal_scanned_pdf(pdf_path)

    router = OCRRouter(
        native_parser=NativePDFParser(),
        ocr_adapter=MockOCRAdapter(canned_text="Scanned Page Recognized"),
    )
    page = router.extract_page(pdf_path, page_number=1, modality=DocumentModality.SCANNED)

    assert page.page_number == 1
    assert page.extraction_method == ExtractionMethod.OCR
    assert "mock_ocr" in page.engine_name
    assert len(page.blocks) >= 1
    assert "Scanned Page Recognized" in page.blocks[0].text


def test_ocr_router_mixed_merges_native_and_ocr(tmp_path: Path) -> None:
    """Verify mixed page merges native text with OCR on image regions without duplicating."""
    pdf_path = tmp_path / "mixed.pdf"
    create_minimal_mixed_pdf(pdf_path)

    router = OCRRouter(
        native_parser=NativePDFParser(),
        ocr_adapter=MockOCRAdapter(canned_text="OCR Supplementary Text"),
    )

    # Page 1 of mixed pdf is digital
    p1 = router.extract_page(pdf_path, page_number=1, modality=DocumentModality.MIXED)
    assert p1.page_number == 1
    assert len(p1.blocks) >= 1

    # Page 2 of mixed pdf is scanned
    p2 = router.extract_page(pdf_path, page_number=2, modality=DocumentModality.MIXED)
    assert p2.page_number == 2
    assert len(p2.blocks) >= 1
    assert "OCR Supplementary Text" in p2.blocks[0].text
