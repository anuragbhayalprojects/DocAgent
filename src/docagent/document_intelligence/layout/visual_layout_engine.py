"""Visual Layout Understanding Engine for DocAgent (Stage 2).

Analyzes vector ruling lines, spatial page geometry, margin boundaries, columns,
and structural element layout regions.
"""

from __future__ import annotations

import contextlib
import logging
import re
import uuid
from pathlib import Path
from typing import Sequence

import pypdfium2 as pdfium
import yaml

from docagent.document_intelligence.pdfium_lock import PDFIUM_LOCK

from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedPage,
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

logger = logging.getLogger(__name__)

_LIST_PREFIX_REGEX = re.compile(
    r"^(?:[-*•\u2022\u25e6\u2013\u2014]|\(?\d{1,3}[\.\)]|\(?[a-zA-Z][\.\)]|\(?[ivxIVX]{1,5}\))\s+"
)
_CAPTION_REGEX = re.compile(
    r"^(?:Table|Tab\.|Figure|Fig\.|Chart|Exhibit|Schedule|Annexure)\s+[A-Za-z0-9\.\-]+[:\.\-]?\s*",
    re.IGNORECASE,
)
_FOOTNOTE_REGEX = re.compile(
    r"^(?:\*+|\†|\‡|\d+[\.\)]|Note\s*\d*[:\.\-]?|\(?[a-z]\))\s+",
    re.IGNORECASE,
)
_SIGNATURE_KEYWORD_REGEX = re.compile(
    r"(?:_{3,}|IN\s+WITNESS\s+WHEREOF|SIGNED\s+AND\s+DELIVERED|Authorised\s+Signatory|Authorized\s+Signatory|For\s+and\s+on\s+behalf\s+of|bearing\s+the\s+following\s+legally\s+binding\s+signatures|DIN:\s*\d+)",
    re.IGNORECASE,
)


class VisualLayoutEngine:
    """Engine that computes geometric page structure, ruling lines, and visual layout regions."""

    def __init__(
        self,
        header_margin_pct: float = 0.10,
        footer_margin_pct: float = 0.10,
        column_gutter_min_pts: float = 14.0,
        ruling_line_min_length_pts: float = 15.0,
        ruling_line_max_thickness_pts: float = 3.0,
    ) -> None:
        self.header_margin_pct = header_margin_pct
        self.footer_margin_pct = footer_margin_pct
        self.column_gutter_min_pts = column_gutter_min_pts
        self.ruling_line_min_length_pts = ruling_line_min_length_pts
        self.ruling_line_max_thickness_pts = ruling_line_max_thickness_pts

    @classmethod
    def from_yaml(
        cls, path: Path | str = "config/document_processing/thresholds.yaml"
    ) -> VisualLayoutEngine:
        """Instantiate VisualLayoutEngine with parameters from central configuration."""
        p = Path(path)
        if not p.exists():
            return cls()
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        lt = data.get("layout_thresholds", {})
        return cls(
            header_margin_pct=float(lt.get("header_margin_pct", 0.10)),
            footer_margin_pct=float(lt.get("footer_margin_pct", 0.10)),
            column_gutter_min_pts=float(lt.get("column_gutter_min_pts", 14.0)),
            ruling_line_min_length_pts=float(lt.get("ruling_line_min_length_pts", 15.0)),
            ruling_line_max_thickness_pts=float(lt.get("ruling_line_max_thickness_pts", 3.0)),
        )

    def extract_ruling_lines_from_pdf(
        self,
        pdf_path: Path | str,
        page_number: int,
    ) -> list[RulingLine]:
        """Extract genuine vector path ruling lines from PDFium page objects."""
        path = Path(pdf_path)
        if not path.exists():
            return []

        ruling_lines: list[RulingLine] = []
        doc = None
        try:
            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(path)
                if page_number < 1 or page_number > len(doc):
                    return []
                page = doc.get_page(page_number - 1)
                line_idx = 1

                for obj in page.get_objects():
                    if obj.type == 2:  # FPDF_PAGEOBJ_PATH
                        l, b, r, t = obj.get_bounds()
                        w = r - l
                        h = t - b

                        # Horizontal line: thin height, substantial width
                        if h <= self.ruling_line_max_thickness_pts and w >= self.ruling_line_min_length_pts:
                            ruling_lines.append(
                                RulingLine(
                                    line_id=f"line_h_p{page_number}_{line_idx}",
                                    page_number=page_number,
                                    orientation="horizontal",
                                    x1=l,
                                    y1=(b + t) / 2.0,
                                    x2=r,
                                    y2=(b + t) / 2.0,
                                    length_pts=w,
                                    thickness_pts=max(0.2, h),
                                    bbox=BoundingBox(l=l, b=b, r=r, t=t),
                                )
                            )
                            line_idx += 1
                        # Vertical line: thin width, substantial height
                        elif w <= self.ruling_line_max_thickness_pts and h >= self.ruling_line_min_length_pts:
                            ruling_lines.append(
                                RulingLine(
                                    line_id=f"line_v_p{page_number}_{line_idx}",
                                    page_number=page_number,
                                    orientation="vertical",
                                    x1=(l + r) / 2.0,
                                    y1=b,
                                    x2=(l + r) / 2.0,
                                    y2=t,
                                    length_pts=h,
                                    thickness_pts=max(0.2, w),
                                    bbox=BoundingBox(l=l, b=b, r=r, t=t),
                                )
                            )
                            line_idx += 1
        except Exception as e:
            logger.warning("Failed to extract vector ruling lines for page %d: %s", page_number, e)
        finally:
            if doc is not None:
                with contextlib.suppress(Exception):
                    doc.close()

        return ruling_lines

    def analyze_page_layout(
        self,
        page: ExtractedPage,
        pdf_path: Path | str | None = None,
    ) -> VisualLayoutAnalysisResult:
        """Perform comprehensive visual layout analysis on an extracted page."""
        page_num = page.page_number
        w_pts = float(page.width_pts)
        h_pts = float(page.height_pts)
        orientation = "landscape" if w_pts > h_pts else "portrait"

        # 1. Extract ruling lines
        ruling_lines: list[RulingLine] = []
        if pdf_path:
            ruling_lines = self.extract_ruling_lines_from_pdf(pdf_path, page_num)

        # 2. Compute Geometry and Margins
        all_boxes: list[BoundingBox] = [b.bbox for b in page.blocks if b.bbox]
        all_boxes.extend([rl.bbox for rl in ruling_lines])

        if all_boxes:
            min_l = max(0.0, min(b.l for b in all_boxes))
            min_b = max(0.0, min(b.b for b in all_boxes))
            max_r = min(w_pts, max(b.r for b in all_boxes))
            max_t = min(h_pts, max(b.t for b in all_boxes))

            margins = {
                "left": round(min_l, 2),
                "right": round(w_pts - max_r, 2),
                "top": round(h_pts - max_t, 2),
                "bottom": round(min_b, 2),
            }
            content_bbox = BoundingBox(l=min_l, b=min_b, r=max_r, t=max_t)
        else:
            margins = {"left": 54.0, "right": 54.0, "top": 54.0, "bottom": 54.0}
            content_bbox = BoundingBox(l=54.0, b=54.0, r=w_pts - 54.0, t=h_pts - 54.0)

        header_region = BoundingBox(
            l=margins["left"],
            b=h_pts * (1.0 - self.header_margin_pct),
            r=w_pts - margins["right"],
            t=h_pts,
        )
        footer_region = BoundingBox(
            l=margins["left"],
            b=0.0,
            r=w_pts - margins["right"],
            t=h_pts * self.footer_margin_pct,
        )

        # 3. Detect Columns
        columns, gutters = self._detect_columns(page.blocks, w_pts, margins)

        # 4. Compute Vertical Gaps
        vertical_gaps = self._compute_vertical_gaps(page.blocks)

        geometry = PageGeometry(
            page_number=page_num,
            width_pts=w_pts,
            height_pts=h_pts,
            orientation=orientation,
            rotation=page.rotation,
            margins=margins,
            content_bbox=content_bbox,
            header_region=header_region,
            footer_region=footer_region,
            column_count=len(columns),
            columns=columns,
            vertical_gaps=vertical_gaps,
            horizontal_gutters=gutters,
        )

        # 5. Classify Layout Regions
        regions = self._classify_layout_regions(page, ruling_lines, geometry)

        # 6. Build Visual Hierarchy
        hierarchy = self._build_visual_hierarchy(regions, page)

        return VisualLayoutAnalysisResult(
            page_number=page_num,
            geometry=geometry,
            regions=regions,
            visual_hierarchy=hierarchy,
            ruling_lines=ruling_lines,
            warnings=[],
        )

    def _detect_columns(
        self,
        blocks: Sequence[ExtractedBlock],
        page_width: float,
        margins: dict[str, float],
    ) -> tuple[list[ColumnDefinition], list[float]]:
        """Identify multi-column layout structures and inter-column gutters."""
        body_blocks = [
            b
            for b in blocks
            if b.block_type not in (BlockType.HEADER, BlockType.FOOTER) and b.bbox and b.bbox.width > 30.0
        ]
        if len(body_blocks) < 4:
            return (
                [
                    ColumnDefinition(
                        column_index=0,
                        left_pt=margins["left"],
                        right_pt=page_width - margins["right"],
                        width_pt=round(page_width - margins["left"] - margins["right"], 2),
                        block_count=len(body_blocks),
                    )
                ],
                [],
            )

        # Sort blocks left to right by center X
        center_xs = [(b.bbox.l + b.bbox.r) / 2.0 for b in body_blocks]
        midpoint = page_width / 2.0

        left_cluster = [b for b in body_blocks if (b.bbox.l + b.bbox.r) / 2.0 < midpoint]
        right_cluster = [b for b in body_blocks if (b.bbox.l + b.bbox.r) / 2.0 >= midpoint]

        # Check if 2 distinct non-overlapping columns exist
        if len(left_cluster) >= 2 and len(right_cluster) >= 2:
            left_col_max_r = max(b.bbox.r for b in left_cluster)
            right_col_min_l = min(b.bbox.l for b in right_cluster)
            gutter = right_col_min_l - left_col_max_r

            if gutter >= self.column_gutter_min_pts:
                col0 = ColumnDefinition(
                    column_index=0,
                    left_pt=round(min(b.bbox.l for b in left_cluster), 2),
                    right_pt=round(left_col_max_r, 2),
                    width_pt=round(left_col_max_r - min(b.bbox.l for b in left_cluster), 2),
                    block_count=len(left_cluster),
                )
                col1 = ColumnDefinition(
                    column_index=1,
                    left_pt=round(right_col_min_l, 2),
                    right_pt=round(max(b.bbox.r for b in right_cluster), 2),
                    width_pt=round(max(b.bbox.r for b in right_cluster) - right_col_min_l, 2),
                    block_count=len(right_cluster),
                )
                return [col0, col1], [round(gutter, 2)]

        # Default: Single column
        min_l = min(b.bbox.l for b in body_blocks)
        max_r = max(b.bbox.r for b in body_blocks)
        return (
            [
                ColumnDefinition(
                    column_index=0,
                    left_pt=round(min_l, 2),
                    right_pt=round(max_r, 2),
                    width_pt=round(max_r - min_l, 2),
                    block_count=len(body_blocks),
                )
            ],
            [],
        )

    def _compute_vertical_gaps(self, blocks: Sequence[ExtractedBlock]) -> list[float]:
        """Calculate vertical gaps between consecutive blocks in reading order."""
        if len(blocks) < 2:
            return []
        sorted_blocks = sorted(blocks, key=lambda b: (-b.bbox.t, b.bbox.l))
        gaps: list[float] = []
        for i in range(len(sorted_blocks) - 1):
            curr_b = sorted_blocks[i]
            next_b = sorted_blocks[i + 1]
            gap = curr_b.bbox.b - next_b.bbox.t
            if gap > 0:
                gaps.append(round(gap, 2))
        return gaps

    def _classify_layout_regions(
        self,
        page: ExtractedPage,
        ruling_lines: list[RulingLine],
        geometry: PageGeometry,
    ) -> list[LayoutRegion]:
        """Classify each page block and group them into cohesive layout regions."""
        regions: list[LayoutRegion] = []
        reg_idx = 1
        page_num = page.page_number

        # Map existing tables from page
        for t in page.tables:
            tb = t.bbox
            t_conf = float(t.confidence or 0.90)
            if t_conf > 1.0:
                t_conf = t_conf / 100.0
            t_conf = max(0.0, min(1.0, t_conf))
            regions.append(
                LayoutRegion(
                    region_id=f"reg_tbl_p{page_num}_{reg_idx}",
                    page_number=page_num,
                    region_type=LayoutRegionType.TABLE,
                    bbox=tb,
                    reading_order=reg_idx,
                    confidence=t_conf,
                    alignment="center",
                    text_preview=f"Table ({t.row_count}x{t.col_count})",
                    provenance=f"table_engine:{t.extraction_method}",
                    metadata={"row_count": t.row_count, "col_count": t.col_count, "table_id": t.table_id},
                )
            )
            reg_idx += 1

        # Process each block
        for b in page.blocks:
            # Check if block is inside any table region
            inside_table = any(b.bbox.overlaps(t.bbox, 0.70) for t in page.tables)
            if inside_table:
                continue

            text = b.text.strip()
            if not text:
                continue

            # Determine region type
            rtype = LayoutRegionType.PARAGRAPH
            alignment = "left"
            b_mid_x = (b.bbox.l + b.bbox.r) / 2.0
            p_mid_x = geometry.width_pts / 2.0

            if abs(b_mid_x - p_mid_x) < 20.0 and b.bbox.width < (geometry.width_pts * 0.7):
                alignment = "center"
            elif b.bbox.l > (geometry.width_pts * 0.55):
                alignment = "right"

            # Check Header / Footer zones
            if b.bbox.t >= (geometry.height_pts * (1.0 - self.header_margin_pct)):
                rtype = LayoutRegionType.HEADER
            elif b.bbox.b <= (geometry.height_pts * self.footer_margin_pct):
                rtype = LayoutRegionType.FOOTER
            elif _SIGNATURE_KEYWORD_REGEX.search(text):
                rtype = LayoutRegionType.SIGNATURE
            elif _CAPTION_REGEX.match(text):
                rtype = LayoutRegionType.CAPTION
            elif _FOOTNOTE_REGEX.match(text):
                rtype = LayoutRegionType.FOOTNOTE
            elif _LIST_PREFIX_REGEX.match(text):
                rtype = LayoutRegionType.LIST
            elif b.block_type == BlockType.HEADING:
                rtype = LayoutRegionType.HEADING

            indentation = max(0.0, b.bbox.l - geometry.margins["left"])
            b_conf = float(b.confidence or 0.95)
            if b_conf > 1.0:
                b_conf = b_conf / 100.0
            b_conf = max(0.0, min(1.0, b_conf))

            regions.append(
                LayoutRegion(
                    region_id=f"reg_p{page_num}_{reg_idx}",
                    page_number=page_num,
                    region_type=rtype,
                    bbox=b.bbox,
                    reading_order=b.reading_order or reg_idx,
                    confidence=b_conf,
                    indentation_pts=round(indentation, 2),
                    alignment=alignment,
                    child_block_ids=[b.block_id],
                    text_preview=text[:120].replace("\n", " "),
                    provenance=b.extraction_method or "native_pdf",
                )
            )
            reg_idx += 1

        # Sort regions in visual reading order (top-down, left-right)
        regions.sort(key=lambda r: (-r.bbox.t, r.bbox.l))
        # Re-index reading order
        reordered: list[LayoutRegion] = []
        for idx, reg in enumerate(regions, 1):
            reordered.append(
                LayoutRegion(
                    region_id=reg.region_id,
                    page_number=reg.page_number,
                    region_type=reg.region_type,
                    bbox=reg.bbox,
                    reading_order=idx,
                    confidence=reg.confidence,
                    indentation_pts=reg.indentation_pts,
                    alignment=reg.alignment,
                    child_block_ids=reg.child_block_ids,
                    associated_caption_id=reg.associated_caption_id,
                    associated_footnote_ids=reg.associated_footnote_ids,
                    text_preview=reg.text_preview,
                    provenance=reg.provenance,
                    metadata=reg.metadata,
                )
            )

        return reordered

    def _build_visual_hierarchy(
        self,
        regions: Sequence[LayoutRegion],
        page: ExtractedPage,
    ) -> VisualHierarchy:
        """Establish structural associations between captions, tables, headings, and footnotes."""
        caption_associations: list[dict[str, str]] = []
        footnote_associations: list[dict[str, str]] = []
        heading_levels: dict[str, int] = {}

        tables = [r for r in regions if r.region_type == LayoutRegionType.TABLE]
        captions = [r for r in regions if r.region_type == LayoutRegionType.CAPTION]
        footnotes = [r for r in regions if r.region_type == LayoutRegionType.FOOTNOTE]
        headings = [r for r in regions if r.region_type == LayoutRegionType.HEADING]

        # 1. Heading level heuristic
        for h in headings:
            h_len = len(h.text_preview)
            level = 1 if h_len < 30 else (2 if h_len < 60 else 3)
            heading_levels[h.region_id] = level

        # 2. Table-Caption associations (caption directly above or below table within 40 pts)
        for tbl in tables:
            for cap in captions:
                # Caption above table
                gap_above = cap.bbox.b - tbl.bbox.t
                gap_below = tbl.bbox.b - cap.bbox.t
                if (0 <= gap_above <= 40.0) or (0 <= gap_below <= 40.0):
                    caption_associations.append({"table_id": tbl.region_id, "caption_id": cap.region_id})
                    break

        # 3. Footnote associations (footnote directly below table or at page bottom)
        for fn in footnotes:
            associated_table = None
            min_dist = float("inf")
            for tbl in tables:
                dist = tbl.bbox.b - fn.bbox.t
                if 0 <= dist <= 60.0 and dist < min_dist:
                    min_dist = dist
                    associated_table = tbl.region_id

            if associated_table:
                footnote_associations.append({"target_id": associated_table, "footnote_id": fn.region_id})
            else:
                footnote_associations.append({"target_id": f"page_{page.page_number}", "footnote_id": fn.region_id})

        return VisualHierarchy(
            heading_levels=heading_levels,
            parent_child_relations=[],
            table_caption_associations=caption_associations,
            footnote_associations=footnote_associations,
        )
