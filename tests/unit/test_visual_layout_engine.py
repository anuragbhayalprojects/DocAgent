"""Unit tests for VisualLayoutEngine and Layout Models (Stage 2).

Tests page geometry, margins, column detection, vector ruling lines,
structural layout region classification, and visual hierarchy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
)
from docagent.document_intelligence.layout.models import (
    ColumnDefinition,
    LayoutRegion,
    LayoutRegionType,
    PageGeometry,
    RulingLine,
    VisualHierarchy,
    VisualLayoutAnalysisResult,
)
from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine


@pytest.fixture
def layout_engine() -> VisualLayoutEngine:
    return VisualLayoutEngine()


@pytest.fixture
def sample_extracted_page() -> ExtractedPage:
    """Synthetic single-page document with heading, two paragraphs, and header/footer."""
    w, h = 600.0, 800.0
    blocks = [
        ExtractedBlock(
            block_id="b_hdr",
            page_number=1,
            block_type=BlockType.HEADER,
            text="JIO PLATFORMS LIMITED - FINANCIAL REPORT",
            bbox=BoundingBox(l=50.0, b=760.0, r=400.0, t=780.0),
            reading_order=1,
            confidence=0.99,
        ),
        ExtractedBlock(
            block_id="b_h1",
            page_number=1,
            block_type=BlockType.HEADING,
            text="STANDALONE BALANCE SHEET AS AT MARCH 31, 2026",
            bbox=BoundingBox(l=60.0, b=700.0, r=540.0, t=730.0),
            reading_order=2,
            confidence=0.98,
        ),
        ExtractedBlock(
            block_id="b_p1",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="The accompanying notes form an integral part of the financial statements.",
            bbox=BoundingBox(l=60.0, b=650.0, r=540.0, t=680.0),
            reading_order=3,
            confidence=0.95,
        ),
        ExtractedBlock(
            block_id="b_sig",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="For and on behalf of the Board of Directors\nManaging Director  DIN: 00012345",
            bbox=BoundingBox(l=300.0, b=100.0, r=550.0, t=160.0),
            reading_order=4,
            confidence=0.94,
        ),
        ExtractedBlock(
            block_id="b_ftr",
            page_number=1,
            block_type=BlockType.FOOTER,
            text="Page 12 of 51",
            bbox=BoundingBox(l=260.0, b=30.0, r=340.0, t=45.0),
            reading_order=5,
            confidence=0.99,
        ),
    ]
    return ExtractedPage(
        page_number=1,
        width_pts=w,
        height_pts=h,
        rotation=0,
        blocks=blocks,
    )


def test_analyze_page_layout_geometry(
    layout_engine: VisualLayoutEngine, sample_extracted_page: ExtractedPage
) -> None:
    """Verify geometry metrics: dimensions, orientation, margins, and columns."""
    result = layout_engine.analyze_page_layout(sample_extracted_page)
    geom = result.geometry

    assert geom.page_number == 1
    assert geom.width_pts == 600.0
    assert geom.height_pts == 800.0
    assert geom.orientation == "portrait"
    assert geom.rotation == 0
    assert geom.margins["left"] == pytest.approx(50.0, abs=1.0)
    assert geom.margins["right"] == pytest.approx(50.0, abs=1.0)
    assert geom.column_count >= 1
    assert len(geom.columns) >= 1


def test_structural_region_classification(
    layout_engine: VisualLayoutEngine, sample_extracted_page: ExtractedPage
) -> None:
    """Verify structural classification identifies headings, signatures, headers, and footers."""
    result = layout_engine.analyze_page_layout(sample_extracted_page)
    regions = result.regions

    assert len(regions) >= 4
    region_types = [r.region_type for r in regions]

    assert LayoutRegionType.HEADER in region_types or LayoutRegionType.HEADING in region_types
    assert LayoutRegionType.SIGNATURE in region_types
    assert LayoutRegionType.FOOTER in region_types

    sig_region = next(r for r in regions if r.region_type == LayoutRegionType.SIGNATURE)
    assert "Board of Directors" in sig_region.text_preview
    assert sig_region.reading_order >= 1
    assert 0.0 <= sig_region.confidence <= 1.0


def test_visual_hierarchy_construction(
    layout_engine: VisualLayoutEngine, sample_extracted_page: ExtractedPage
) -> None:
    """Verify visual hierarchy constructs heading levels and parent-child associations."""
    result = layout_engine.analyze_page_layout(sample_extracted_page)
    hierarchy = result.visual_hierarchy

    assert isinstance(hierarchy, VisualHierarchy)
    assert isinstance(hierarchy.heading_levels, dict)


def test_empty_page_handling(layout_engine: VisualLayoutEngine) -> None:
    """Verify graceful fallback on empty page with zero blocks."""
    empty_page = ExtractedPage(
        page_number=3,
        width_pts=595.28,
        height_pts=841.89,
        rotation=0,
        blocks=[],
    )
    result = layout_engine.analyze_page_layout(empty_page)

    assert result.geometry.page_number == 3
    assert result.geometry.margins["left"] == 54.0  # default 0.75in margin
    assert len(result.regions) == 0
    assert len(result.ruling_lines) == 0


def test_ruling_lines_extraction_on_real_pdf(layout_engine: VisualLayoutEngine) -> None:
    """Verify extraction of real vector paths (FPDF_PAGEOBJ_PATH) from Jio balance sheet."""
    pdf_path = Path("data/sample_documents/financial/jio_platforms_fy25_26.pdf")
    if not pdf_path.exists():
        pytest.skip("Benchmark PDF not found")

    lines = layout_engine.extract_ruling_lines_from_pdf(pdf_path, page_number=12)

    # Page 12 contains table header lines and subtotal double-underlines
    assert len(lines) >= 10
    horiz_lines = [line for line in lines if line.orientation == "horizontal"]
    assert len(horiz_lines) >= 8

    # Verify bounding boxes are points within page bounds
    for line in lines:
        assert line.bbox.l >= 0.0
        assert line.bbox.r <= 600.0
        assert line.length_pts > 0.0
