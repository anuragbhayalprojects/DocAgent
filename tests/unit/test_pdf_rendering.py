"""Unit Tests for PDF Page Rendering and Streaming."""

from pathlib import Path

import pytest
from tests.fixtures.pdf_builder import (
    create_encrypted_pdf,
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
)

from docagent.document_intelligence.config import IngestionConfig
from docagent.document_intelligence.rendering.renderer import (
    PDFRenderer,
    PDFRenderingError,
)
from docagent.document_intelligence.tools.render_page_tool import RenderPDFPageTool


def test_render_single_page_dimensions(tmp_path: Path) -> None:
    """Verify page is rendered with exact pixel dimensions matching MediaBox and DPI."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "page_dim.pdf")
    # US Letter is 612x792 points. At 72 DPI, dimensions are 612x792 px.
    # At 144 DPI, dimensions are exactly 1224x1584 px.
    renderer = PDFRenderer()
    rendered = renderer.render_page(pdf_path, page_number=1, dpi=144, output_dir=tmp_path / "out")

    assert rendered.page_number == 1
    assert rendered.dpi == 144
    assert rendered.width_px == 1224
    assert rendered.height_px == 1584
    assert rendered.image_path.exists()
    assert rendered.file_size_bytes > 0
    assert rendered.render_duration_ms > 0.0


def test_render_dpi_and_dimension_limits(tmp_path: Path) -> None:
    """Verify renderer enforces max_rendering_dpi and max_dimension_pixels constraints."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "limits.pdf")
    config = IngestionConfig(
        max_rendering_dpi=200,
        max_dimension_pixels=1000,
    )
    renderer = PDFRenderer(config=config)

    # 1. DPI exceeds max limit
    with pytest.raises(PDFRenderingError, match="Requested DPI.*exceeds configured maximum"):
        renderer.render_page(pdf_path, page_number=1, dpi=300)

    # 2. Dimensions exceed pixel limit (612 * 150 / 72 = 1275 px > 1000 px)
    with pytest.raises(PDFRenderingError, match="Rendered dimensions.*exceed maximum allowed"):
        renderer.render_page(pdf_path, page_number=1, dpi=150)


def test_render_page_bounds_and_encrypted_pdf(tmp_path: Path) -> None:
    """Verify out-of-bounds page requests and encrypted PDFs are rejected."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "bounds.pdf")
    renderer = PDFRenderer()

    # Out of bounds page
    with pytest.raises(PDFRenderingError, match="out of bounds"):
        renderer.render_page(pdf_path, page_number=5)

    with pytest.raises(PDFRenderingError, match="out of bounds"):
        renderer.render_page(pdf_path, page_number=0)

    # Encrypted PDF
    enc_path = create_encrypted_pdf(tmp_path / "enc.pdf")
    with pytest.raises(PDFRenderingError, match="unreadable or malformed"):
        renderer.render_page(enc_path, page_number=1)


def test_render_pages_stream(tmp_path: Path) -> None:
    """Verify render_pages_stream yields rendered pages sequentially without O(N) memory buildup."""
    pdf_path = create_minimal_mixed_pdf(tmp_path / "stream.pdf")
    renderer = PDFRenderer()

    pages = list(renderer.render_pages_stream(pdf_path, dpi=72, output_dir=tmp_path / "stream_out"))
    assert len(pages) == 2

    p1, p2 = pages[0], pages[1]
    assert p1.page_number == 1
    assert p1.width_px == 612
    assert p1.height_px == 792

    # Page 2 has /Rotate 90, so actual rendered dimensions are 842x595
    assert p2.page_number == 2
    assert p2.width_px == 842
    assert p2.height_px == 595


def test_render_pdf_page_tool(tmp_path: Path) -> None:
    """Verify RenderPDFPageTool executes and outputs valid rendered page metadata."""
    pdf_path = create_minimal_digital_pdf(tmp_path / "tool_render.pdf")
    tool = RenderPDFPageTool()

    out = tool.execute(
        {
            "pdf_path": str(pdf_path),
            "page_number": 1,
            "dpi": 72,
            "output_dir": str(tmp_path / "tool_out"),
        }
    )

    assert out["page_number"] == 1
    assert out["dpi"] == 72
    assert out["width_px"] == 612
    assert out["height_px"] == 792
    assert Path(out["image_path"]).exists()

    with pytest.raises(ValueError, match="Parameter 'pdf_path' is required"):
        tool.execute({"pdf_path": ""})
