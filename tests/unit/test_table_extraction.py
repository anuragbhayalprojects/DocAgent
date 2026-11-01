"""Unit tests for Table Extraction Engine (Phase 2B)."""

from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractionMethod,
)
from docagent.document_intelligence.tables.rule_based import RuleBasedTableExtractor


def test_extract_table_from_multiline_block() -> None:
    """Verify clean tabular data formatted inside a block produces structured cells and CSV."""
    table_text = (
        "Item       Quantity    Unit_Price    Total\n"
        "Widget_A   10          5.00          50.00\n"
        "Widget_B   20          12.50         250.00\n"
        "Widget_C   5           100.00        500.00"
    )
    block = ExtractedBlock(
        block_id="tbl_blk_1",
        page_number=1,
        block_type=BlockType.TABLE_REGION,
        text=table_text,
        bbox=BoundingBox(l=50.0, b=400.0, r=500.0, t=550.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="tbl_ref_1",
    )

    extractor = RuleBasedTableExtractor()
    tables = extractor.extract_tables([block], page_width=612.0, page_height=792.0, page_number=1)

    assert len(tables) == 1
    table = tables[0]
    assert table.row_count == 4
    assert table.col_count == 4
    assert table.extraction_status == "EXTRACTED"
    assert table.csv_repr is not None
    assert "Widget_A" in table.csv_repr
    assert "Quantity" in table.csv_repr

    # Verify cells
    assert len(table.cells) == 16
    first_cell = table.cells[0]
    assert first_cell.row_index == 0
    assert first_cell.col_index == 0
    assert first_cell.is_header is True
    assert first_cell.text == "Item"
    assert first_cell.bbox is not None


def test_extract_ambiguous_table_degrades_to_region_only() -> None:
    """Verify structurally irregular lines trigger REGION_ONLY without hallucinating cell grid."""
    irregular_text = (
        "Heading1    Heading2\n"
        "ValueA      ValueB      ValueC      ValueD     ValueE     ValueF\n"
        "OnlyOneValue\n"
        "A           B           C"
    )
    block = ExtractedBlock(
        block_id="irr_blk_1",
        page_number=1,
        block_type=BlockType.TABLE_REGION,
        text=irregular_text,
        bbox=BoundingBox(l=50.0, b=400.0, r=500.0, t=550.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="irr_ref_1",
    )

    extractor = RuleBasedTableExtractor()
    tables = extractor.extract_tables([block], page_width=612.0, page_height=792.0, page_number=1)

    assert len(tables) == 1
    table = tables[0]
    assert table.extraction_status == "REGION_ONLY"
    assert table.csv_repr is None
    assert len(table.cells) == 0
    # Region boundary is faithfully preserved
    assert table.bbox == block.bbox


def test_extract_grid_aligned_blocks() -> None:
    """Verify table composed of distinct spatially aligned blocks is extracted into a table grid."""
    extractor = RuleBasedTableExtractor(y_tolerance_pts=4.0)

    # 2 rows x 3 cols of blocks
    # Row 1 (y baseline = 600)
    r1c1 = ExtractedBlock(
        block_id="r1c1",
        page_number=1,
        text="Header1",
        bbox=BoundingBox(l=50.0, b=600.0, r=120.0, t=615.0),
        reading_order=0,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e1",
    )
    r1c2 = ExtractedBlock(
        block_id="r1c2",
        page_number=1,
        text="Header2",
        bbox=BoundingBox(l=150.0, b=600.0, r=220.0, t=615.0),
        reading_order=1,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e2",
    )
    r1c3 = ExtractedBlock(
        block_id="r1c3",
        page_number=1,
        text="Header3",
        bbox=BoundingBox(l=250.0, b=600.0, r=320.0, t=615.0),
        reading_order=2,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e3",
    )

    # Row 2 (y baseline = 570)
    r2c1 = ExtractedBlock(
        block_id="r2c1",
        page_number=1,
        text="Val1",
        bbox=BoundingBox(l=50.0, b=570.0, r=120.0, t=585.0),
        reading_order=3,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e4",
    )
    r2c2 = ExtractedBlock(
        block_id="r2c2",
        page_number=1,
        text="Val2",
        bbox=BoundingBox(l=150.0, b=570.0, r=220.0, t=585.0),
        reading_order=4,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e5",
    )
    r2c3 = ExtractedBlock(
        block_id="r2c3",
        page_number=1,
        text="Val3",
        bbox=BoundingBox(l=250.0, b=570.0, r=320.0, t=585.0),
        reading_order=5,
        extraction_method=ExtractionMethod.NATIVE_PDF,
        evidence_ref="e6",
    )

    blocks = [r1c1, r1c2, r1c3, r2c1, r2c2, r2c3]
    tables = extractor.extract_tables(blocks, page_width=612.0, page_height=792.0, page_number=1)

    assert len(tables) >= 1
    table = tables[0]
    assert table.row_count == 2
    assert table.col_count == 3
    assert table.extraction_status == "EXTRACTED"
    assert "Header1" in (table.csv_repr or "")
    assert "Val3" in (table.csv_repr or "")
