"""Unit Tests for File Format Identification and Magic Byte Signature Detection."""

from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_jpeg,
    create_minimal_png,
)

from docagent.document_intelligence.identification.detector import FileFormatDetector
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.tools.identify_tool import IdentifyFileFormatTool


def test_detect_pdf_signature(tmp_path: Path) -> None:
    """Verify correct format and MIME detection for valid PDF."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "valid.pdf")
    fmt, mime, is_valid, err = FileFormatDetector.detect(pdf_path)

    assert fmt == "pdf"
    assert mime == "application/pdf"
    assert is_valid is True
    assert err is None


def test_detect_truncated_pdf_missing_eof(tmp_path: Path) -> None:
    """Verify truncated PDF missing %%EOF marker is flagged as invalid format."""
    bad_pdf = tmp_path / "truncated.pdf"
    # Starts with %PDF- but missing EOF
    bad_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n")

    fmt, mime, is_valid, err = FileFormatDetector.detect(bad_pdf)
    assert fmt == "pdf"
    assert is_valid is False
    assert "missing %%EOF" in (err or "")


def test_detect_png_signature_and_dimensions(tmp_path: Path) -> None:
    """Verify PNG magic bytes and accurate dimension extraction from IHDR chunk."""
    png_path = create_minimal_png(tmp_path / "sample.png", width=320, height=240)
    fmt, mime, is_valid, err = FileFormatDetector.detect(png_path)

    assert fmt == "png"
    assert mime == "image/png"
    assert is_valid is True
    assert err is None

    dims = FileFormatDetector.get_image_dimensions(png_path)
    assert dims == (320, 240)


def test_detect_jpeg_signature_and_dimensions(tmp_path: Path) -> None:
    """Verify JPEG magic bytes and dimension extraction from SOF0 marker."""
    jpeg_path = create_minimal_jpeg(tmp_path / "sample.jpg", width=400, height=300)
    fmt, mime, is_valid, err = FileFormatDetector.detect(jpeg_path)

    assert fmt == "jpeg"
    assert mime == "image/jpeg"
    assert is_valid is True
    assert err is None

    dims = FileFormatDetector.get_image_dimensions(jpeg_path)
    assert dims == (400, 300)


def test_extension_spoofing_detection(tmp_path: Path) -> None:
    """Verify extension spoofing (e.g. PNG named .pdf or text named .pdf) detects real format."""
    # Text file disguised as PDF
    spoofed_pdf = tmp_path / "fake.pdf"
    spoofed_pdf.write_text("This is an uncompiled text file pretending to be PDF")
    fmt, mime, is_valid, err = FileFormatDetector.detect(spoofed_pdf)
    assert fmt == "unknown"
    assert is_valid is False

    # PNG file disguised as PDF
    png_as_pdf = tmp_path / "picture.pdf"
    create_minimal_png(png_as_pdf, width=50, height=50)
    fmt, mime, is_valid, err = FileFormatDetector.detect(png_as_pdf)
    assert fmt == "png"
    assert mime == "image/png"
    assert is_valid is True


def test_identify_file_format_tool_execution(tmp_path: Path) -> None:
    """Verify IdentifyFileFormatTool produces structured identification dictionary."""
    import pytest

    pdf_path = create_minimal_digital_pdf(tmp_path / "doc.pdf")
    png_path = create_minimal_png(tmp_path / "img.png", width=64, height=48)
    tool = IdentifyFileFormatTool()

    # 1. PDF execution
    result = tool.execute({"file_path": str(pdf_path)})
    assert result["detected_format"] == "pdf"
    assert result["is_valid_format"] is True
    assert result["is_readable"] is True
    assert result["page_count"] == 1
    assert result["modality"] == DocumentModality.DIGITAL.value

    # 2. Image execution
    res_png = tool.execute({"file_path": str(png_path)})
    assert res_png["detected_format"] == "png"
    assert res_png["modality"] == DocumentModality.IMAGE.value

    # 3. Invalid file execution
    corrupt_file = tmp_path / "corrupt.bin"
    corrupt_file.write_bytes(b"\x00\x01\x02\x03")
    res_bad = tool.execute({"file_path": str(corrupt_file)})
    assert res_bad["is_valid_format"] is False

    # 4. Missing parameter
    with pytest.raises(ValueError, match="Parameter 'file_path' is required"):
        tool.execute({"file_path": ""})


def test_detector_edge_cases(tmp_path: Path) -> None:
    """Verify edge cases in FileFormatDetector for malformed headers and missing files."""
    # Short PNG < 24 bytes
    short_png = tmp_path / "short.png"
    short_png.write_bytes(b"\x89PNG\r\n\x1a\n12345678")
    fmt, _, is_valid, err = FileFormatDetector.detect(short_png)
    assert fmt == "png"
    assert is_valid is False
    assert "Truncated PNG" in (err or "")

    # Malformed PNG missing IHDR
    bad_ihdr = tmp_path / "no_ihdr.png"
    bad_ihdr.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4 + b"XXXX" + b"\x00" * 16)
    fmt, _, is_valid, err = FileFormatDetector.detect(bad_ihdr)
    assert fmt == "png"
    assert is_valid is False
    assert "Missing initial IHDR" in (err or "")

    # Non-existent file dimensions
    assert FileFormatDetector.get_image_dimensions(tmp_path / "missing.png") is None
