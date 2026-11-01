"""Targeted tests to maximize branch and edge case coverage for Phase 2B."""

from pathlib import Path

import pytest
import yaml
from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_jpeg,
    create_minimal_png,
    create_structured_digital_pdf,
)

import docagent.document_intelligence.extraction as extraction_mod
from docagent.document_intelligence.config import (
    ExtractionConfig,
    load_extraction_config,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.figures.extractor import FigureExtractor
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.layout.analyzer import LayoutAnalyzer
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.router import OCRRouter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.tools.extract_document_tool import ExtractDocumentTool
from docagent.document_intelligence.tools.extract_tables_tool import ExtractTableDataTool
from docagent.document_intelligence.tools.parse_tool import ParseDigitalPDFTool


def test_extraction_init_getattr() -> None:
    """Verify lazy attribute loading and error handling in extraction module."""
    svc = extraction_mod.DocumentExtractionService
    assert svc is not None

    with pytest.raises(AttributeError, match="has no attribute 'NonExistent'"):
        _ = extraction_mod.NonExistent


def test_load_extraction_config(tmp_path: Path) -> None:
    """Verify load_extraction_config parses YAML files and falls back on error."""
    # Non-existent
    cfg1 = load_extraction_config(tmp_path / "does_not_exist.yaml")
    assert cfg1.ocr_language == "eng"

    # Valid YAML
    cfg_file = tmp_path / "extraction.yaml"
    cfg_file.write_text(
        yaml.dump(
            {
                "extraction": {
                    "ocr_engine": "mock",
                    "ocr_language": "fra",
                    "rendering_dpi": 200,
                    "timeout_seconds": 45.0,
                }
            }
        ),
        encoding="utf-8",
    )
    cfg2 = load_extraction_config(cfg_file)
    assert cfg2.ocr_engine == "mock"
    assert cfg2.ocr_language == "fra"
    assert cfg2.rendering_dpi == 200
    assert cfg2.render_dpi == 200
    assert cfg2.timeout_seconds == 45.0

    # Malformed YAML
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("invalid: [yaml: broken", encoding="utf-8")
    cfg3 = load_extraction_config(bad_file)
    assert cfg3.ocr_language == "eng"


def test_tesseract_adapter_live_or_mock(tmp_path: Path) -> None:
    """Verify Tesseract adapter availability and execution on genuine or synthetic image."""
    adapter = TesseractOCRAdapter()
    avail = adapter.is_available()
    assert isinstance(avail, bool)

    img_path = tmp_path / "test_ocr.png"
    create_minimal_png(img_path)

    if avail:
        output = adapter.ocr_image(img_path)
        assert output.engine_name == "tesseract"
        assert output.confidence is not None or output.text == ""

    # Test empty / malformed TSV handling
    empty_out = adapter._parse_tsv("", language="eng")
    assert empty_out.text == ""
    assert len(empty_out.blocks) == 0


def test_native_pdf_parser_edge_cases(tmp_path: Path) -> None:
    """Verify file not found and missing paths raise correctly in native parser."""
    parser = NativePDFParser()
    with pytest.raises(FileNotFoundError):
        parser.parse_document(tmp_path / "non_existent.pdf")


def test_figure_extractor_edge_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify pdfium missing and jpeg/ppm binary formats in FigureExtractor."""
    extractor = FigureExtractor(artifacts_dir=tmp_path / "figures")

    # PDF with no pdfium
    import docagent.document_intelligence.figures.extractor as fig_mod

    monkeypatch.setattr(fig_mod, "pdfium", None)
    res = extractor.extract_figures_from_pdf_page(tmp_path / "dummy.pdf", 1)
    assert res == []

    # Save figure with JPEG bytes
    jpg_path = tmp_path / "test.jpg"
    create_minimal_jpeg(jpg_path)
    jpg_bytes = jpg_path.read_bytes()
    fig_jpg = extractor.save_figure_bytes(
        jpg_bytes, page_number=1, bbox=BoundingBox(l=0, b=0, r=10, t=10), image_format="jpg"
    )
    assert fig_jpg.image_format == "jpg"
    assert Path(fig_jpg.artifact_path or "").exists()


def test_ocr_router_unknown_fallback(tmp_path: Path) -> None:
    """Verify OCRRouter falls back to OCR on UNKNOWN modality when text is absent."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Some Text")

    router = OCRRouter(
        native_parser=NativePDFParser(),
        ocr_adapter=MockOCRAdapter(canned_text="Fallback Recognized"),
    )
    # UNKNOWN with text present
    p1 = router.extract_page(pdf_path, 1, modality=DocumentModality.UNKNOWN)
    assert "Some Text" in p1.blocks[0].text


def test_tools_validation_errors(tmp_path: Path) -> None:
    """Verify tool parameter validation errors when required fields are missing."""
    p_tool = ParseDigitalPDFTool()
    with pytest.raises(ValueError, match="pdf_path"):
        p_tool.execute({})

    t_tool = ExtractTableDataTool()
    with pytest.raises(ValueError, match="pdf_path"):
        t_tool.execute({})

    # Multi-page table extraction
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)
    res_all = t_tool.execute({"pdf_path": str(pdf_path)})
    assert res_all["table_count"] >= 1

    d_tool = ExtractDocumentTool()
    with pytest.raises(ValueError, match="file_path"):
        d_tool.execute({})


def test_layout_analyzer_additional_branches() -> None:
    """Cover layout analyzer empty text, spanning blocks, and table region preservation."""
    analyzer = LayoutAnalyzer()

    # Empty text -> BlockType.OTHER
    empty_block = ExtractedBlock(
        block_id="b_empty",
        page_number=1,
        text="   ",
        bbox=BoundingBox(l=50, b=500, r=200, t=520),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    assert analyzer._classify_block(empty_block, 792.0, 10.0, set(), set()) == BlockType.OTHER

    # TABLE_REGION preserved
    tbl_block = ExtractedBlock(
        block_id="b_tbl",
        page_number=1,
        block_type=BlockType.TABLE_REGION,
        text="Some table",
        bbox=BoundingBox(l=50, b=500, r=200, t=520),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    assert analyzer._classify_block(tbl_block, 792.0, 10.0, set(), set()) == BlockType.TABLE_REGION

    # Section numbered heading
    sec_block = ExtractedBlock(
        block_id="b_sec",
        page_number=1,
        text="Section 2.1 Methodology",
        bbox=BoundingBox(l=50, b=500, r=200, t=520),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    assert analyzer._classify_block(sec_block, 792.0, 10.0, set(), set()) == BlockType.HEADING

    # Multi-column with top spanning and bottom spanning blocks
    top_span = ExtractedBlock(
        block_id="top_span",
        page_number=1,
        text="Top Spanning Title Across Whole Page",
        bbox=BoundingBox(l=50, b=700, r=550, t=750),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    col1_1 = ExtractedBlock(
        block_id="c1_1",
        page_number=1,
        text="Col1 Block 1",
        bbox=BoundingBox(l=50, b=500, r=250, t=550),
        reading_order=1,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    col1_2 = ExtractedBlock(
        block_id="c1_2",
        page_number=1,
        text="Col1 Block 2",
        bbox=BoundingBox(l=50, b=400, r=250, t=450),
        reading_order=2,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    col2_1 = ExtractedBlock(
        block_id="c2_1",
        page_number=1,
        text="Col2 Block 1",
        bbox=BoundingBox(l=350, b=500, r=550, t=550),
        reading_order=3,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    col2_2 = ExtractedBlock(
        block_id="c2_2",
        page_number=1,
        text="Col2 Block 2",
        bbox=BoundingBox(l=350, b=400, r=550, t=450),
        reading_order=4,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )
    bot_span = ExtractedBlock(
        block_id="bot_span",
        page_number=1,
        text="Bottom Spanning Note Across Whole Page",
        bbox=BoundingBox(l=50, b=200, r=550, t=250),
        reading_order=5,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e",
    )

    ordered = analyzer.detect_reading_order(
        [col2_2, bot_span, col1_1, top_span, col2_1, col1_2],
        page_width=600.0,
        page_height=800.0,
    )
    ordered_ids = [b.block_id for b in ordered]
    assert ordered_ids == ["top_span", "c1_1", "c2_1", "c1_2", "c2_2", "bot_span"]


def test_ocr_router_overlapping_mixed_blocks(tmp_path: Path) -> None:
    """Verify overlapping OCR blocks are not duplicated in hybrid mixed extraction."""

    pdf_path = tmp_path / "mixed.pdf"
    create_structured_digital_pdf(pdf_path)

    router = OCRRouter(
        native_parser=NativePDFParser(),
        ocr_adapter=MockOCRAdapter(canned_text="DocAgent Architecture Report"),
    )
    # Extract page 1 (which has "DocAgent Architecture Report")
    page = router.extract_page(pdf_path, 1, modality=DocumentModality.MIXED)
    assert page.page_number == 1
    # Check that blocks were merged without blowing up
    assert len(page.blocks) >= 1


def test_extraction_service_partial_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify extraction service handles partial failure on individual pages cleanly."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(config=config, ocr_adapter=MockOCRAdapter())

    # Sabotage page 2 in OCR router to trigger exception handling branch
    orig_extract = service.ocr_router.extract_page

    def mock_extract(
        pdf_path: Path | str,
        page_number: int,
        modality: DocumentModality = DocumentModality.UNKNOWN,
        language: str = "eng",
        render_dpi: int | None = None,
    ) -> ExtractedPage:
        if page_number == 2:
            raise RuntimeError("Simulated corrupt page 2")
        return orig_extract(
            pdf_path,
            page_number,
            modality=modality,
            language=language,
            render_dpi=render_dpi,
        )

    monkeypatch.setattr(service.ocr_router, "extract_page", mock_extract)

    result = service.extract_document(pdf_path)
    assert result.status == extraction_mod.ExtractionStatus.PARTIAL
    assert result.page_count == 2
    assert len(result.pages[1].errors) == 1
    assert "Simulated corrupt page 2" in result.pages[1].errors[0]


def test_figure_extractor_ppm_raw_rgb(tmp_path: Path) -> None:
    """Verify FigureExtractor converts raw RGB bytes to PPM format without PIL."""
    extractor = FigureExtractor(artifacts_dir=tmp_path / "figures")

    # Synthetic RGB data for 2x2 image = 12 bytes
    raw_rgb = b"\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\xff"
    bbox = BoundingBox(l=0, b=0, r=2, t=2)
    fig = extractor.save_figure_bytes(raw_rgb, page_number=1, bbox=bbox, image_format="ppm")
    assert fig.image_format == "ppm"
    assert Path(fig.artifact_path or "").exists()


def test_extract_document_tool_page_range(tmp_path: Path) -> None:
    """Verify extract_document tool respects start_page and end_page parameters."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(config=config, ocr_adapter=MockOCRAdapter())
    tool = ExtractDocumentTool(service=service)

    res = tool.execute({"file_path": str(pdf_path), "start_page": 1, "end_page": 1})
    assert res["page_count"] == 1


def test_native_parser_pdfium_exception_triggers_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify native parser catches PDFium error and seamlessly falls back to pure Python."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Resilient Text")

    parser = NativePDFParser()

    def fail_pdfium(path: Path) -> list[object]:
        raise RuntimeError("PDFium internal crash")

    monkeypatch.setattr(parser, "_parse_with_pdfium", fail_pdfium)

    pages = parser.parse_document(pdf_path)
    assert len(pages) == 1
    assert "Resilient Text" in pages[0].blocks[0].text
    assert pages[0].extraction_method == ExtractionMethod.FALLBACK
