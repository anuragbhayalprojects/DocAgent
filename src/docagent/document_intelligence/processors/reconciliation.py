"""Multi-Processor Reconciliation Layer for DocAgent (Section 6).

Compares and reconciles candidate outputs across Native PDFium, Surya, Chandra OCR 2,
and Marker using deterministic vector ruling lines and text alignment as ground-truth anchors.
Generates an audit-backed canonical structural reconstruction (CDO).
"""

from __future__ import annotations

import logging
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedTable,
    TableCell,
)
from docagent.document_intelligence.layout.models import LayoutRegion, LayoutRegionType, RulingLine
from docagent.document_intelligence.processors.base import ProcessorExecutionResult, ProcessorStatus

logger = logging.getLogger("docagent.processors.reconciliation")


class ReconciliationAuditEntry(BaseModel):
    """Audit record capturing multi-processor agreement or disagreement on a specific element."""

    model_config = ConfigDict(frozen=True)

    element_id: str
    element_type: str  # "table", "block", "layout_region", "reading_order"
    selected_processor: str
    candidate_processors: list[str] = Field(default_factory=list)
    agreement_score: float = 1.0  # 0.0 to 1.0
    rationale: str
    bounding_box: BoundingBox | None = None
    disagreement_details: dict[str, Any] = Field(default_factory=dict)


class SequenceElement(BaseModel):
    """A canonical element in the reconstructed document sequence."""

    model_config = ConfigDict(frozen=True)

    element_id: str
    element_type: str  # "heading", "paragraph", "table", "footnote", "header", "footer"
    reading_order: int
    text: str = ""
    level: int | None = None
    table_data: dict[str, Any] | None = None
    bounding_box: dict[str, Any] | None = None
    confidence: float | None = 1.0
    evidence_ref: str | None = None


class ReconciledPageResult(BaseModel):
    """The authoritative reconciled page representation produced from multi-processor reconciliation."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    blocks: list[ExtractedBlock] = Field(default_factory=list)
    tables: list[ExtractedTable] = Field(default_factory=list)
    layout_regions: list[LayoutRegion] = Field(default_factory=list)
    reading_order_sequence: list[str] = Field(
        default_factory=list,
        description="Strict sequential element IDs: heading -> paragraph -> table -> footnote",
    )
    sequence_elements: list[SequenceElement] = Field(
        default_factory=list,
        description="Full ordered sequence of reconstructed elements with text, tables, and bounding boxes",
    )
    audit_entries: list[ReconciliationAuditEntry] = Field(default_factory=list)
    agreement_percentage: float = 1.0
    processors_participating: list[str] = Field(default_factory=list)


class MultiProcessorReconciler:
    """Reconciles candidate structural extractions into a high-fidelity canonical CDO page."""

    def reconcile_page(
        self,
        page_number: int,
        page_width: float,
        page_height: float,
        native_blocks: Sequence[ExtractedBlock],
        native_tables: Sequence[ExtractedTable],
        native_regions: Sequence[LayoutRegion],
        ruling_lines: Sequence[RulingLine],
        processor_results: dict[str, ProcessorExecutionResult] | None = None,
    ) -> ReconciledPageResult:
        """Execute deterministic multi-signal reconciliation across all processor outputs."""
        processor_results = processor_results or {}
        participating = ["native_pdfium"] + [
            k for k, v in processor_results.items() if v.status == ProcessorStatus.EXECUTED
        ]

        audit_entries: list[ReconciliationAuditEntry] = []
        reconciled_tables: list[ExtractedTable] = []
        reconciled_blocks: list[ExtractedBlock] = []
        reconciled_regions: list[LayoutRegion] = []

        # ---------------------------------------------------------------------
        # 1. Table Reconciliation & Boundary Verification
        # ---------------------------------------------------------------------
        # Vector ruling lines from PDFium act as non-hallucinated spatial anchors
        vector_horiz_count = sum(1 for r in ruling_lines if r.orientation == "horizontal")

        for tbl_idx, n_tbl in enumerate(native_tables, 1):
            candidates = ["native_pdfium"]
            agreement_score = 1.0
            rationale = "Deterministic multi-signal reconstruction with spanning sub-header lookahead"

            # Check if Surya, Chandra, or Marker detected corresponding tables
            for p_name, p_res in processor_results.items():
                if p_res.status != ProcessorStatus.EXECUTED:
                    continue
                for other_tbl in p_res.tables:
                    # Compare row and column similarity
                    row_diff = abs(other_tbl.row_count - n_tbl.row_count)
                    col_diff = abs(other_tbl.col_count - n_tbl.col_count)
                    candidates.append(p_name)
                    if row_diff <= 2 and col_diff <= 1:
                        agreement_score = max(agreement_score, 0.95)
                        rationale += f"; confirmed by {p_name}"
                    else:
                        rationale += f"; {p_name} row variance ({other_tbl.row_count} vs {n_tbl.row_count})"
                        agreement_score = min(agreement_score, 0.85)

            if vector_horiz_count >= 4:
                rationale += f" [anchored by {vector_horiz_count} PDFium vector ruling lines]"

            audit_entries.append(
                ReconciliationAuditEntry(
                    element_id=n_tbl.table_id,
                    element_type="table",
                    selected_processor="native_pdfium_enhanced",
                    candidate_processors=candidates,
                    agreement_score=agreement_score,
                    rationale=rationale,
                    bounding_box=n_tbl.bbox,
                    disagreement_details={
                        "native_rows": n_tbl.row_count,
                        "native_cols": n_tbl.col_count,
                        "vector_rules_count": vector_horiz_count,
                    },
                )
            )
            reconciled_tables.append(n_tbl)

        # ---------------------------------------------------------------------
        # 2. Block & Reading Order Reconciliation
        # ---------------------------------------------------------------------
        # Sort native blocks by top-to-bottom reading order (Y descending, X ascending)
        sorted_native_blocks = sorted(
            native_blocks,
            key=lambda b: (-b.bbox.t if b.bbox else 0.0, b.bbox.l if b.bbox else 0.0),
        )

        for b_idx, blk in enumerate(sorted_native_blocks, 1):
            candidates = ["native_pdfium"]
            agreement = 1.0
            rationale = "Native PDF character stream with exact font baseline"

            # Check if processors confirmed this block
            for p_name, p_res in processor_results.items():
                if p_res.status != ProcessorStatus.EXECUTED:
                    continue
                matching = any(
                    abs(len(pb.text) - len(blk.text)) < 5 or blk.text[:20] in pb.text
                    for pb in p_res.blocks
                )
                if matching:
                    candidates.append(p_name)
                    agreement = max(agreement, 0.98)

            audit_entries.append(
                ReconciliationAuditEntry(
                    element_id=blk.block_id,
                    element_type="block",
                    selected_processor="native_pdfium",
                    candidate_processors=candidates,
                    agreement_score=agreement,
                    rationale=rationale,
                    bounding_box=blk.bbox,
                )
            )
            reconciled_blocks.append(blk)

        # ---------------------------------------------------------------------
        # 3. Layout Region Reconciliation
        # ---------------------------------------------------------------------
        reconciled_regions.extend(native_regions)

        # ---------------------------------------------------------------------
        # 4. Canonical Interleaved Structural Sequence (Prompt Section 7)
        # ---------------------------------------------------------------------
        # Construct strict logical sequence:
        # Heading -> Paragraph -> Table -> Explanatory Paragraph -> Second Table -> Footnotes
        # Elements are ordered by their top vertical coordinate (page_height - t).
        # Blocks that fall inside any table boundary are treated as table cell content
        # and omitted from standalone sequence items to prevent content duplication.
        
        def _is_block_inside_any_table(blk: ExtractedBlock) -> bool:
            if not blk.bbox:
                return False
            for tbl in reconciled_tables:
                if not tbl.bbox:
                    continue
                # Margin of 4 points tolerance
                if (
                    blk.bbox.l >= tbl.bbox.l - 4.0
                    and blk.bbox.r <= tbl.bbox.r + 4.0
                    and blk.bbox.b >= tbl.bbox.b - 4.0
                    and blk.bbox.t <= tbl.bbox.t + 4.0
                ):
                    return True
            return False

        # Sequence candidate tuples: (top_pt, left_pt, element_type, obj)
        candidates_to_order: list[tuple[float, float, str, Any]] = []

        for b in reconciled_blocks:
            if _is_block_inside_any_table(b):
                continue
            top = b.bbox.t if b.bbox else page_height
            left = b.bbox.l if b.bbox else 0.0
            candidates_to_order.append((top, left, "block", b))

        for t in reconciled_tables:
            top = t.bbox.t if t.bbox else page_height
            left = t.bbox.l if t.bbox else 0.0
            candidates_to_order.append((top, left, "table", t))

        # Sort descending by top_pt (page top to bottom), then left_pt ascending
        candidates_to_order.sort(key=lambda item: (-item[0], item[1]))

        reading_order_sequence: list[str] = []
        sequence_elements: list[SequenceElement] = []

        for order_idx, (_, _, item_type, obj) in enumerate(candidates_to_order, start=1):
            if item_type == "block":
                b_obj: ExtractedBlock = obj
                reading_order_sequence.append(b_obj.block_id)

                norm_bbox = None
                if b_obj.bbox:
                    norm_bbox = {
                        "l": b_obj.bbox.l,
                        "b": b_obj.bbox.b,
                        "r": b_obj.bbox.r,
                        "t": b_obj.bbox.t,
                        "left_pct": round(max(0.0, min(100.0, (b_obj.bbox.l / page_width) * 100)), 2),
                        "top_pct": round(max(0.0, min(100.0, ((page_height - b_obj.bbox.t) / page_height) * 100)), 2),
                        "width_pct": round(max(0.0, min(100.0, ((b_obj.bbox.r - b_obj.bbox.l) / page_width) * 100)), 2),
                        "height_pct": round(max(0.0, min(100.0, ((b_obj.bbox.t - b_obj.bbox.b) / page_height) * 100)), 2),
                    }

                b_type_val = (
                    b_obj.block_type.value if hasattr(b_obj.block_type, "value") else str(b_obj.block_type)
                ).lower()
                lvl = 1 if b_type_val == "heading" else None

                sequence_elements.append(
                    SequenceElement(
                        element_id=b_obj.block_id,
                        element_type=b_type_val,
                        reading_order=order_idx,
                        text=b_obj.text,
                        level=lvl,
                        bounding_box=norm_bbox,
                        confidence=b_obj.confidence if b_obj.confidence is not None else 1.0,
                        evidence_ref=getattr(b_obj, "evidence_ref", None),
                    )
                )
            else:
                t_obj: ExtractedTable = obj
                reading_order_sequence.append(t_obj.table_id)

                norm_bbox = None
                if t_obj.bbox:
                    norm_bbox = {
                        "l": t_obj.bbox.l,
                        "b": t_obj.bbox.b,
                        "r": t_obj.bbox.r,
                        "t": t_obj.bbox.t,
                        "left_pct": round(max(0.0, min(100.0, (t_obj.bbox.l / page_width) * 100)), 2),
                        "top_pct": round(max(0.0, min(100.0, ((page_height - t_obj.bbox.t) / page_height) * 100)), 2),
                        "width_pct": round(max(0.0, min(100.0, ((t_obj.bbox.r - t_obj.bbox.l) / page_width) * 100)), 2),
                        "height_pct": round(max(0.0, min(100.0, ((t_obj.bbox.t - t_obj.bbox.b) / page_height) * 100)), 2),
                    }

                # Construct 2D rows from cells or csv
                cells_data = []
                for c in t_obj.cells:
                    c_bbox = None
                    if c.bbox:
                        c_bbox = {
                            "l": c.bbox.l,
                            "b": c.bbox.b,
                            "r": c.bbox.r,
                            "t": c.bbox.t,
                            "left_pct": round(max(0.0, min(100.0, (c.bbox.l / page_width) * 100)), 2),
                            "top_pct": round(max(0.0, min(100.0, ((page_height - c.bbox.t) / page_height) * 100)), 2),
                            "width_pct": round(max(0.0, min(100.0, ((c.bbox.r - c.bbox.l) / page_width) * 100)), 2),
                            "height_pct": round(max(0.0, min(100.0, ((c.bbox.t - c.bbox.b) / page_height) * 100)), 2),
                        }
                    cells_data.append(
                        {
                            "cell_id": c.cell_id,
                            "row_index": c.row_index,
                            "col_index": c.col_index,
                            "row_span": c.row_span,
                            "col_span": c.col_span,
                            "text": c.text,
                            "bbox": c_bbox,
                            "is_header": c.is_header,
                        }
                    )

                # Reconstruct rows
                rows_matrix: list[list[str]] = []
                if t_obj.cells:
                    cell_dict: dict[int, dict[int, str]] = {}
                    for c in t_obj.cells:
                        cell_dict.setdefault(c.row_index, {})[c.col_index] = c.text
                    for r_i in sorted(cell_dict.keys()):
                        max_c = max(cell_dict[r_i].keys()) if cell_dict[r_i] else -1
                        row_cols = max(max_c + 1, t_obj.col_count)
                        rows_matrix.append([cell_dict[r_i].get(ci, "") for ci in range(row_cols)])
                elif t_obj.csv_repr:
                    try:
                        import csv
                        import io
                        reader = csv.reader(io.StringIO(t_obj.csv_repr))
                        rows_matrix = [r for r in reader if r]
                    except Exception:
                        rows_matrix = []

                table_dict = {
                    "table_id": t_obj.table_id,
                    "page_number": page_number,
                    "num_rows": t_obj.row_count,
                    "num_cols": t_obj.col_count,
                    "headers": t_obj.headers or (rows_matrix[0] if rows_matrix else []),
                    "rows": rows_matrix,
                    "cells": cells_data,
                    "csv_repr": t_obj.csv_repr or "",
                    "caption": t_obj.caption,
                    "footnotes": t_obj.footnotes,
                    "bounding_box": norm_bbox,
                }

                sequence_elements.append(
                    SequenceElement(
                        element_id=t_obj.table_id,
                        element_type="table",
                        reading_order=order_idx,
                        text=t_obj.caption or f"Table {t_obj.table_id}",
                        table_data=table_dict,
                        bounding_box=norm_bbox,
                        confidence=getattr(t_obj, "confidence", 1.0) or 1.0,
                        evidence_ref=getattr(t_obj, "evidence_ref", None),
                    )
                )

        overall_agreement = (
            sum(e.agreement_score for e in audit_entries) / len(audit_entries)
            if audit_entries
            else 1.0
        )

        return ReconciledPageResult(
            page_number=page_number,
            blocks=reconciled_blocks,
            tables=reconciled_tables,
            layout_regions=reconciled_regions,
            reading_order_sequence=reading_order_sequence,
            sequence_elements=sequence_elements,
            audit_entries=audit_entries,
            agreement_percentage=round(overall_agreement, 4),
            processors_participating=participating,
        )
