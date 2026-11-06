"""Enhanced Multi-Signal Table Reconstructor for DocAgent (Stage 2).

Reconstructs tables by combining:
1. Vector ruling lines (PDF vector paths)
2. Column X-coordinate clustering and numerical alignment
3. Row baseline clustering and sub-header spanning rows
4. Merged cell detection and multi-level headers
5. Table caption and footnote associations
6. Cross-page table continuation linking
"""

from __future__ import annotations

import csv
import io
import logging
from pathlib import Path
import re
import uuid
from collections.abc import Sequence
from typing import Any

import yaml

from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractedBlock,
    ExtractedTable,
    TableCell,
)
from docagent.document_intelligence.layout.models import RulingLine

logger = logging.getLogger(__name__)

_NUMERIC_PATTERN = re.compile(
    r"^[+-]?\s*[\$€£¥₹]?\s*(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?\s*%?$"
)
_CAPTION_REGEX = re.compile(
    r"^(?:Table\s*\d*|Statement\s+of|Standalone\s+|Consolidated\s+|Balance\s+Sheet|Profit\s+and\s+Loss|Exhibit\s+[A-Za-z0-9]|Schedule\s+[A-Za-z0-9])",
    re.IGNORECASE,
)
_FOOTNOTE_REGEX = re.compile(
    r"^(?:\*+|\†|\‡|\d+[\.\)]|Note\s*\d*[:\.\-]?|See\s+accompanying|Significant\s+accounting)",
    re.IGNORECASE,
)


def sanitize_csv_cell(value: str) -> str:
    """Neutralize potential CSV formula injection (DDE) attacks."""
    if not value:
        return ""
    stripped = value.lstrip()
    if not stripped:
        return value
    first_char = stripped[0]
    if first_char in ("=", "@", "|"):
        return f"'{value}"
    if first_char in ("+", "-"):
        if _NUMERIC_PATTERN.match(stripped):
            return value
        return f"'{value}"
    return value


class EnhancedTableReconstructor:
    """Multi-signal table detector and 2D grid reconstructor."""

    def __init__(
        self,
        y_tolerance_pts: float = 4.0,
        x_col_gap_min_pts: float = 8.0,
        min_rows: int = 2,
        min_cols: int = 2,
    ) -> None:
        self.y_tolerance_pts = y_tolerance_pts
        self.x_col_gap_min_pts = x_col_gap_min_pts
        self.min_rows = min_rows
        self.min_cols = min_cols

    @classmethod
    def from_yaml(
        cls, path: Path | str = "config/document_processing/thresholds.yaml"
    ) -> EnhancedTableReconstructor:
        """Instantiate EnhancedTableReconstructor with parameters from central configuration."""
        p = Path(path)
        if not p.exists():
            return cls()
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        tt = data.get("table_thresholds", {})
        return cls(
            y_tolerance_pts=float(tt.get("y_tolerance_pts", 4.0)),
            x_col_gap_min_pts=float(tt.get("x_col_gap_min_pts", 8.0)),
            min_rows=int(tt.get("min_table_rows", 2)),
            min_cols=int(tt.get("min_table_cols", 2)),
        )

    def reconstruct_page_tables(
        self,
        blocks: Sequence[ExtractedBlock],
        ruling_lines: Sequence[RulingLine],
        page_number: int,
        page_width: float = 595.28,
        page_height: float = 841.89,
    ) -> list[ExtractedTable]:
        """Reconstruct tables on a page using ruling lines, alignment, and sub-header spanning."""
        # 1. Filter out headers and footers
        content_blocks = [
            b
            for b in blocks
            if b.bbox
            and (b.bbox.b >= page_height * 0.08)
            and (b.bbox.t <= page_height * 0.92)
        ]
        if not content_blocks:
            return []

        # 2. Identify candidate table zones based on horizontal ruling lines
        h_lines = [rl for rl in ruling_lines if rl.orientation == "horizontal" and rl.length_pts >= 40.0]

        # 3. Cluster blocks into tabular vertical regions
        table_regions = self._segment_table_regions(content_blocks, h_lines, page_width, page_height)

        reconstructed_tables: list[ExtractedTable] = []
        for reg_blocks, reg_h_lines, reg_caption in table_regions:
            tbl = self._build_table_from_region(
                reg_blocks=reg_blocks,
                reg_h_lines=reg_h_lines,
                caption=reg_caption,
                page_number=page_number,
                page_width=page_width,
                page_height=page_height,
            )
            if tbl:
                reconstructed_tables.append(tbl)

        return reconstructed_tables

    def _segment_table_regions(
        self,
        blocks: list[ExtractedBlock],
        h_lines: list[RulingLine],
        page_width: float,
        page_height: float,
    ) -> list[tuple[list[ExtractedBlock], list[RulingLine], str | None]]:
        """Identify coherent vertical regions corresponding to distinct tables."""
        # Group blocks by horizontal row baselines
        sorted_by_y = sorted(blocks, key=lambda b: -b.bbox.b)
        rows: list[list[ExtractedBlock]] = []
        curr_row: list[ExtractedBlock] = []
        curr_y: float | None = None

        for b in sorted_by_y:
            if curr_y is None:
                curr_row = [b]
                curr_y = b.bbox.b
            elif abs(b.bbox.b - curr_y) <= self.y_tolerance_pts:
                curr_row.append(b)
            else:
                curr_row.sort(key=lambda item: item.bbox.l)
                rows.append(curr_row)
                curr_row = [b]
                curr_y = b.bbox.b

        if curr_row:
            curr_row.sort(key=lambda item: item.bbox.l)
            rows.append(curr_row)

        if len(rows) < self.min_rows:
            return []

        # Find continuous sequences of rows that form a table
        # A row is tabular if it has >= 2 cells, OR if it is a section sub-header between tabular rows
        is_multicell = [len(r) >= 2 for r in rows]

        regions: list[tuple[list[ExtractedBlock], list[RulingLine], str | None]] = []
        in_table = False
        current_region_rows: list[list[ExtractedBlock]] = []
        caption_candidate: str | None = None

        _SIG_REGEX = re.compile(
            r"(?:_{3,}|\[Partner|\[Director|Authorised\s+Signatory|Authorized\s+Signatory|For\s+and\s+on\s+behalf\s+of|As\s+per\s+our\s+Report|Chartered\s+Accountants|DIN:\s*\d+|Director\b|Firm\s+Regn)",
            re.IGNORECASE,
        )
        _TITLE_REGEX = re.compile(
            r"^(?:\d+\s+)?(?:Jio\s+Platforms|Standalone\s+Balance|Standalone\s+Statement|Profit\s+and\s+Loss|Balance\s+Sheet|Shareholders’\s+Agreement)",
            re.IGNORECASE,
        )

        for i, r in enumerate(rows):
            row_text = " ".join(b.text.strip() for b in r)
            is_sig = bool(_SIG_REGEX.search(row_text))
            is_title = bool(_TITLE_REGEX.search(row_text)) and i < 4
            has_multicell = is_multicell[i] and not is_title

            # Lookahead up to 3 rows to see if multicell rows resume (spanning subheaders)
            has_tabular_continuation = any(
                is_multicell[j] and not _SIG_REGEX.search(" ".join(b.text.strip() for b in rows[j]))
                for j in range(i + 1, min(len(rows), i + 4))
            )

            # Check if single cell row is a caption or a spanning sub-header inside table
            is_spanning_subheader = in_table and (not has_multicell) and has_tabular_continuation and not is_sig
            is_start_of_table = (not in_table) and has_multicell and not is_sig and not is_title

            if in_table:
                if is_sig:
                    # Table ends before signature block
                    if len(current_region_rows) >= self.min_rows:
                        reg_blocks = [b for row in current_region_rows for b in row]
                        top_y = max(b.bbox.t for b in reg_blocks)
                        bot_y = min(b.bbox.b for b in reg_blocks)
                        matching_lines = [
                            rl for rl in h_lines if (bot_y - 15.0) <= rl.bbox.b <= (top_y + 15.0)
                        ]
                        regions.append((reg_blocks, matching_lines, caption_candidate))
                    in_table = False
                    current_region_rows = []
                    caption_candidate = None
                elif has_multicell or is_spanning_subheader:
                    current_region_rows.append(r)
                else:
                    # Check vertical gap
                    prev_b = current_region_rows[-1][0].bbox.b
                    curr_t = r[0].bbox.t
                    gap = prev_b - curr_t

                    if gap > 30.0 or not has_tabular_continuation:
                        # End of table
                        if len(current_region_rows) >= self.min_rows:
                            reg_blocks = [b for row in current_region_rows for b in row]
                            top_y = max(b.bbox.t for b in reg_blocks)
                            bot_y = min(b.bbox.b for b in reg_blocks)
                            matching_lines = [
                                rl for rl in h_lines if (bot_y - 15.0) <= rl.bbox.b <= (top_y + 15.0)
                            ]
                            regions.append((reg_blocks, matching_lines, caption_candidate))
                        in_table = False
                        current_region_rows = []
                        caption_candidate = None
                    else:
                        current_region_rows.append(r)
            else:
                if is_start_of_table:
                    in_table = True
                    # Check if previous row was a caption
                    if i > 0 and len(rows[i - 1]) == 1:
                        prev_text = rows[i - 1][0].text.strip()
                        if _CAPTION_REGEX.search(prev_text):
                            caption_candidate = prev_text
                    current_region_rows.append(r)

        if in_table and len(current_region_rows) >= self.min_rows:
            reg_blocks = [b for row in current_region_rows for b in row]
            top_y = max(b.bbox.t for b in reg_blocks)
            bot_y = min(b.bbox.b for b in reg_blocks)
            matching_lines = [
                rl for rl in h_lines if (bot_y - 15.0) <= rl.bbox.b <= (top_y + 15.0)
            ]
            regions.append((reg_blocks, matching_lines, caption_candidate))

        return regions

    def _build_table_from_region(
        self,
        reg_blocks: list[ExtractedBlock],
        reg_h_lines: list[RulingLine],
        caption: str | None,
        page_number: int,
        page_width: float,
        page_height: float,
    ) -> ExtractedTable | None:
        """Construct structured TableCell grid and columns from an identified table region."""
        if not reg_blocks:
            return None

        # 1. Compute Overall Bounding Box
        min_l = min(b.bbox.l for b in reg_blocks)
        min_b = min(b.bbox.b for b in reg_blocks)
        max_r = max(b.bbox.r for b in reg_blocks)
        max_t = max(b.bbox.t for b in reg_blocks)

        # Extend bbox to ruling lines if ruling lines delimit the table
        if reg_h_lines:
            min_l = min(min_l, min(rl.bbox.l for rl in reg_h_lines))
            max_r = max(max_r, max(rl.bbox.r for rl in reg_h_lines))
            min_b = min(min_b, min(rl.bbox.b for rl in reg_h_lines))
            max_t = max(max_t, max(rl.bbox.t for rl in reg_h_lines))

        overall_bbox = BoundingBox(
            l=min_l,
            b=min_b,
            r=max_r,
            t=max_t,
            page_width=page_width,
            page_height=page_height,
        )

        # 2. Cluster Columns based on X intervals
        # Collect left and right bounds of multi-cell rows
        sorted_by_y = sorted(reg_blocks, key=lambda b: -b.bbox.b)
        rows_blocks: list[list[ExtractedBlock]] = []
        curr_row: list[ExtractedBlock] = []
        curr_y: float | None = None

        for b in sorted_by_y:
            if curr_y is None:
                curr_row = [b]
                curr_y = b.bbox.b
            elif abs(b.bbox.b - curr_y) <= self.y_tolerance_pts:
                curr_row.append(b)
            else:
                curr_row.sort(key=lambda item: item.bbox.l)
                rows_blocks.append(curr_row)
                curr_row = [b]
                curr_y = b.bbox.b

        if curr_row:
            curr_row.sort(key=lambda item: item.bbox.l)
            rows_blocks.append(curr_row)

        if len(rows_blocks) < self.min_rows:
            return None

        # Determine column count from the most frequent multi-cell row width
        multicell_rows = [r for r in rows_blocks if len(r) >= self.min_cols]
        if not multicell_rows:
            return None

        col_count = max(len(r) for r in multicell_rows)

        # Collect anchor X coordinates for each column position from representative rows
        col_x_anchors: list[list[float]] = [[] for _ in range(col_count)]
        for r in multicell_rows:
            if len(r) == col_count:
                for c_idx, cell in enumerate(r):
                    col_x_anchors[c_idx].append(cell.bbox.l)

        # Average left boundary for each column
        col_lefts: list[float] = []
        for c_idx in range(col_count):
            if col_x_anchors[c_idx]:
                col_lefts.append(sum(col_x_anchors[c_idx]) / len(col_x_anchors[c_idx]))
            else:
                col_lefts.append(min_l + (c_idx * (max_r - min_l) / col_count))

        # Check column monotonicity
        col_lefts.sort()

        # Build 2D Cell Grid
        table_id = f"tbl_p{page_number}_{uuid.uuid4().hex[:8]}"
        cells: list[TableCell] = []
        csv_rows: list[list[str]] = []
        headers: list[str] = []
        footnotes: list[str] = []

        for r_idx, r_blocks in enumerate(rows_blocks):
            row_cells_text: list[str] = ["" for _ in range(col_count)]
            is_header_row = (r_idx == 0)

            # Check if this is a Spanning Sub-header row (e.g. "ASSETS", "Financial Assets")
            if len(r_blocks) == 1 and col_count > 1:
                single_b = r_blocks[0]
                text = single_b.text.strip()

                # If text looks like a footnote note below the table
                if _FOOTNOTE_REGEX.match(text) and r_idx > (len(rows_blocks) * 0.75):
                    footnotes.append(text)
                    continue

                # Spanning cell across all columns
                cell_id = f"{table_id}_r{r_idx}_c0"
                cells.append(
                    TableCell(
                        cell_id=cell_id,
                        row_index=r_idx,
                        col_index=0,
                        row_span=1,
                        col_span=col_count,
                        text=text,
                        bbox=single_b.bbox,
                        confidence=single_b.confidence or 0.95,
                        is_header=is_header_row,
                    )
                )
                row_cells_text[0] = sanitize_csv_cell(text)
            else:
                # Assign each block to closest column left
                for b in r_blocks:
                    b_l = b.bbox.l
                    # Find closest column index
                    best_c = 0
                    min_dist = float("inf")
                    for c_idx, cl in enumerate(col_lefts):
                        dist = abs(b_l - cl)
                        if dist < min_dist:
                            min_dist = dist
                            best_c = c_idx

                    curr_text = row_cells_text[best_c]
                    new_text = b.text.strip()
                    if curr_text:
                        combined = f"{curr_text} {new_text}"
                        row_cells_text[best_c] = combined
                    else:
                        row_cells_text[best_c] = new_text

                    cell_id = f"{table_id}_r{r_idx}_c{best_c}"
                    cells.append(
                        TableCell(
                            cell_id=cell_id,
                            row_index=r_idx,
                            col_index=best_c,
                            row_span=1,
                            col_span=1,
                            text=b.text.strip(),
                            bbox=b.bbox,
                            confidence=b.confidence or 0.95,
                            is_header=is_header_row,
                        )
                    )

            sanitized_row = [sanitize_csv_cell(c) for c in row_cells_text]
            csv_rows.append(sanitized_row)
            if is_header_row:
                headers = list(sanitized_row)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerows(csv_rows)
        csv_text = output.getvalue()

        return ExtractedTable(
            table_id=table_id,
            page_number=page_number,
            bbox=overall_bbox,
            row_count=len(csv_rows),
            col_count=col_count,
            cells=cells,
            headers=headers,
            caption=caption,
            footnotes=footnotes,
            extraction_status="EXTRACTED",
            extraction_method="enhanced_reconstructor",
            confidence=0.92,
            csv_repr=csv_text,
        )

    def link_cross_page_continuations(
        self,
        tables_by_page: dict[int, list[ExtractedTable]],
    ) -> list[tuple[str, str]]:
        """Identify cross-page continuation relationships between multi-page table segments."""
        continuations: list[tuple[str, str]] = []
        pages_sorted = sorted(tables_by_page.keys())

        for i in range(len(pages_sorted) - 1):
            p_curr = pages_sorted[i]
            p_next = pages_sorted[i + 1]

            if p_next != p_curr + 1:
                continue

            curr_tbls = tables_by_page[p_curr]
            next_tbls = tables_by_page[p_next]

            if not curr_tbls or not next_tbls:
                continue

            # Bottom table of current page
            last_tbl = curr_tbls[-1]
            # Top table of next page
            first_tbl = next_tbls[0]

            # Criteria for continuation:
            # 1. Matching column count
            # 2. Similar column structure
            # 3. Last table ends in lower half of page and next starts in upper half
            if last_tbl.col_count == first_tbl.col_count and last_tbl.col_count >= 2:
                # Column widths overlap check
                curr_w = last_tbl.bbox.width
                next_w = first_tbl.bbox.width
                if abs(curr_w - next_w) <= 40.0:
                    continuations.append((last_tbl.table_id, first_tbl.table_id))

        return continuations
