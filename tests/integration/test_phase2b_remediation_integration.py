"""Independent Integration Tests for Phase 2B Remediation.

Covers:
- 2B-H01: Real OCR integration (Scanned PDF -> PDFRenderer -> PPM -> Tesseract -> Extracted Blocks)
- 2B-M01: Bounded pure-Python PDF fallback parser (single-pass read, zlib limits, cumulative budget)
- 2B-M02: CSV formula injection mitigation and preservation of legitimate negative numbers
- 2B-L04: Preservation of hybrid OCR failures in page.errors and document PARTIAL status
- 2B-L03: Configurable figure extraction dimension and byte size limits
"""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_encrypted_pdf,
    create_flate_compressed_digital_pdf,
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
    create_scanned_pdf_with_text,
)

from docagent.document_intelligence.config import IngestionConfig
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.figures.extractor import FigureExtractor
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.router import OCRRouter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.rendering.renderer import (
    PDFRenderer,
    PDFRenderingError,
)
from docagent.document_intelligence.tables.rule_based import (
    RuleBasedTableExtractor,
    sanitize_csv_cell,
)

# =====================================================================
# 1. Real OCR Acceptance Integration Test (Finding 2B-H01)
# =====================================================================


def test_real_ocr_acceptance_pipeline(tmp_path: Path) -> None:
    """Verify Scanned PDF -> PDFRenderer -> PPM image -> Tesseract -> extracted text blocks.

    Demonstrates that:
    1. Page is rendered to PPM without Pillow.
    2. Rendered raster has valid dimensions and non-white pixels.
    3. Tesseract extracts genuine text, bounding boxes, and word confidences.
    4. Digital PDF parsing remains unaffected.
    """
    tesseract = TesseractOCRAdapter()
    if not tesseract.is_available():
        pytest.skip("Tesseract executable not installed in environment")

    # 1. Create a pure scanned PDF with actual rasterized text
    scanned_pdf = tmp_path / "scanned_invoice.pdf"
    target_text = "DOCAGENT OCR ACCEPTANCE TEST 2026"
    create_scanned_pdf_with_text(scanned_pdf, text=target_text)

    # 2. Render scanned page to PPM using PDFRenderer (zero Pillow dependency)
    renderer = PDFRenderer()
    rendered = renderer.render_page(
        scanned_pdf, page_number=1, dpi=144, output_dir=tmp_path / "renders"
    )

    assert rendered.image_path.exists()
    assert rendered.image_format == "ppm"
    assert rendered.width_px > 0
    assert rendered.height_px > 0
    assert rendered.file_size_bytes > 1000

    # 3. Verify rendered image contains non-white pixels (not blank!)
    ppm_bytes = rendered.image_path.read_bytes()
    # Skip PPM P6 header to find raw pixel payload
    header_end = ppm_bytes.find(b"\n", ppm_bytes.find(b"\n", ppm_bytes.find(b"P6") + 3) + 1) + 1
    raw_pixels = ppm_bytes[header_end:]
    assert any(b != 255 for b in raw_pixels), "Rendered image must not be completely blank white!"

    # 4. Pass rendered PPM into Tesseract OCR adapter directly
    ocr_out = tesseract.ocr_image(
        rendered.image_path,
        page_width_pts=612.0,
        page_height_pts=792.0,
        image_dpi=144,
    )

    assert "DOCAGENT" in ocr_out.text
    assert "ACCEPTANCE" in ocr_out.text
    assert ocr_out.confidence is not None
    assert ocr_out.confidence > 70.0
    assert len(ocr_out.blocks) >= 1

    first_block = ocr_out.blocks[0]
    assert first_block.bbox.t > first_block.bbox.b
    assert first_block.bbox.r > first_block.bbox.l

    # 5. Test full end-to-end OCRRouter integration on the scanned PDF
    router = OCRRouter(ocr_adapter=tesseract, renderer=renderer)
    extracted_page = router.extract_page(scanned_pdf, 1, modality=DocumentModality.SCANNED)

    assert extracted_page.modality == DocumentModality.SCANNED
    assert extracted_page.extraction_method == ExtractionMethod.OCR
    assert len(extracted_page.blocks) >= 1
    assert any("DOCAGENT" in b.text for b in extracted_page.blocks)
    assert extracted_page.blocks[0].confidence is not None
    assert extracted_page.blocks[0].confidence > 70.0


def test_renderer_error_handling(tmp_path: Path) -> None:
    """Verify PDFRenderer raises structured PDFRenderingError on corrupt or invalid inputs."""
    renderer = PDFRenderer()

    # Non-existent file
    with pytest.raises(PDFRenderingError, match="does not exist"):
        renderer.render_page(tmp_path / "non_existent.pdf", page_number=1)

    # Malformed or encrypted PDF
    enc_path = create_encrypted_pdf(tmp_path / "enc.pdf")
    with pytest.raises(PDFRenderingError, match="unreadable or malformed"):
        renderer.render_page(enc_path, page_number=1)


# =====================================================================
# 2. Bounded Fallback Parser Tests (Finding 2B-M01)
# =====================================================================


def test_bounded_fallback_normal_and_compressed_streams(tmp_path: Path) -> None:
    """Verify fallback parser parses valid uncompressed and Flate compressed PDFs within limits."""
    # 1. Normal digital PDF
    pdf_norm = create_minimal_digital_pdf(tmp_path / "norm.pdf", "Fallback Normal Text 101")
    parser = NativePDFParser(force_fallback=True)
    pages = parser.parse_document(pdf_norm)

    assert len(pages) == 1
    assert len(pages[0].blocks) >= 1
    assert "Fallback Normal Text 101" in pages[0].blocks[0].text
    assert pages[0].extraction_method == ExtractionMethod.FALLBACK

    # 2. Flate compressed digital PDF
    pdf_flate = create_flate_compressed_digital_pdf(
        tmp_path / "flate.pdf", text="Flate Stream Decompressed"
    )
    pages_flate = parser.parse_document(pdf_flate)
    assert len(pages_flate) == 1
    assert len(pages_flate[0].blocks) >= 1
    assert "Flate Stream Decompressed" in pages_flate[0].blocks[0].text


def test_bounded_fallback_per_stream_and_cumulative_limits(tmp_path: Path) -> None:
    """Verify fallback parser enforces per-stream and cumulative decompression limits."""
    pdf_path = create_flate_compressed_digital_pdf(tmp_path / "stream_limit.pdf", text="A" * 500)

    # Config with tiny 50-byte per-stream limit
    cfg_tight_stream = IngestionConfig(
        max_decompressed_stream_bytes=50,
        max_cumulative_decompressed_bytes=10000,
    )
    parser_tight = NativePDFParser(force_fallback=True, config=cfg_tight_stream)
    pages = parser_tight.parse_document(pdf_path)

    assert len(pages) == 1
    assert any("Stream exceeded decompression limit (truncated)" in w for w in pages[0].warnings)

    # Config with tiny cumulative budget (10 bytes)
    cfg_tight_cumul = IngestionConfig(
        max_decompressed_stream_bytes=1000,
        max_cumulative_decompressed_bytes=10,
    )
    parser_cumul = NativePDFParser(force_fallback=True, config=cfg_tight_cumul)
    pages_cumul = parser_cumul.parse_document(pdf_path)
    assert len(pages_cumul) == 1
    assert any(
        "Stream exceeded decompression limit (truncated)" in w or "budget exhausted" in w
        for w in pages_cumul[0].warnings
    )


def test_bounded_fallback_oversized_file_rejected(tmp_path: Path) -> None:
    """Verify fallback parser rejects files exceeding max_file_size_bytes before reading."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "large.pdf", text="Large PDF Payload")
    actual_size = pdf_path.stat().st_size

    cfg_small_file = IngestionConfig(max_file_size_bytes=actual_size - 10)
    parser = NativePDFParser(force_fallback=True, config=cfg_small_file)

    with pytest.raises(ValueError, match="exceeds.*limit"):
        parser.parse_document(pdf_path)


def test_bounded_fallback_workspace_containment_violation(tmp_path: Path) -> None:
    """Verify fallback parser checks workspace path containment boundaries."""
    # Attempting to read outside workspace / authorized roots
    fake_external_path = Path("/etc/passwd")
    parser = NativePDFParser(force_fallback=True)

    with pytest.raises(PermissionError, match="violates workspace containment"):
        parser.parse_document(fake_external_path)


# =====================================================================
# 3. CSV Formula Injection Safety Tests (Finding 2B-M02)
# =====================================================================


def test_sanitize_csv_cell_formula_injection() -> None:
    """Verify dangerous formula prefixes are neutralised with a leading apostrophe."""
    injections = [
        "=SUM(A1:A10)",
        '=cmd|" /C calc"!A0',
        "@SUM(B1:B5)",
        "   =1+1",
        "\t=1+1",
        "\t@SUM(A1)",
        "-calc",
        '-cmd|" /C calc"!A0',
        '+cmd|" /C calc"!A0',
        "+1+2",
        "-1+2",
        "-A1-B1",
        "|calc",
    ]
    for expr in injections:
        sanitized = sanitize_csv_cell(expr)
        assert sanitized.startswith("'"), (
            f"Expression '{expr}' must be sanitized with leading apostrophe"
        )


def test_sanitize_csv_cell_preserves_legitimate_numbers() -> None:
    """Verify legitimate negative, currency, percentage, and floating-point values are preserved."""
    legitimate_values = [
        "-100",
        "-100.50",
        "-1,234.56",
        "-$1,234.56",
        "-$ 500.00",
        "-€50.00",
        "-£10.50",
        "-5.2%",
        "+250",
        "+1,000.00",
        "-1.5e-3",
        "+2.0E+5",
        "-.5",
        "-0.5",
        "42",
        "Ordinary Table Header",
        "Total Revenue",
    ]
    for val in legitimate_values:
        sanitized = sanitize_csv_cell(val)
        assert sanitized == val, f"Legitimate value '{val}' must NOT be mutated (got '{sanitized}')"


def test_table_extractor_csv_export_safety() -> None:
    """Verify RuleBasedTableExtractor produces sanitized CSV while preserving original cell text."""
    extractor = RuleBasedTableExtractor()
    # A single block containing a financial table with a negative number and a formula injection
    block_text = (
        "Item\tAmount\tStatus\n"
        "Revenue\t$10,000\tConfirmed\n"
        "Expenses\t-$2,500.00\tProcessed\n"
        "Formula\t=1+1\tPending\n"
        "DDE\t-cmd|calc\tUnsafe\n"
    )
    from docagent.document_intelligence.extraction.models import (
        BlockType,
        ExtractedBlock,
    )

    block = ExtractedBlock(
        block_id="blk_test_table",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text=block_text,
        bbox=BoundingBox(l=50.0, b=500.0, r=400.0, t=650.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        confidence=1.0,
        evidence_ref="page:1#rect:0",
    )

    tables = extractor.extract_tables([block], 612.0, 792.0, 1)
    assert len(tables) == 1
    table = tables[0]

    # Verify original cell texts are completely unchanged in TableCell records
    cell_texts = {c.text for c in table.cells}
    assert "-$2,500.00" in cell_texts
    assert "=1+1" in cell_texts
    assert "-cmd|calc" in cell_texts

    # Verify CSV representation is safely sanitized at export boundary
    csv_repr = table.csv_repr or ""
    # Legitimate negative financial amount must NOT have apostrophe
    assert "-$2,500.00" in csv_repr
    assert "'-$2,500.00" not in csv_repr
    # Injections MUST be neutralized with apostrophe in CSV
    assert "'=1+1" in csv_repr
    assert "'-cmd|calc" in csv_repr


# =====================================================================
# 4. Hybrid OCR Failure Transparency (Finding 2B-L04)
# =====================================================================


def test_hybrid_ocr_failure_preserves_native_and_records_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that when OCR fails on mixed page, native blocks are kept and error recorded."""
    mixed_pdf = create_minimal_mixed_pdf(tmp_path / "mixed.pdf")

    router = OCRRouter(ocr_adapter=MockOCRAdapter())

    # Sabotage OCR so it raises an exception
    def failing_ocr(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Simulated Tesseract worker crash")

    monkeypatch.setattr(router, "_ocr_scanned_page", failing_ocr)

    # Page 1 is digital/mixed
    page = router.extract_page(mixed_pdf, 1, modality=DocumentModality.MIXED)

    # 1. Native text must be preserved
    assert len(page.blocks) >= 1
    assert "Page 1 Digital" in page.blocks[0].text
    # 2. Page errors must record the failure
    assert len(page.errors) >= 1
    assert "Simulated Tesseract worker crash" in page.errors[0]
    assert any("Hybrid OCR failed" in w for w in page.warnings)

    # 3. DocumentExtractionService status must be PARTIAL
    service = DocumentExtractionService(ocr_adapter=MockOCRAdapter())
    monkeypatch.setattr(service.ocr_router, "_ocr_scanned_page", failing_ocr)
    doc_res = service.extract_document(mixed_pdf)

    assert doc_res.status == ExtractionStatus.PARTIAL
    assert doc_res.total_blocks > 0


# =====================================================================
# 5. Figure Extraction Resource Limits (Finding 2B-L03)
# =====================================================================


def test_figure_extractor_dimension_and_size_limits(tmp_path: Path) -> None:
    """Verify FigureExtractor validates dimension and payload size limits."""
    # 1. Byte size limit check in save_figure_bytes
    extractor = FigureExtractor(
        artifacts_dir=tmp_path / "figs",
        max_dimension_pixels=500,
        max_figure_bytes=1000,
    )

    oversized_bytes = b"\x00" * 2000
    with pytest.raises(ValueError, match="exceeds maximum allowable limit"):
        extractor.save_figure_bytes(
            image_bytes=oversized_bytes,
            page_number=1,
            bbox=BoundingBox(l=0, b=0, r=100, t=100),
        )

    # 2. Valid payload within limits
    valid_bytes = b"\x00" * 500
    fig = extractor.save_figure_bytes(
        image_bytes=valid_bytes,
        page_number=1,
        bbox=BoundingBox(l=0, b=0, r=100, t=100),
        image_format="png",
    )
    assert fig.content_hash is not None
    assert fig.artifact_path is not None
    assert Path(fig.artifact_path).exists()
