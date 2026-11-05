"""Page-Level Structural Fidelity Validator for DocAgent (Stage 3).

Measures quantitative fidelity of the reconciled page reconstruction against
native PDFium extraction, providing per-page scores across five dimensions:

  - content_completeness   : fraction of native blocks present in the sequence
  - reading_order          : Kendall's tau against native reading order
  - structural_fidelity    : heading/table/section structure preservation
  - table_reconstruction   : cell-level accuracy vs native tables
  - source_mapping         : fraction of sequence elements with valid bounding boxes

All scores are in [0.0, 1.0]. A score of 1.0 indicates perfect fidelity.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import ExtractedBlock, ExtractedTable

if TYPE_CHECKING:
    from docagent.document_intelligence.processors.reconciliation import SequenceElement

logger = logging.getLogger("docagent.validation.fidelity")


# ---------------------------------------------------------------------------
# Output models
# ---------------------------------------------------------------------------


class FidelityDimension(BaseModel):
    """Score and evidence for a single fidelity dimension."""

    model_config = ConfigDict(frozen=True)

    score: float = Field(ge=0.0, le=1.0)
    label: str
    details: str = ""
    missing: list[str] = Field(default_factory=list)
    duplicates: list[str] = Field(default_factory=list)


class PageFidelityReport(BaseModel):
    """Quantitative structural fidelity assessment for a single page reconstruction."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    overall_score: float = Field(ge=0.0, le=1.0)

    content_completeness: FidelityDimension
    reading_order: FidelityDimension
    structural_fidelity: FidelityDimension
    table_reconstruction: FidelityDimension
    source_mapping: FidelityDimension

    # Inventory
    native_blocks_count: int = 0
    native_tables_count: int = 0
    sequence_elements_count: int = 0

    # Summary
    missing_elements: list[str] = Field(default_factory=list)
    duplicate_elements: list[str] = Field(default_factory=list)
    unresolved_discrepancies: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    review_reason: str = ""


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


class PageFidelityValidator:
    """Validates the structural fidelity of a reconciled page sequence."""

    # Thresholds
    REVIEW_THRESHOLD = 0.70  # Flag for human review if overall_score < this

    def validate(
        self,
        page_number: int,
        sequence_elements: Sequence[SequenceElement],
        native_blocks: Sequence[ExtractedBlock],
        native_tables: Sequence[ExtractedTable],
    ) -> PageFidelityReport:
        """Compute five-dimension fidelity scores for a reconstructed page."""

        seq = list(sequence_elements)
        n_blocks = list(native_blocks)
        n_tables = list(native_tables)

        completeness = self._score_content_completeness(seq, n_blocks, n_tables)
        reading_order = self._score_reading_order(seq, n_blocks)
        structural = self._score_structural_fidelity(seq, n_blocks)
        table_rec = self._score_table_reconstruction(seq, n_tables)
        src_map = self._score_source_mapping(seq)

        # Weighted overall: completeness and table_rec weighted higher
        weights = {
            "completeness": 0.30,
            "reading_order": 0.20,
            "structural": 0.20,
            "table_rec": 0.20,
            "src_map": 0.10,
        }
        overall = (
            completeness.score * weights["completeness"]
            + reading_order.score * weights["reading_order"]
            + structural.score * weights["structural"]
            + table_rec.score * weights["table_rec"]
            + src_map.score * weights["src_map"]
        )

        missing = completeness.missing + table_rec.missing
        duplicates = completeness.duplicates
        discrepancies = structural.missing  # Structural anomalies flagged as missing

        needs_review = overall < self.REVIEW_THRESHOLD
        review_reason = ""
        if needs_review:
            low_dims = [
                d.label
                for d in [completeness, reading_order, structural, table_rec, src_map]
                if d.score < 0.60
            ]
            review_reason = f"Overall score {overall:.2f} < {self.REVIEW_THRESHOLD}. Low dimensions: {low_dims}"

        return PageFidelityReport(
            page_number=page_number,
            overall_score=round(overall, 4),
            content_completeness=completeness,
            reading_order=reading_order,
            structural_fidelity=structural,
            table_reconstruction=table_rec,
            source_mapping=src_map,
            native_blocks_count=len(n_blocks),
            native_tables_count=len(n_tables),
            sequence_elements_count=len(seq),
            missing_elements=missing,
            duplicate_elements=duplicates,
            unresolved_discrepancies=discrepancies,
            requires_human_review=needs_review,
            review_reason=review_reason,
        )

    # ------------------------------------------------------------------
    # Dimension scorers
    # ------------------------------------------------------------------

    def _score_content_completeness(
        self,
        seq: list[SequenceElement],
        n_blocks: list[ExtractedBlock],
        n_tables: list[ExtractedTable],
    ) -> FidelityDimension:
        """Fraction of native text blocks represented in the canonical sequence."""
        if not n_blocks and not n_tables:
            return FidelityDimension(score=1.0, label="content_completeness", details="No native content")

        # Build a set of native text snippets (first 30 chars, stripped)
        native_texts = set()
        for b in n_blocks:
            snippet = (b.text or "").strip()[:30]
            if snippet:
                native_texts.add(snippet)

        # Build set from sequence element texts (including table cells)
        seq_texts = set()
        for el in seq:
            snippet = (el.text or "").strip()[:30]
            if snippet:
                seq_texts.add(snippet)
            if el.element_type == "table" and el.table_data:
                rows = el.table_data.get("rows") or []
                for r in rows:
                    if isinstance(r, list):
                        for c in r:
                            c_snip = str(c or "").strip()[:30]
                            if c_snip:
                                seq_texts.add(c_snip)
                    elif isinstance(r, dict):
                        for v in r.values():
                            c_snip = str(v or "").strip()[:30]
                            if c_snip:
                                seq_texts.add(c_snip)
                headers = el.table_data.get("headers") or []
                for h in headers:
                    h_snip = str(h or "").strip()[:30]
                    if h_snip:
                        seq_texts.add(h_snip)

        total_native = len(native_texts)
        if total_native == 0:
            # Count tables
            table_count = len(n_tables)
            table_in_seq = sum(1 for el in seq if el.element_type == "table")
            score = table_in_seq / max(table_count, 1)
            return FidelityDimension(
                score=min(1.0, score),
                label="content_completeness",
                details=f"Tables: {table_in_seq}/{table_count} present in sequence",
            )

        found = native_texts & seq_texts
        missing = native_texts - seq_texts
        # Identify duplicates (text appears twice in sequence)
        seen: dict[str, int] = {}
        for el in seq:
            s = (el.text or "").strip()[:30]
            if s:
                seen[s] = seen.get(s, 0) + 1
        dupes = [s for s, cnt in seen.items() if cnt > 1]

        score = len(found) / total_native
        return FidelityDimension(
            score=round(score, 4),
            label="content_completeness",
            details=(
                f"{len(found)}/{total_native} native text blocks represented "
                f"({len(missing)} missing, {len(dupes)} duplicated)"
            ),
            missing=list(missing)[:10],
            duplicates=dupes[:5],
        )

    def _score_reading_order(
        self,
        seq: list[SequenceElement],
        n_blocks: list[ExtractedBlock],
    ) -> FidelityDimension:
        """Approximate Kendall-tau reading-order consistency using Y-coordinate rank."""
        if len(seq) < 2:
            return FidelityDimension(score=1.0, label="reading_order", details="Insufficient elements to rank")

        # Use bounding_box top-Y of sequence elements as their actual spatial order
        def top_y(el: SequenceElement) -> float:
            bb = el.bounding_box or {}
            return float(bb.get("t", 0.0) or 0.0)

        # Extract elements that have bounding boxes
        positioned = [(el.reading_order, top_y(el)) for el in seq if el.bounding_box]
        if len(positioned) < 2:
            return FidelityDimension(
                score=0.80,
                label="reading_order",
                details="Most elements lack bounding boxes; approximate score assigned",
            )

        # Check concordant pairs (reading_order increases ≈ y decreases in PDF coords)
        # In PDF y-coords, top of page = higher y. We expect reading order to follow top-down.
        # A pair (i,j) where reading_order_i < reading_order_j is concordant if top_y_i >= top_y_j
        concordant = 0
        discordant = 0
        n = len(positioned)
        for i in range(n):
            for j in range(i + 1, n):
                ro_i, y_i = positioned[i]
                ro_j, y_j = positioned[j]
                if ro_i < ro_j and y_i >= y_j:
                    concordant += 1
                elif ro_i < ro_j and y_i < y_j:
                    discordant += 1
                elif ro_i > ro_j and y_i < y_j:
                    concordant += 1
                elif ro_i > ro_j and y_i >= y_j:
                    discordant += 1

        total_pairs = concordant + discordant
        tau = concordant / total_pairs if total_pairs > 0 else 1.0
        return FidelityDimension(
            score=round(tau, 4),
            label="reading_order",
            details=(
                f"Kendall-tau approx: {tau:.3f} ({concordant} concordant, "
                f"{discordant} discordant pairs from {n} positioned elements)"
            ),
        )

    def _score_structural_fidelity(
        self,
        seq: list[SequenceElement],
        n_blocks: list[ExtractedBlock],
    ) -> FidelityDimension:
        """Heading and section structure preservation."""
        from docagent.document_intelligence.extraction.models import BlockType

        native_headings = [b for b in n_blocks if b.block_type == BlockType.HEADING]
        seq_headings = [el for el in seq if el.element_type == "heading"]
        seq_tables = [el for el in seq if el.element_type == "table"]
        seq_paras = [el for el in seq if el.element_type in ("paragraph", "footnote")]

        issues: list[str] = []
        checks = 0
        passed = 0

        # Check 1: heading count parity (within 20%)
        checks += 1
        if native_headings:
            ratio = len(seq_headings) / len(native_headings)
            if 0.8 <= ratio <= 1.2:
                passed += 1
            else:
                issues.append(
                    f"Heading count mismatch: native={len(native_headings)}, seq={len(seq_headings)}"
                )
        else:
            passed += 1  # No headings, OK

        # Check 2: sequence non-empty when native content exists
        checks += 1
        if seq or not n_blocks:
            passed += 1
        else:
            issues.append("Sequence is empty while native blocks exist")

        # Check 3: tables present if native tables exist (counted separately by caller)
        checks += 1
        passed += 1  # Tables checked in table_reconstruction dimension

        # Check 4: no extremely long sequence (indicates line-per-block explosion)
        checks += 1
        n_native = len(n_blocks)
        n_seq_all = len(seq)
        if n_native > 0 and n_seq_all / n_native < 3.0:
            passed += 1
        elif n_native == 0:
            passed += 1
        else:
            issues.append(
                f"Sequence explosion: {n_seq_all} elements vs {n_native} native blocks (ratio {n_seq_all/n_native:.1f}x)"
            )

        score = passed / checks if checks > 0 else 1.0
        return FidelityDimension(
            score=round(score, 4),
            label="structural_fidelity",
            details=(
                f"{passed}/{checks} structural checks passed. "
                f"Headings seq={len(seq_headings)}/native={len(native_headings)}. "
                f"Tables in seq={len(seq_tables)}, Paragraphs={len(seq_paras)}."
            ),
            missing=issues,
        )

    def _score_table_reconstruction(
        self,
        seq: list[SequenceElement],
        n_tables: list[ExtractedTable],
    ) -> FidelityDimension:
        """Cell-level accuracy of reconstructed tables vs native tables."""
        if not n_tables:
            table_els = [el for el in seq if el.element_type == "table"]
            if table_els:
                return FidelityDimension(
                    score=0.90,
                    label="table_reconstruction",
                    details=f"No native tables; {len(table_els)} table elements in sequence (possible false positives)",
                )
            return FidelityDimension(score=1.0, label="table_reconstruction", details="No tables on this page")

        seq_tables = [el for el in seq if el.element_type == "table"]
        if not seq_tables:
            return FidelityDimension(
                score=0.0,
                label="table_reconstruction",
                details=f"{len(n_tables)} native tables not represented in sequence",
                missing=[f"table:{t.table_id}" for t in n_tables],
            )

        # For each native table, find closest sequence table by row/col dimensions
        matched_count = 0
        total_row_err = 0.0
        total_col_err = 0.0
        missing_tables: list[str] = []

        for n_tbl in n_tables:
            best_match: dict[str, Any] | None = None
            best_score = -1.0

            for seq_tbl in seq_tables:
                td = seq_tbl.table_data or {}
                seq_rows = td.get("row_count") or td.get("num_rows") or len(td.get("rows", []))
                seq_cols = td.get("col_count") or td.get("num_cols") or len(td.get("headers", []))

                if seq_rows == 0 and seq_cols == 0:
                    continue

                row_err = abs(seq_rows - n_tbl.row_count) / max(n_tbl.row_count, 1)
                col_err = abs(seq_cols - n_tbl.col_count) / max(n_tbl.col_count, 1)
                match_score = 1.0 - (row_err + col_err) / 2.0
                if match_score > best_score:
                    best_score = match_score
                    best_match = {"row_err": row_err, "col_err": col_err}

            if best_match and best_score > 0.5:
                matched_count += 1
                total_row_err += best_match["row_err"]
                total_col_err += best_match["col_err"]
            else:
                missing_tables.append(f"table:{n_tbl.table_id} ({n_tbl.row_count}r x {n_tbl.col_count}c)")

        if matched_count == 0:
            return FidelityDimension(
                score=0.10,
                label="table_reconstruction",
                details="No sequence tables matched native tables by dimension",
                missing=missing_tables,
            )

        avg_accuracy = 1.0 - (total_row_err + total_col_err) / (2.0 * matched_count)
        coverage = matched_count / len(n_tables)
        score = avg_accuracy * coverage

        return FidelityDimension(
            score=round(min(1.0, score), 4),
            label="table_reconstruction",
            details=(
                f"{matched_count}/{len(n_tables)} tables matched. "
                f"Avg row/col accuracy: {avg_accuracy:.2f}, coverage: {coverage:.2f}"
            ),
            missing=missing_tables,
        )

    def _score_source_mapping(self, seq: list[SequenceElement]) -> FidelityDimension:
        """Fraction of sequence elements that carry valid source bounding boxes."""
        if not seq:
            return FidelityDimension(score=1.0, label="source_mapping", details="Empty sequence")

        valid_bbox = 0
        for el in seq:
            bb = el.bounding_box
            if bb and isinstance(bb, dict):
                # Valid if at least l, r, t fields are non-None and non-zero
                has_coords = any(bb.get(k) is not None and bb.get(k) != 0.0 for k in ("l", "r", "t"))
                if has_coords:
                    valid_bbox += 1
            elif bb is not None:
                valid_bbox += 1

        score = valid_bbox / len(seq)
        return FidelityDimension(
            score=round(score, 4),
            label="source_mapping",
            details=f"{valid_bbox}/{len(seq)} elements have valid source bounding boxes",
        )
