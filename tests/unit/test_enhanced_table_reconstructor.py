"""Unit tests for EnhancedTableReconstructor (Stage 2).

Tests multi-signal table boundary detection, lookahead sub-header unification,
column interval clustering, signature block isolation, and footnote binding.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractionMethod,
)
from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine
from docagent.document_intelligence.tables.enhanced_reconstructor import EnhancedTableReconstructor


@pytest.fixture
def table_reconstructor() -> EnhancedTableReconstructor:
    return EnhancedTableReconstructor()


@pytest.fixture
def layout_engine() -> VisualLayoutEngine:
    return VisualLayoutEngine()


def test_sub_header_lookahead_unification(table_reconstructor: EnhancedTableReconstructor) -> None:
    """Verify that spanning sub-headers ('ASSETS', 'Non-current assets') do not split the table."""
    blocks = [
        # Table Header
        ExtractedBlock(
            block_id="b0",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Particulars",
            bbox=BoundingBox(l=70.0, b=700.0, r=250.0, t=715.0),
        ),
        ExtractedBlock(
            block_id="b1",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Note No.",
            bbox=BoundingBox(l=280.0, b=700.0, r=330.0, t=715.0),
        ),
        ExtractedBlock(
            block_id="b2",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="2026",
            bbox=BoundingBox(l=360.0, b=700.0, r=430.0, t=715.0),
        ),
        ExtractedBlock(
            block_id="b3",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="2025",
            bbox=BoundingBox(l=460.0, b=700.0, r=530.0, t=715.0),
        ),
        # Spanning Sub-header 1
        ExtractedBlock(
            block_id="b4",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="ASSETS",
            bbox=BoundingBox(l=70.0, b=680.0, r=130.0, t=695.0),
        ),
        # Data row 1
        ExtractedBlock(
            block_id="b5",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Property, plant and equipment",
            bbox=BoundingBox(l=70.0, b=660.0, r=250.0, t=675.0),
        ),
        ExtractedBlock(
            block_id="b6",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="3",
            bbox=BoundingBox(l=280.0, b=660.0, r=300.0, t=675.0),
        ),
        ExtractedBlock(
            block_id="b7",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="125,000",
            bbox=BoundingBox(l=360.0, b=660.0, r=430.0, t=675.0),
        ),
        ExtractedBlock(
            block_id="b8",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="110,000",
            bbox=BoundingBox(l=460.0, b=660.0, r=530.0, t=675.0),
        ),
        # Spanning Sub-header 2
        ExtractedBlock(
            block_id="b9",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="EQUITY AND LIABILITIES",
            bbox=BoundingBox(l=70.0, b=630.0, r=230.0, t=645.0),
        ),
        # Data row 2
        ExtractedBlock(
            block_id="b10",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Equity Share Capital",
            bbox=BoundingBox(l=70.0, b=610.0, r=250.0, t=625.0),
        ),
        ExtractedBlock(
            block_id="b11",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="4",
            bbox=BoundingBox(l=280.0, b=610.0, r=300.0, t=625.0),
        ),
        ExtractedBlock(
            block_id="b12",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="50,000",
            bbox=BoundingBox(l=360.0, b=610.0, r=430.0, t=625.0),
        ),
        ExtractedBlock(
            block_id="b13",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="50,000",
            bbox=BoundingBox(l=460.0, b=610.0, r=530.0, t=625.0),
        ),
    ]

    tables = table_reconstructor.reconstruct_page_tables(blocks, ruling_lines=[], page_number=1)

    # Must reconstruct into 1 unified table rather than splitting at subheaders
    assert len(tables) == 1
    tbl = tables[0]
    assert tbl.row_count >= 5
    assert tbl.col_count >= 4
    assert "ASSETS" in tbl.csv_repr
    assert "EQUITY AND LIABILITIES" in tbl.csv_repr


def test_signature_block_isolation(table_reconstructor: EnhancedTableReconstructor) -> None:
    """Verify that signature blocks below a financial table are not absorbed into the table."""
    blocks = [
        # Table Row
        ExtractedBlock(
            block_id="b0",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="Total Assets",
            bbox=BoundingBox(l=70.0, b=400.0, r=200.0, t=415.0),
        ),
        ExtractedBlock(
            block_id="b1",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="500,000",
            bbox=BoundingBox(l=400.0, b=400.0, r=500.0, t=415.0),
        ),
        # Signature Block
        ExtractedBlock(
            block_id="b_sig",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="For and on behalf of the Board\nDirector DIN: 00012345",
            bbox=BoundingBox(l=300.0, b=100.0, r=550.0, t=150.0),
        ),
    ]

    tables = table_reconstructor.reconstruct_page_tables(blocks, ruling_lines=[], page_number=1)

    for tbl in tables:
        assert "Director DIN" not in tbl.csv_repr
        assert "For and on behalf" not in tbl.csv_repr


def test_jio_page_12_balance_sheet_ground_truth(
    table_reconstructor: EnhancedTableReconstructor, layout_engine: VisualLayoutEngine
) -> None:
    """Ground-truth validation: Jio Page 12 Balance Sheet must reconstruct into a unified 43-row table."""
    ext_path = Path("data/artifacts/extractions/doc_0e13ec139c01cccf.json")
    pdf_path = Path("data/sample_documents/financial/jio_platforms_fy25_26.pdf")
    if not ext_path.exists() or not pdf_path.exists():
        pytest.skip("Benchmark files missing")

    with open(ext_path, encoding="utf-8") as f:
        data = json.load(f)

    p12 = next(p for p in data["pages"] if p["page_number"] == 12)
    w_pts = p12["width_pts"]
    h_pts = p12["height_pts"]
    blocks = [
        ExtractedBlock(
            block_id=b["block_id"],
            page_number=12,
            block_type=BlockType(b["block_type"].lower())
            if b["block_type"].lower() in [t.value for t in BlockType]
            else BlockType.PARAGRAPH,
            text=b["text"],
            bbox=BoundingBox(**b["bbox"]),
        )
        for b in p12["blocks"]
    ]

    ruling_lines = layout_engine.extract_ruling_lines_from_pdf(pdf_path, page_number=12)
    tables = table_reconstructor.reconstruct_page_tables(
        blocks, ruling_lines, page_number=12, page_width=w_pts, page_height=h_pts
    )

    assert len(tables) >= 1
    main_table = max(tables, key=lambda t: t.row_count)

    # Ground truth: 43 rows, 4 or 5 columns (Particulars, indentation/Note No., Mar 31 2026, Mar 31 2025)
    assert main_table.row_count == 43
    assert main_table.col_count in (4, 5)
    assert "ASSETS" in main_table.csv_repr
    assert "Property, Plant and Equipment" in main_table.csv_repr
    assert "EQUITY AND LIABILITIES" in main_table.csv_repr
    assert "Total Equity and Liabilities" in main_table.csv_repr


def test_jio_page_13_profit_and_loss_ground_truth(
    table_reconstructor: EnhancedTableReconstructor, layout_engine: VisualLayoutEngine
) -> None:
    """Ground-truth validation: Jio Page 13 Profit & Loss must reconstruct into 26 rows."""
    ext_path = Path("data/artifacts/extractions/doc_0e13ec139c01cccf.json")
    pdf_path = Path("data/sample_documents/financial/jio_platforms_fy25_26.pdf")
    if not ext_path.exists() or not pdf_path.exists():
        pytest.skip("Benchmark files missing")

    with open(ext_path, encoding="utf-8") as f:
        data = json.load(f)

    p13 = next(p for p in data["pages"] if p["page_number"] == 13)
    w_pts = p13["width_pts"]
    h_pts = p13["height_pts"]
    blocks = [
        ExtractedBlock(
            block_id=b["block_id"],
            page_number=13,
            block_type=BlockType(b["block_type"].lower())
            if b["block_type"].lower() in [t.value for t in BlockType]
            else BlockType.PARAGRAPH,
            text=b["text"],
            bbox=BoundingBox(**b["bbox"]),
        )
        for b in p13["blocks"]
    ]

    ruling_lines = layout_engine.extract_ruling_lines_from_pdf(pdf_path, page_number=13)
    tables = table_reconstructor.reconstruct_page_tables(
        blocks, ruling_lines, page_number=13, page_width=w_pts, page_height=h_pts
    )

    assert len(tables) >= 1
    main_table = max(tables, key=lambda t: t.row_count)
    assert main_table.row_count == 26
    assert main_table.col_count in (4, 5)
    assert "INCOME" in main_table.csv_repr
    assert "Revenue from Operations" in main_table.csv_repr
    assert "EXPENSES" in main_table.csv_repr
    assert "Profit Before Tax" in main_table.csv_repr
