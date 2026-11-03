"""Document Structure and Section Identification Engine for DocAgent (Phase 2C).

Identifies hierarchical document sections (H1, H2, H3), contractual clauses,
headings, paragraphs, lists, captions, and structural reading boundaries.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    ClauseElement,
    DocumentSection,
    DocumentStructure,
    HeadingElement,
)
from docagent.document_intelligence.extraction.models import BlockType, ExtractedPage

logger = logging.getLogger(__name__)

CLAUSE_PATTERN = re.compile(
    r"^(?:(?:Section|Article|Clause|Rule|Schedule|Annexure|Exhibit|Appendix)\s+([0-9A-Za-z\.\(\)\-]+)|([0-9]+\.[0-9]+(?:\.[0-9]+)?)\.?)\s*(.*?)$",
    re.IGNORECASE,
)
HEADING_NUMBER_PATTERN = re.compile(r"^(?:([0-9]+)|([IVXLCDMivxlcdm]+)|([A-Za-z]))\.\s+(.*)$")
MAJOR_SCHEDULE_PATTERN = re.compile(
    r"^(?:Schedule|Annexure|Exhibit|Appendix)\b",
    re.IGNORECASE,
)


class SectionIdentifier:
    """Extracts hierarchical sections and structural elements from extracted pages."""

    def __init__(self) -> None:
        pass

    def identify_structure(self, pages: Sequence[ExtractedPage]) -> DocumentStructure:
        """Parse pages into structured sections, headings, and clause elements."""
        if not pages:
            return DocumentStructure()

        sections_data: list[dict[str, Any]] = []
        headings: list[HeadingElement] = []
        clauses: list[ClauseElement] = []

        paragraphs_count = 0
        lists_count = 0
        captions_count = 0
        footnotes_count = 0

        current_h1_id: str | None = None
        active_sec: dict[str, Any] | None = None
        section_idx = 1
        clause_idx = 1
        heading_idx = 1

        for p in pages:
            for b in p.blocks:
                b_text = b.text.strip()
                if not b_text:
                    continue

                if b.block_type == BlockType.FOOTER:
                    footnotes_count += 1
                    continue
                if b.block_type == BlockType.CAPTION:
                    captions_count += 1
                    if active_sec is not None:
                        if b.block_id not in active_sec["block_ids"]:
                            active_sec["block_ids"].append(b.block_id)
                        active_sec["end_page"] = p.page_number
                    continue

                lines = [line.strip() for line in b_text.splitlines() if line.strip()]
                for line_idx, line in enumerate(lines):
                    clause_match = CLAUSE_PATTERN.match(line)
                    if (
                        clause_match
                        and clause_match.group(2)
                        and not (clause_match.group(3) or "").strip()
                    ):
                        clause_match = None  # Bare floating numbers are not section headings

                    num_match = HEADING_NUMBER_PATTERN.match(line)
                    if num_match and not (num_match.group(4) or "").strip():
                        num_match = None  # Bare numbering without title text

                    is_heading = (b.block_type == BlockType.HEADING and line_idx == 0) or bool(
                        (clause_match or num_match) and len(line) < 120
                    )

                    if is_heading:
                        heading_text = line
                        # Determine heading level from text length and numbering
                        level = 1

                        if clause_match:
                            # Contractual / regulatory clause or major schedule
                            num_str = clause_match.group(1) or clause_match.group(2)
                            title_str = clause_match.group(3) or heading_text
                            c_id = f"cls_{p.page_number}_{clause_idx}"
                            clauses.append(
                                ClauseElement(
                                    clause_id=c_id,
                                    page_number=p.page_number,
                                    clause_number=num_str,
                                    title=title_str if title_str != heading_text else None,
                                    text=heading_text,
                                    bbox=b.bbox,
                                    evidence_ref=b.evidence_ref,
                                )
                            )
                            clause_idx += 1
                            # Major legal schedules/annexures/exhibits form root Level 1 sections
                            level = 1 if MAJOR_SCHEDULE_PATTERN.match(heading_text) else 2
                        elif num_match:
                            num_part = (
                                num_match.group(1) or num_match.group(2) or num_match.group(3)
                            )
                            # Roman numerals (I, II, IV, etc.) or single/double digit numbers are L1
                            level = 1 if num_match.group(2) or len(num_part) <= 2 else 2

                        h_id = f"hdg_{p.page_number}_{heading_idx}"
                        headings.append(
                            HeadingElement(
                                heading_id=h_id,
                                page_number=p.page_number,
                                text=heading_text,
                                level=level,
                                bbox=b.bbox,
                                evidence_ref=b.evidence_ref,
                            )
                        )
                        heading_idx += 1

                        s_id = f"sec_{section_idx}"
                        section_idx += 1
                        parent_id = current_h1_id if level > 1 else None
                        if level == 1:
                            current_h1_id = s_id

                        new_sec_data = {
                            "section_id": s_id,
                            "title": heading_text,
                            "level": level,
                            "start_page": p.page_number,
                            "end_page": p.page_number,
                            "block_ids": [b.block_id],
                            "parent_section_id": parent_id,
                            "evidence_ref": b.evidence_ref,
                        }
                        sections_data.append(new_sec_data)
                        active_sec = new_sec_data
                    else:
                        if b.block_type == BlockType.LIST_ITEM:
                            lists_count += 1
                        else:
                            paragraphs_count += 1
                        if active_sec is not None:
                            if b.block_id not in active_sec["block_ids"]:
                                active_sec["block_ids"].append(b.block_id)
                            active_sec["end_page"] = p.page_number

        sections: list[DocumentSection] = [
            DocumentSection(
                section_id=s["section_id"],
                title=s["title"],
                level=s["level"],
                page_range=(s["start_page"], s["end_page"]),
                block_ids=s["block_ids"],
                parent_section_id=s["parent_section_id"],
                subsections=[],
                evidence_ref=s["evidence_ref"],
            )
            for s in sections_data
        ]

        # If no explicit headings, create fallback root section
        if not sections and pages:
            all_b_ids = [b.block_id for p in pages for b in p.blocks]
            sections.append(
                DocumentSection(
                    section_id="sec_root",
                    title="Document Content",
                    level=1,
                    page_range=(pages[0].page_number, pages[-1].page_number),
                    block_ids=all_b_ids,
                    parent_section_id=None,
                    subsections=[],
                    evidence_ref=f"page:{pages[0].page_number}#text",
                )
            )

        return DocumentStructure(
            sections=sections,
            headings=headings,
            clauses=clauses,
            paragraphs_count=paragraphs_count,
            lists_count=lists_count,
            captions_count=captions_count,
            footnotes_count=footnotes_count,
        )
