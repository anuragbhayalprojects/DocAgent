"""Unit tests for Layout Analysis and Reading Order Primitives (Phase 2B)."""

from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedFigure,
    ExtractedPage,
    ExtractedSpan,
    ExtractionMethod,
    FigureType,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.layout.analyzer import LayoutAnalyzer


def test_classify_block_types() -> None:
    """Verify classification of headings, paragraphs, list items, captions, and footers."""
    analyzer = LayoutAnalyzer()

    # 1. Heading by font size
    heading_span = ExtractedSpan(
        span_id="spn_1",
        text="Executive Summary",
        font_size=18.0,
        is_bold=True,
    )
    heading_block = ExtractedBlock(
        block_id="b1",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="Executive Summary",
        bbox=BoundingBox(l=50.0, b=700.0, r=300.0, t=720.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        spans=[heading_span],
        evidence_ref="ref1",
    )
    btype = analyzer._classify_block(
        block=heading_block,
        page_height=792.0,
        median_font_size=10.0,
        known_headers=set(),
        known_footers=set(),
    )
    assert btype == BlockType.HEADING

    # 2. List item
    list_block = ExtractedBlock(
        block_id="b2",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="• First bullet point in itemized list",
        bbox=BoundingBox(l=50.0, b=650.0, r=400.0, t=665.0),
        reading_order=1,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        spans=[],
        evidence_ref="ref2",
    )
    assert (
        analyzer._classify_block(
            list_block,
            page_height=792.0,
            median_font_size=10.0,
            known_headers=set(),
            known_footers=set(),
        )
        == BlockType.LIST_ITEM
    )

    # 3. Caption
    caption_block = ExtractedBlock(
        block_id="b3",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="Figure 3.1: Distribution of Operating Costs",
        bbox=BoundingBox(l=50.0, b=400.0, r=450.0, t=415.0),
        reading_order=2,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        spans=[],
        evidence_ref="ref3",
    )
    assert (
        analyzer._classify_block(
            caption_block,
            page_height=792.0,
            median_font_size=10.0,
            known_headers=set(),
            known_footers=set(),
        )
        == BlockType.CAPTION
    )

    # 4. Footer by page number pattern
    footer_block = ExtractedBlock(
        block_id="b4",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="Page 1 of 10",
        bbox=BoundingBox(l=280.0, b=30.0, r=330.0, t=45.0),
        reading_order=3,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        spans=[],
        evidence_ref="ref4",
    )
    assert (
        analyzer._classify_block(
            footer_block,
            page_height=792.0,
            median_font_size=10.0,
            known_headers=set(),
            known_footers=set(),
        )
        == BlockType.FOOTER
    )


def test_detect_repeated_headers_footers() -> None:
    """Verify cross-page repeated headers and footers are detected across multi-page document."""
    analyzer = LayoutAnalyzer()

    def make_page(p_num: int) -> ExtractedPage:
        blocks = [
            # Top header
            ExtractedBlock(
                block_id=f"p{p_num}_h",
                page_number=p_num,
                text="DocAgent Financial Architecture Review",
                bbox=BoundingBox(l=50.0, b=750.0, r=500.0, t=770.0),
                reading_order=0,
                extraction_method=ExtractionMethod.NATIVE_PDF,
                evidence_ref="h_ref",
            ),
            # Body
            ExtractedBlock(
                block_id=f"p{p_num}_b",
                page_number=p_num,
                text=f"Body paragraph on page {p_num} describing distinct facts.",
                bbox=BoundingBox(l=50.0, b=500.0, r=500.0, t=550.0),
                reading_order=1,
                extraction_method=ExtractionMethod.NATIVE_PDF,
                evidence_ref="b_ref",
            ),
            # Footer
            ExtractedBlock(
                block_id=f"p{p_num}_f",
                page_number=p_num,
                text=f"Confidential - Page {p_num} of 3",
                bbox=BoundingBox(l=50.0, b=30.0, r=500.0, t=50.0),
                reading_order=2,
                extraction_method=ExtractionMethod.NATIVE_PDF,
                evidence_ref="f_ref",
            ),
        ]
        return ExtractedPage(
            page_number=p_num,
            width_pts=612.0,
            height_pts=792.0,
            modality=DocumentModality.DIGITAL,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            engine_name="test",
            engine_version="1.0",
            blocks=blocks,
        )

    pages = [make_page(1), make_page(2), make_page(3)]
    rep_headers, rep_footers = analyzer.detect_repeated_headers_footers(pages)

    assert any("financial architecture review" in h for h in rep_headers)
    assert any("confidential - page # of #" in f for f in rep_footers)


def test_multi_column_reading_order() -> None:
    """Verify natural reading order partitions blocks into columns and sorts correctly."""
    analyzer = LayoutAnalyzer()

    # Create 2 columns of blocks on a 600 pt wide page
    # Left column: x in [50, 250]
    # Right column: x in [350, 550]
    col1_top = ExtractedBlock(
        block_id="c1_top",
        page_number=1,
        text="Column 1 Top Paragraph",
        bbox=BoundingBox(l=50.0, b=600.0, r=250.0, t=650.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e1",
    )
    col1_bot = ExtractedBlock(
        block_id="c1_bot",
        page_number=1,
        text="Column 1 Bottom Paragraph",
        bbox=BoundingBox(l=50.0, b=400.0, r=250.0, t=450.0),
        reading_order=1,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e2",
    )
    col2_top = ExtractedBlock(
        block_id="c2_top",
        page_number=1,
        text="Column 2 Top Paragraph",
        bbox=BoundingBox(l=350.0, b=600.0, r=550.0, t=650.0),
        reading_order=2,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e3",
    )
    col2_bot = ExtractedBlock(
        block_id="c2_bot",
        page_number=1,
        text="Column 2 Bottom Paragraph",
        bbox=BoundingBox(l=350.0, b=400.0, r=550.0, t=450.0),
        reading_order=3,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e4",
    )

    # Scramble the input blocks
    raw_blocks = [col2_bot, col1_bot, col2_top, col1_top]
    ordered = analyzer.detect_reading_order(raw_blocks, page_width=600.0, page_height=800.0)

    # Should read: col1_top -> col1_bot -> col2_top -> col2_bot
    ordered_ids = [b.block_id for b in ordered]
    assert ordered_ids == ["c1_top", "c1_bot", "c2_top", "c2_bot"]
    for idx, b in enumerate(ordered):
        assert b.reading_order == idx


def test_detect_chart_candidates() -> None:
    """Verify figures with chart keywords in caption are classified as FigureType.CHART."""
    analyzer = LayoutAnalyzer()

    fig = ExtractedFigure(
        figure_id="fig_1",
        page_number=1,
        figure_type=FigureType.IMAGE,
        bbox=BoundingBox(l=100.0, b=300.0, r=500.0, t=500.0),
        caption="Figure 2: Annual revenue trend chart (2020-2024)",
    )
    blocks = [
        ExtractedBlock(
            block_id="b1",
            page_number=1,
            block_type=BlockType.CAPTION,
            text="Figure 2: Annual revenue trend chart (2020-2024)",
            bbox=BoundingBox(l=100.0, b=280.0, r=500.0, t=295.0),
            reading_order=0,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            evidence_ref="ref1",
        )
    ]

    classified_figs = analyzer.detect_chart_candidates([fig], blocks)
    assert len(classified_figs) == 1
    assert classified_figs[0].figure_type == FigureType.CHART
    # Coordinates unchanged
    assert classified_figs[0].bbox == fig.bbox
