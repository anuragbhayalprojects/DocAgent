"""Unit tests for Direction B (visual coordinate -> CDO element) resolution service.

Verifies coordinate hit-testing, cell-level resolution, ambiguity flagging,
and out-of-bounds / empty-space handling in PipelineAPIService.resolve_element.
"""

from unittest.mock import MagicMock, patch

from docagent.api.models import ExtractedContentResponse
from docagent.api.service import PipelineAPIService


def test_resolve_element_out_of_bounds() -> None:
    """Out-of-bounds coordinates must return resolved=False without errors."""
    svc = PipelineAPIService()

    for x, y in [(-10.0, 50.0), (110.0, 50.0), (50.0, -5.0), (50.0, 105.0)]:
        res = svc.resolve_element("doc_dummy", page_number=1, x_pct=x, y_pct=y)
        assert res.resolved is False
        assert res.candidates_count == 0
        assert res.is_ambiguous is False
        assert res.element_type is None


def test_resolve_element_empty_space() -> None:
    """Coordinates falling in empty margin or whitespace return resolved=False."""
    svc = PipelineAPIService()
    mock_extracted = ExtractedContentResponse(
        document_id="doc_test",
        filename="test.pdf",
        page_count=2,
        sections=[
            {
                "section_id": "sec_1",
                "title": "Intro",
                "page_number": 1,
                "bounding_box": {
                    "left_pct": 10.0,
                    "top_pct": 10.0,
                    "width_pct": 80.0,
                    "height_pct": 10.0,
                },
            }
        ],
        tables=[],
    )

    with (
        patch.object(svc, "get_extracted_content", return_value=mock_extracted),
        patch.object(svc, "_find_extraction_path", return_value=None),
    ):
        # Click at (95%, 95%) where no elements exist
        res = svc.resolve_element("doc_test", page_number=1, x_pct=95.0, y_pct=95.0)
        assert res.resolved is False
        assert res.candidates_count == 0
        assert res.is_ambiguous is False


def test_resolve_element_cell_hit_and_ambiguity() -> None:
    """Clicking inside a table cell resolves to table_cell and flags ambiguity with parent table."""
    svc = PipelineAPIService()
    # Page size: 600 x 800
    # Table bbox: left_pct: 10%, top_pct: 20%, width_pct: 80%, height_pct: 40%
    # Cell bbox in pts: l=120, r=240, b=500, t=600 -> in 600x800:
    # cell_lp = 120/600 * 100 = 20%
    # cell_tp = (800 - 600)/800 * 100 = 25%
    # cell_wp = 120/600 * 100 = 20%
    # cell_hp = 100/800 * 100 = 12.5%
    mock_table = {
        "table_id": "tbl_grid_1",
        "page_number": 1,
        "num_rows": 2,
        "num_cols": 2,
        "headers": ["Col A", "Col B"],
        "rows": [["Col A", "Col B"], ["Val 1", "Val 2"]],
        "bounding_box": {
            "l": 60.0,
            "b": 320.0,
            "r": 540.0,
            "t": 640.0,
            "left_pct": 10.0,
            "top_pct": 20.0,
            "width_pct": 80.0,
            "height_pct": 40.0,
        },
        "cells": [
            {
                "cell_id": "c_r0_c0",
                "row_index": 0,
                "col_index": 0,
                "text": "Header A",
                "bbox": {"l": 120.0, "b": 500.0, "r": 240.0, "t": 600.0},
            }
        ],
    }
    mock_extracted = ExtractedContentResponse(
        document_id="doc_cell_test",
        filename="test.pdf",
        page_count=1,
        sections=[],
        tables=[mock_table],
    )

    mock_ext_path = MagicMock()
    mock_ext_path.exists.return_value = True
    mock_ext_path.read_text.return_value = (
        '{"pages": [{"page_number": 1, "width_pts": 600.0, "height_pts": 800.0, "blocks": []}]}'
    )

    with (
        patch.object(svc, "get_extracted_content", return_value=mock_extracted),
        patch.object(svc, "_find_extraction_path", return_value=mock_ext_path),
    ):
        # Click at (x=25%, y=30%) which falls inside Cell (lp: 20%, tp: 25%, wp: 20%, hp: 12.5%)
        res = svc.resolve_element("doc_cell_test", page_number=1, x_pct=25.0, y_pct=30.0)

        assert res.resolved is True
        assert res.element_type == "table_cell"
        assert res.cell is not None
        assert res.cell["row"] == 0
        assert res.cell["col"] == 0
        assert res.cell["text"] == "Header A"
        assert res.is_ambiguous is True  # hits both cell and parent table
        assert res.candidates_count == 2


def test_resolve_element_section_hit() -> None:
    """Clicking inside a section heading or body resolves to section element."""
    svc = PipelineAPIService()
    mock_section = {
        "section_id": "sec_terms",
        "title": "Terms and Conditions",
        "page_number": 2,
        "bounding_box": {
            "left_pct": 15.0,
            "top_pct": 10.0,
            "width_pct": 70.0,
            "height_pct": 15.0,
        },
        "content": "Full terms content...",
    }
    mock_extracted = ExtractedContentResponse(
        document_id="doc_sec_test",
        filename="terms.pdf",
        page_count=3,
        sections=[mock_section],
        tables=[],
    )

    with (
        patch.object(svc, "get_extracted_content", return_value=mock_extracted),
        patch.object(svc, "_find_extraction_path", return_value=None),
    ):
        res = svc.resolve_element("doc_sec_test", page_number=2, x_pct=20.0, y_pct=15.0)

        assert res.resolved is True
        assert res.element_type == "section"
        assert res.element_id == "sec_terms"
        assert res.title_or_preview == "Terms and Conditions"
        assert res.cell is None
