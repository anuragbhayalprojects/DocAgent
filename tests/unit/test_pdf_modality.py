"""Unit Tests for PDF Modality Detection and Deep Structural Inspection."""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_empty_content_page_pdf,
    create_encrypted_pdf,
    create_flate_compressed_digital_pdf,
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
    create_minimal_scanned_pdf,
    create_page_with_text_and_image_pdf,
    create_unsupported_filter_pdf,
)

from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.tools.inspect_pdf_tool import InspectPDFTool


def test_detect_pure_digital_pdf(tmp_path: Path) -> None:
    """Verify single-page digital PDF is classified as DIGITAL modality."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "digital.pdf", text="Digital Sample")
    result = PDFModalityDetector.inspect_pdf(pdf_path)

    assert result.is_valid_format is True
    assert result.is_encrypted is False
    assert result.is_readable is True
    assert result.page_count == 1
    assert result.modality == DocumentModality.DIGITAL
    assert len(result.pages) == 1
    assert result.pages[0].has_text is True
    assert result.pages[0].modality == DocumentModality.DIGITAL
    assert result.pages[0].width_pts == 612.0
    assert result.pages[0].height_pts == 792.0


def test_detect_pure_scanned_pdf(tmp_path: Path) -> None:
    """Verify image-only PDF with zero text streams is classified as SCANNED modality."""
    pdf_path = create_minimal_scanned_pdf(tmp_path / "scanned.pdf")
    result = PDFModalityDetector.inspect_pdf(pdf_path)

    assert result.is_valid_format is True
    assert result.is_encrypted is False
    assert result.is_readable is True
    assert result.page_count == 1
    assert result.modality == DocumentModality.SCANNED
    assert len(result.pages) == 1
    assert result.pages[0].has_text is False
    assert result.pages[0].has_images is True
    assert result.pages[0].modality == DocumentModality.SCANNED


def test_detect_mixed_pdf_modality(tmp_path: Path) -> None:
    """Verify composite PDF with digital page and scanned page is classified as MIXED."""
    pdf_path = create_minimal_mixed_pdf(tmp_path / "mixed.pdf")
    result = PDFModalityDetector.inspect_pdf(pdf_path)

    assert result.is_valid_format is True
    assert result.is_encrypted is False
    assert result.is_readable is True
    assert result.page_count == 2
    assert result.modality == DocumentModality.MIXED

    # Page 1: Digital
    p1 = result.pages[0]
    assert p1.page_number == 1
    assert p1.has_text is True
    assert p1.modality == DocumentModality.DIGITAL
    assert p1.rotation == 0

    # Page 2: Scanned with 90 degree rotation
    p2 = result.pages[1]
    assert p2.page_number == 2
    assert p2.has_images is True
    assert p2.modality == DocumentModality.SCANNED
    assert p2.rotation == 90
    assert p2.width_pts == 595.0
    assert p2.height_pts == 842.0


def test_detect_encrypted_pdf(tmp_path: Path) -> None:
    """Verify password-protected PDF is detected and marked unreadable without credentials."""
    pdf_path = create_encrypted_pdf(tmp_path / "encrypted.pdf")
    result = PDFModalityDetector.inspect_pdf(pdf_path)

    assert result.is_valid_format is True
    assert result.is_encrypted is True
    assert result.is_readable is False
    assert "encrypted" in (result.error_message or "").lower()


def test_inspect_pdf_tool_execution(tmp_path: Path) -> None:
    """Verify InspectPDFTool dispatches properly and returns structured JSON."""
    import pytest

    pdf_path = create_minimal_digital_pdf(tmp_path / "test.pdf")
    tool = InspectPDFTool()

    output = tool.execute({"pdf_path": str(pdf_path)})

    assert output["detected_format"] == "pdf"
    assert output["page_count"] == 1
    assert output["modality"] == DocumentModality.DIGITAL.value
    assert len(output["pages"]) == 1

    with pytest.raises(ValueError, match="Parameter 'pdf_path' is required"):
        tool.execute({"pdf_path": ""})


def test_pdf_modality_detector_edge_cases(tmp_path: Path) -> None:
    """Verify non-existent files, non-PDF files, and fallback /Pages count estimation."""
    # 1. Non-existent file
    res_missing = PDFModalityDetector.inspect_pdf(tmp_path / "missing.pdf")
    assert res_missing.is_valid_format is False
    assert "not found" in (res_missing.error_message or "").lower()

    # 2. File not starting with %PDF-
    bad_magic = tmp_path / "bad_magic.pdf"
    bad_magic.write_bytes(b"NOT_A_PDF_STREAM")
    res_bad = PDFModalityDetector.inspect_pdf(bad_magic)
    assert res_bad.is_valid_format is False
    assert "Invalid magic bytes" in (res_bad.error_message or "")

    # 3. Fallback /Pages count with text stream
    fallback_pdf = tmp_path / "fallback.pdf"
    fallback_pdf.write_bytes(
        b"%PDF-1.4\n"
        b"<< /Type /Pages /Count 3 >>\n"
        b"stream\nBT /F1 12 Tf (Some text) Tj ET\nendstream\n"
        b"%%EOF\n"
    )
    res_fb = PDFModalityDetector.inspect_pdf(fallback_pdf)
    assert res_fb.page_count == 3
    assert res_fb.modality == DocumentModality.DIGITAL
    assert len(res_fb.pages) == 3


def test_detect_flate_compressed_digital_pdf(tmp_path: Path) -> None:
    """Verify PDF with FlateDecode-compressed stream is decompressed and classified as DIGITAL."""
    pdf_path = create_flate_compressed_digital_pdf(
        tmp_path / "flate.pdf", text="Decompressed Content"
    )
    res = PDFModalityDetector.inspect_pdf(pdf_path)

    assert res.is_valid_format is True
    assert res.is_readable is True
    assert res.page_count == 1
    assert res.modality == DocumentModality.DIGITAL
    assert res.pages[0].has_text is True
    assert res.pages[0].modality == DocumentModality.DIGITAL


def test_detect_text_and_image_on_same_page_is_mixed(tmp_path: Path) -> None:
    """Verify single page with both native text and an image XObject is classified as MIXED."""
    pdf_path = create_page_with_text_and_image_pdf(tmp_path / "page_mixed.pdf")
    res = PDFModalityDetector.inspect_pdf(pdf_path)

    assert res.is_valid_format is True
    assert res.page_count == 1
    assert res.modality == DocumentModality.MIXED
    assert res.pages[0].has_text is True
    assert res.pages[0].has_images is True
    assert res.pages[0].modality == DocumentModality.MIXED


def test_detect_unsupported_filter_is_unknown(tmp_path: Path) -> None:
    """Verify PDF with unsupported stream filter is classified as UNKNOWN."""
    pdf_path = create_unsupported_filter_pdf(tmp_path / "unsupported_filter.pdf")
    res = PDFModalityDetector.inspect_pdf(pdf_path)

    assert res.is_valid_format is True
    assert res.page_count == 1
    assert res.modality == DocumentModality.UNKNOWN
    assert res.pages[0].modality == DocumentModality.UNKNOWN
    assert res.pages[0].has_unsupported_filters is True


def test_detect_empty_content_page_is_unknown(tmp_path: Path) -> None:
    """Verify empty PDF page with no text or images is classified as UNKNOWN, never DIGITAL."""
    pdf_path = create_empty_content_page_pdf(tmp_path / "empty_page.pdf")
    res = PDFModalityDetector.inspect_pdf(pdf_path)

    assert res.is_valid_format is True
    assert res.page_count == 1
    assert res.modality == DocumentModality.UNKNOWN
    assert res.pages[0].modality == DocumentModality.UNKNOWN


def test_bounded_file_size_exceeded_rejected(tmp_path: Path) -> None:
    """Verify oversized PDF is rejected before whole-file loading per 2A-L03."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "large.pdf")
    # Set limit to 10 bytes (smaller than the file)
    res = PDFModalityDetector.inspect_pdf(pdf_path, max_file_size_bytes=10)

    assert res.is_valid_format is False
    assert res.is_readable is False
    assert "exceeds maximum allowable limit" in (res.error_message or "")


def test_empty_pdf_file_rejected(tmp_path: Path) -> None:
    """Verify 0-byte file is cleanly rejected."""
    empty_path = tmp_path / "empty.pdf"
    empty_path.write_bytes(b"")
    res = PDFModalityDetector.inspect_pdf(empty_path)

    assert res.is_valid_format is False
    assert "empty (0 bytes)" in (res.error_message or "")


def test_pdf_nonexistent_or_directory_rejected(tmp_path: Path) -> None:
    """Verify nonexistent path and directory path are handled cleanly."""
    res1 = PDFModalityDetector.inspect_pdf(tmp_path / "does_not_exist.pdf")
    assert res1.is_valid_format is False
    assert "File not found" in (res1.error_message or "")

    dir_path = tmp_path / "some_dir"
    dir_path.mkdir()
    res2 = PDFModalityDetector.inspect_pdf(dir_path)
    assert res2.is_valid_format is False
    assert "Path is not a regular file" in (res2.error_message or "")


def test_decompressed_stream_limit_exceeded(tmp_path: Path) -> None:
    """Verify stream decompression exceeding max_decompressed_stream_bytes is handled."""
    pdf_path = create_flate_compressed_digital_pdf(tmp_path / "flate.pdf")
    # Provide a very tiny decompression limit (e.g. 5 bytes)
    res = PDFModalityDetector.inspect_pdf(pdf_path, max_decompressed_stream_bytes=5)
    assert res.is_valid_format is True
    # Stream decompression exceeded limit, so truncated note is recorded
    assert any(
        "exceeded decompression limit" in note for p in res.pages for note in p.inspection_notes
    )


def test_cumulative_decompression_budget_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify document-wide cumulative decompression budget limits further decompression (5.1)."""
    from docagent.document_intelligence.config import IngestionConfig

    # Set cumulative budget to 10 bytes
    monkeypatch.setattr(
        "docagent.document_intelligence.identification.modality.load_ingestion_config",
        lambda: IngestionConfig(
            max_cumulative_decompressed_bytes=10, max_decompressed_stream_bytes=5
        ),
    )

    pdf_path = create_flate_compressed_digital_pdf(tmp_path / "flate.pdf")
    res = PDFModalityDetector.inspect_pdf(pdf_path)
    assert res.is_valid_format is True
    assert any(
        "decompression limit" in note or "budget reached" in note
        for p in res.pages
        for note in p.inspection_notes
    )
