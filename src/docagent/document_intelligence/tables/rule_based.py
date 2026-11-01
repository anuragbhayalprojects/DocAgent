"""Rule-based table extraction engine for DocAgent (Phase 2B).

Detects tabular regions using columnar alignment, consistent line spacing,
and horizontal baselines. Emits structured TableCell records and CSV representations,
or safely degrades to REGION_ONLY without hallucinating cell data.
"""

import csv
import io
import re
import uuid
from collections.abc import Sequence

from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractedBlock,
    ExtractedTable,
    TableCell,
)
from docagent.document_intelligence.tables.base import BaseTableExtractor

_NUMERIC_PATTERN = re.compile(
    r"^[+-]?\s*[\$€£¥₹]?\s*(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?\s*%?$"
)


def sanitize_csv_cell(value: str) -> str:
    """Sanitize untrusted cell values to prevent CSV formula injection (DDE).

    If the value begins with formula-triggering characters ('=', '@', '|', '+', '-')
    and is not a legitimate numeric or currency literal, it is prefixed with a single
    apostrophe (') to neutralize formula execution in spreadsheet software.

    Legitimate negative numbers (e.g., -100, -$1,234.56, -5.2%) are preserved as-is.
    """
    if not value:
        return value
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


class RuleBasedTableExtractor(BaseTableExtractor):
    """Rule-based tabular layout detector and cell grid builder."""

    def __init__(
        self,
        min_rows: int = 2,
        min_cols: int = 2,
        y_tolerance_pts: float = 4.0,
        x_col_gap_pts: float = 12.0,
    ) -> None:
        """Initialize table extractor.

        Args:
            min_rows: Minimum rows required to classify as a table.
            min_cols: Minimum columns required to classify as a table.
            y_tolerance_pts: Vertical baseline tolerance in points for grouping cells into a row.
            x_col_gap_pts: Minimum horizontal space between distinct columns.
        """
        self.min_rows = min_rows
        self.min_cols = min_cols
        self.y_tolerance_pts = y_tolerance_pts
        self.x_col_gap_pts = x_col_gap_pts

    def extract_tables(
        self,
        blocks: Sequence[ExtractedBlock],
        page_width: float,
        page_height: float,
        page_number: int,
    ) -> list[ExtractedTable]:
        """Extract tables from page blocks using line/span alignment analysis."""
        tables: list[ExtractedTable] = []

        # Strategy 1: Multi-column formatted text blocks (e.g., whitespace-aligned columns)
        for block in blocks:
            table_from_block = self._detect_table_in_block(block, page_number)
            if table_from_block:
                tables.append(table_from_block)

        # Strategy 2: Grid-aligned separate blocks across rows and columns
        grid_tables = self._detect_grid_tables(blocks, page_number)
        for gt in grid_tables:
            # Avoid duplicate table if it overlaps heavily with an already detected table
            if not any(gt.bbox.overlaps(existing.bbox, 0.5) for existing in tables):
                tables.append(gt)

        # Strategy 3: Contiguous single-row blocks with aligned columns
        row_tables = self._detect_consecutive_row_blocks(blocks, page_number)
        for rt in row_tables:
            if not any(rt.bbox.overlaps(existing.bbox, 0.5) for existing in tables):
                tables.append(rt)

        return tables

    def _detect_table_in_block(
        self,
        block: ExtractedBlock,
        page_number: int,
    ) -> ExtractedTable | None:
        """Analyze a single block's lines to determine if it represents a structured table."""
        lines = [line.strip() for line in block.text.split("\n") if line.strip()]
        if len(lines) < self.min_rows:
            return None

        # Check if lines have multiple whitespace-separated columns (>= 2 spaces or tabs)
        split_rows: list[list[str]] = []
        for line in lines:
            parts = [p.strip() for p in re.split(r"\t+|\s{2,}", line) if p.strip()]
            split_rows.append(parts)

        col_counts = [len(r) for r in split_rows]
        if not col_counts or max(col_counts) < self.min_cols:
            return None

        # Check consistency: at least 70% of lines must have >= min_cols
        multicell_rows = sum(1 for c in col_counts if c >= self.min_cols)
        if (multicell_rows / len(lines)) < 0.7:
            return None

        max_cols = max(col_counts)
        table_id = f"tbl_{page_number}_{uuid.uuid4().hex[:8]}"

        # Ambiguity check: if column counts vary wildly and cannot be aligned
        is_ambiguous = (max(col_counts) - min(col_counts)) > 3

        if is_ambiguous:
            return ExtractedTable(
                table_id=table_id,
                page_number=page_number,
                bbox=block.bbox,
                row_count=len(lines),
                col_count=max_cols,
                cells=[],
                extraction_status="REGION_ONLY",
                extraction_method="rule_based",
                confidence=0.5,
                csv_repr=None,
            )

        # Build clean cells and CSV
        cells: list[TableCell] = []
        csv_rows: list[list[str]] = []

        line_height_pts = block.bbox.height / max(1, len(split_rows))
        col_width_pts = block.bbox.width / max(1, max_cols)

        for r_idx, row_parts in enumerate(split_rows):
            row_cells: list[str] = []
            y_top = block.bbox.t - (r_idx * line_height_pts)
            y_bot = y_top - line_height_pts

            for c_idx in range(max_cols):
                cell_text = row_parts[c_idx] if c_idx < len(row_parts) else ""
                row_cells.append(sanitize_csv_cell(cell_text))

                cell_x_left = block.bbox.l + (c_idx * col_width_pts)
                cell_x_right = cell_x_left + col_width_pts

                cell_bbox = BoundingBox(
                    l=cell_x_left,
                    b=y_bot,
                    r=cell_x_right,
                    t=y_top,
                    page_width=block.bbox.page_width,
                    page_height=block.bbox.page_height,
                )

                cells.append(
                    TableCell(
                        cell_id=f"{table_id}_r{r_idx}_c{c_idx}",
                        row_index=r_idx,
                        col_index=c_idx,
                        row_span=1,
                        col_span=1,
                        text=cell_text,
                        bbox=cell_bbox,
                        confidence=block.confidence,
                        is_header=(r_idx == 0),
                    )
                )
            csv_rows.append(row_cells)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerows(csv_rows)
        csv_text = output.getvalue()

        return ExtractedTable(
            table_id=table_id,
            page_number=page_number,
            bbox=block.bbox,
            row_count=len(split_rows),
            col_count=max_cols,
            cells=cells,
            extraction_status="EXTRACTED",
            extraction_method="rule_based",
            confidence=0.85,
            csv_repr=csv_text,
        )

    def _detect_grid_tables(
        self,
        blocks: Sequence[ExtractedBlock],
        page_number: int,
    ) -> list[ExtractedTable]:
        """Detect tables formed by a collection of spatially aligned individual blocks."""
        if len(blocks) < (self.min_rows * self.min_cols):
            return []

        # Group blocks by approximate vertical baseline
        # In PDF coordinates, blocks on same row share approximately same bottom coordinate `b`
        sorted_by_y = sorted(blocks, key=lambda b: -b.bbox.b)
        rows: list[list[ExtractedBlock]] = []

        current_row: list[ExtractedBlock] = []
        current_y: float | None = None

        for b in sorted_by_y:
            if current_y is None:
                current_row = [b]
                current_y = b.bbox.b
            elif abs(b.bbox.b - current_y) <= self.y_tolerance_pts:
                current_row.append(b)
            else:
                if len(current_row) >= self.min_cols:
                    # Sort row left-to-right
                    current_row.sort(key=lambda item: item.bbox.l)
                    rows.append(current_row)
                current_row = [b]
                current_y = b.bbox.b

        if len(current_row) >= self.min_cols:
            current_row.sort(key=lambda item: item.bbox.l)
            rows.append(current_row)

        if len(rows) < self.min_rows:
            return []

        # Find contiguous rows that have consistent column alignments
        table_candidates: list[list[list[ExtractedBlock]]] = []
        current_candidate: list[list[ExtractedBlock]] = [rows[0]]

        for i in range(1, len(rows)):
            prev_row = current_candidate[-1]
            curr_row = rows[i]

            # Check column count alignment
            if abs(len(prev_row) - len(curr_row)) <= 1:
                current_candidate.append(curr_row)
            else:
                if len(current_candidate) >= self.min_rows:
                    table_candidates.append(current_candidate)
                current_candidate = [curr_row]

        if len(current_candidate) >= self.min_rows:
            table_candidates.append(current_candidate)

        results: list[ExtractedTable] = []
        for cand_rows in table_candidates:
            all_blocks = [b for r in cand_rows for b in r]
            min_l = min(b.bbox.l for b in all_blocks)
            min_b = min(b.bbox.b for b in all_blocks)
            max_r = max(b.bbox.r for b in all_blocks)
            max_t = max(b.bbox.t for b in all_blocks)

            overall_bbox = BoundingBox(
                l=min_l,
                b=min_b,
                r=max_r,
                t=max_t,
                page_width=blocks[0].bbox.page_width if blocks else None,
                page_height=blocks[0].bbox.page_height if blocks else None,
            )

            col_count = max(len(r) for r in cand_rows)
            table_id = f"tbl_grid_{page_number}_{uuid.uuid4().hex[:8]}"

            cells: list[TableCell] = []
            csv_rows: list[list[str]] = []

            for r_idx, row_blocks in enumerate(cand_rows):
                csv_line: list[str] = []
                for c_idx, cell_block in enumerate(row_blocks):
                    cell_text = cell_block.text.strip()
                    csv_line.append(sanitize_csv_cell(cell_text))
                    cells.append(
                        TableCell(
                            cell_id=f"{table_id}_r{r_idx}_c{c_idx}",
                            row_index=r_idx,
                            col_index=c_idx,
                            row_span=1,
                            col_span=1,
                            text=cell_text,
                            bbox=cell_block.bbox,
                            confidence=cell_block.confidence,
                            is_header=(r_idx == 0),
                        )
                    )
                # Pad if fewer columns
                while len(csv_line) < col_count:
                    csv_line.append("")
                csv_rows.append(csv_line)

            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerows(csv_rows)
            csv_text = output.getvalue()

            results.append(
                ExtractedTable(
                    table_id=table_id,
                    page_number=page_number,
                    bbox=overall_bbox,
                    row_count=len(cand_rows),
                    col_count=col_count,
                    cells=cells,
                    extraction_status="EXTRACTED",
                    extraction_method="rule_based",
                    confidence=0.80,
                    csv_repr=csv_text,
                )
            )

        return results

    def _detect_consecutive_row_blocks(
        self,
        blocks: Sequence[ExtractedBlock],
        page_number: int,
    ) -> list[ExtractedTable]:
        """Detect tables formed by contiguous single-row blocks with column alignments."""
        # Filter candidate blocks: non-empty, single line, multiple tokens
        candidates: list[tuple[ExtractedBlock, list[str]]] = []
        for b in blocks:
            # Skip if explicitly marked header or footer
            if getattr(b, "block_type", None) in ("header", "footer"):
                continue
            block_lines = [line.strip() for line in b.text.split("\n") if line.strip()]
            if len(block_lines) == 1:
                tokens = [t.strip() for t in re.split(r"\t+|\s{2,}", block_lines[0]) if t.strip()]
                if len(tokens) >= self.min_cols:
                    candidates.append((b, tokens))
                elif len(tokens) == 1:
                    # Try single whitespace split if tokens look like tabular words
                    words = [w.strip() for w in block_lines[0].split() if w.strip()]
                    if len(words) >= self.min_cols and len(block_lines[0]) < 100:
                        candidates.append((b, words))

        if len(candidates) < self.min_rows:
            return []

        # Sort candidates top-to-bottom
        sorted_cands = sorted(candidates, key=lambda pair: -pair[0].bbox.b)

        groups: list[list[tuple[ExtractedBlock, list[str]]]] = []
        current_group: list[tuple[ExtractedBlock, list[str]]] = [sorted_cands[0]]

        for i in range(1, len(sorted_cands)):
            prev_b, prev_toks = current_group[-1]
            curr_b, curr_toks = sorted_cands[i]

            # Check vertical proximity (within 35 pts) and column count consistency
            v_gap = prev_b.bbox.b - curr_b.bbox.t
            col_diff = abs(len(prev_toks) - len(curr_toks))

            if -5.0 <= v_gap <= 35.0 and col_diff <= 1:
                current_group.append((curr_b, curr_toks))
            else:
                if len(current_group) >= self.min_rows:
                    groups.append(current_group)
                current_group = [(curr_b, curr_toks)]

        if len(current_group) >= self.min_rows:
            groups.append(current_group)

        tables: list[ExtractedTable] = []
        for grp in groups:
            grp_blocks = [item[0] for item in grp]
            min_l = min(b.bbox.l for b in grp_blocks)
            min_b = min(b.bbox.b for b in grp_blocks)
            max_r = max(b.bbox.r for b in grp_blocks)
            max_t = max(b.bbox.t for b in grp_blocks)

            overall_bbox = BoundingBox(
                l=min_l,
                b=min_b,
                r=max_r,
                t=max_t,
                page_width=grp_blocks[0].bbox.page_width,
                page_height=grp_blocks[0].bbox.page_height,
            )

            max_cols = max(len(item[1]) for item in grp)
            table_id = f"tbl_rows_{page_number}_{uuid.uuid4().hex[:8]}"

            cells: list[TableCell] = []
            csv_rows: list[list[str]] = []

            for r_idx, (b, tokens) in enumerate(grp):
                csv_line: list[str] = []
                col_w = b.bbox.width / max(1, max_cols)

                for c_idx in range(max_cols):
                    cell_text = tokens[c_idx] if c_idx < len(tokens) else ""
                    csv_line.append(sanitize_csv_cell(cell_text))

                    c_bbox = BoundingBox(
                        l=b.bbox.l + (c_idx * col_w),
                        b=b.bbox.b,
                        r=b.bbox.l + ((c_idx + 1) * col_w),
                        t=b.bbox.t,
                        page_width=b.bbox.page_width,
                        page_height=b.bbox.page_height,
                    )

                    cells.append(
                        TableCell(
                            cell_id=f"{table_id}_r{r_idx}_c{c_idx}",
                            row_index=r_idx,
                            col_index=c_idx,
                            row_span=1,
                            col_span=1,
                            text=cell_text,
                            bbox=c_bbox,
                            confidence=b.confidence,
                            is_header=(r_idx == 0),
                        )
                    )
                csv_rows.append(csv_line)

            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerows(csv_rows)
            csv_text = output.getvalue()

            tables.append(
                ExtractedTable(
                    table_id=table_id,
                    page_number=page_number,
                    bbox=overall_bbox,
                    row_count=len(grp),
                    col_count=max_cols,
                    cells=cells,
                    extraction_status="EXTRACTED",
                    extraction_method="rule_based",
                    confidence=0.85,
                    csv_repr=csv_text,
                )
            )

        return tables
