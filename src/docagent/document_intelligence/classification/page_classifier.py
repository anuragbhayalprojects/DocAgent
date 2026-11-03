"""Page Understanding and Multi-Label Classification Engine for DocAgent (Stage 2).

Provides deterministic, evidence-grounded multi-label classification for document pages,
identifying financial statements, legal clauses, auditor reports, notes, signatures,
and cross-page structural relationships.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import ExtractedBlock, ExtractedPage
from docagent.document_intelligence.layout.models import LayoutRegion, LayoutRegionType

logger = logging.getLogger(__name__)


class PageContentLabel(BaseModel):
    """Specific evidence-backed taxonomic label assigned to a page."""

    model_config = ConfigDict(frozen=True)

    label: str = Field(description="e.g. 'balance_sheet', 'signature_page'")
    category: str = Field(description="'financial', 'legal', 'navigational', 'structural'")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence: str = Field(description="Exact snippet or structural pattern supporting the label")
    supporting_elements: list[str] = Field(
        default_factory=list, description="IDs of blocks or regions providing evidence"
    )


class PageUnderstandingResult(BaseModel):
    """Complete multi-label understanding and context profile for a single page."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    primary_type: str = Field(description="Primary descriptive page type")
    content_labels: list[PageContentLabel] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    section_context: str | None = None
    is_mixed_content: bool = False
    relationships: dict[str, Any] = Field(
        default_factory=lambda: {
            "preceding_page_type": None,
            "succeeding_page_type": None,
            "is_continuation": False,
        }
    )


# Pattern dictionaries
_CLASSIFICATION_PATTERNS: dict[str, tuple[str, re.Pattern[str], float]] = {
    "balance_sheet": (
        "financial",
        re.compile(r"\b(?:Balance\s+Sheet|Statement\s+of\s+Financial\s+Position)\b", re.IGNORECASE),
        0.98,
    ),
    "profit_and_loss": (
        "financial",
        re.compile(r"\b(?:Statement\s+of\s+Profit\s+and\s+Loss|Income\s+Statement|Statement\s+of\s+Operations)\b", re.IGNORECASE),
        0.98,
    ),
    "cash_flow_statement": (
        "financial",
        re.compile(r"\b(?:Statement\s+of\s+Cash\s+Flows?|Cash\s+Flow\s+Statement)\b", re.IGNORECASE),
        0.98,
    ),
    "changes_in_equity": (
        "financial",
        re.compile(r"\b(?:Statement\s+of\s+Changes\s+in\s+Equity)\b", re.IGNORECASE),
        0.95,
    ),
    "notes_to_accounts": (
        "financial",
        re.compile(r"\b(?:Notes\s+to\s+(?:the\s+)?(?:Standalone\s+|Consolidated\s+)?Financial\s+Statements|Significant\s+Accounting\s+Policies)\b", re.IGNORECASE),
        0.95,
    ),
    "auditor_report": (
        "financial",
        re.compile(r"\b(?:Independent\s+Auditor(?:'s)?\s+Report|Report\s+on\s+the\s+Audit|Basis\s+for\s+Opinion|Key\s+Audit\s+Matters)\b", re.IGNORECASE),
        0.96,
    ),
    "management_discussion": (
        "financial",
        re.compile(r"\b(?:Management\s+Discussion\s+and\s+Analysis|MD&A|Operating\s+and\s+Financial\s+Review)\b", re.IGNORECASE),
        0.92,
    ),
    "shareholding_information": (
        "financial",
        re.compile(r"\b(?:Shareholding\s+Pattern|Statement\s+of\s+Shareholding|Distribution\s+of\s+Shareholding)\b", re.IGNORECASE),
        0.90,
    ),
    "legal_agreement": (
        "legal",
        re.compile(r"\b(?:Shareholders(?:’|')?\s+Agreement|This\s+Agreement\s+is\s+entered\s+into|NOW,\s+THEREFORE,\s+in\s+consideration|Parties\s+hereto)\b", re.IGNORECASE),
        0.95,
    ),
    "definitions": (
        "legal",
        re.compile(r"\b(?:1\.\s+Definitions|In\s+this\s+Agreement,\s+unless\s+the\s+context|shall\s+have\s+the\s+following\s+meanings)\b", re.IGNORECASE),
        0.94,
    ),
    "rights_and_obligations": (
        "legal",
        re.compile(r"\b(?:Voting\s+Rights|Transfer\s+of\s+Shares|Pre-emptive\s+Rights|Right\s+of\s+First\s+Refusal|Tag-Along|Drag-Along|Non-compete|Confidentiality)\b", re.IGNORECASE),
        0.90,
    ),
    "signature_page": (
        "legal",
        re.compile(r"(?:_{3,}|IN\s+WITNESS\s+WHEREOF|For\s+and\s+on\s+behalf\s+of|bearing\s+the\s+following\s+legally\s+binding\s+signatures|\[Partner\s+&\s+title/role\]|DIN:\s*\d+)", re.IGNORECASE),
        0.95,
    ),
    "annexure_schedule": (
        "structural",
        re.compile(r"\b(?:Exhibit\s+[A-Za-z0-9]|Schedule\s+[A-Za-z0-9]|Annexure\s+[A-Za-z0-9]|Appendix\s+[A-Za-z0-9])\b", re.IGNORECASE),
        0.95,
    ),
    "table_of_contents": (
        "navigational",
        re.compile(r"\b(?:Table\s+of\s+Contents|Contents\b|INDEX\b)\b", re.IGNORECASE),
        0.92,
    ),
}


class PageClassifier:
    """Classifies document pages into evidence-backed multi-label profiles."""

    def classify_page(
        self,
        page: ExtractedPage,
        regions: Sequence[LayoutRegion] | None = None,
        total_pages: int = 1,
    ) -> PageUnderstandingResult:
        """Classify a single page using text keywords, layout structure, and geometric signals."""
        page_num = page.page_number
        full_text = " ".join(b.text for b in page.blocks)
        matched_labels: list[PageContentLabel] = []

        # 1. Keyword and Pattern Matching
        for label_name, (category, pattern, base_conf) in _CLASSIFICATION_PATTERNS.items():
            if label_name == "annexure_schedule":
                # Only match if Exhibit/Schedule appears in the top blocks or as a standalone title
                is_exhibit_title = any(
                    re.match(r"^(?:Exhibit|Schedule|Annexure|Appendix)\s+[A-Za-z0-9]", b.text.strip(), re.IGNORECASE)
                    for b in page.blocks[:6]
                )
                if is_exhibit_title:
                    matched_labels.append(
                        PageContentLabel(
                            label=label_name,
                            category=category,
                            confidence=base_conf,
                            evidence="Exhibit/Schedule heading at top of page",
                            supporting_elements=[b.block_id for b in page.blocks[:3]],
                        )
                    )
                continue

            match = pattern.search(full_text)
            if match:
                evidence_snippet = match.group(0)
                # Find matching block IDs
                supporting_ids = [
                    b.block_id for b in page.blocks if pattern.search(b.text)
                ][:5]
                matched_labels.append(
                    PageContentLabel(
                        label=label_name,
                        category=category,
                        confidence=base_conf,
                        evidence=evidence_snippet,
                        supporting_elements=supporting_ids,
                    )
                )

        # 2. Structural & Layout Signals
        # Check if table-heavy
        table_count = len(page.tables)
        if regions:
            table_regions = [r for r in regions if r.region_type == LayoutRegionType.TABLE]
            table_count = max(table_count, len(table_regions))

        if table_count >= 1:
            matched_labels.append(
                PageContentLabel(
                    label="table_heavy",
                    category="structural",
                    confidence=0.90 if table_count == 1 else 0.98,
                    evidence=f"{table_count} structured tables detected",
                    supporting_elements=[t.table_id for t in page.tables],
                )
            )

        # Check if Cover Page
        if page_num == 1:
            has_title = any(
                re.search(r"(?:Report|Agreement|Statements|Financial|Annual)", b.text, re.IGNORECASE)
                for b in page.blocks[:10]
            )
            if has_title and len(page.blocks) <= 30:
                matched_labels.append(
                    PageContentLabel(
                        label="cover_page",
                        category="navigational",
                        confidence=0.92,
                        evidence="Page 1 title blocks with sparse layout",
                        supporting_elements=[b.block_id for b in page.blocks[:3]],
                    )
                )

        # Check if Signature Page from layout regions
        if regions:
            sig_regions = [r for r in regions if r.region_type == LayoutRegionType.SIGNATURE]
            if sig_regions and not any(l.label == "signature_page" for l in matched_labels):
                matched_labels.append(
                    PageContentLabel(
                        label="signature_page",
                        category="legal",
                        confidence=0.95,
                        evidence=f"{len(sig_regions)} signature blocks detected",
                        supporting_elements=[r.region_id for r in sig_regions],
                    )
                )

        # Determine Primary Type
        # Priority order tailored for evidence strength
        assigned_labels_set = {l.label for l in matched_labels}

        if "cover_page" in assigned_labels_set:
            primary_type = "cover_page"
        elif "table_of_contents" in assigned_labels_set:
            primary_type = "table_of_contents"
        elif "auditor_report" in assigned_labels_set and any("auditor" in b.text.lower() for b in page.blocks[:6]):
            primary_type = "auditor_report"
        elif any("notes to" in b.text.lower() for b in page.blocks[:8]) and "notes_to_accounts" in assigned_labels_set:
            primary_type = "notes_to_accounts"
        elif "balance_sheet" in assigned_labels_set and any("balance sheet" in b.text.lower() for b in page.blocks[:6]):
            primary_type = "balance_sheet"
        elif "profit_and_loss" in assigned_labels_set and any(
            "profit and loss" in b.text.lower() or "income" in b.text.lower() for b in page.blocks[:6]
        ):
            primary_type = "profit_and_loss"
        elif "cash_flow_statement" in assigned_labels_set and any("cash flow" in b.text.lower() for b in page.blocks[:6]):
            primary_type = "cash_flow_statement"
        elif "changes_in_equity" in assigned_labels_set and any("changes in equity" in b.text.lower() for b in page.blocks[:6]):
            primary_type = "changes_in_equity"
        elif "notes_to_accounts" in assigned_labels_set:
            primary_type = "notes_to_accounts"
        elif page_num <= 2 and "legal_agreement" in assigned_labels_set:
            primary_type = "legal_agreement"
        elif "signature_page" in assigned_labels_set:
            primary_type = "signature_page"
        elif "annexure_schedule" in assigned_labels_set:
            primary_type = "annexure_schedule"
        elif "definitions" in assigned_labels_set:
            primary_type = "definitions"
        elif "rights_and_obligations" in assigned_labels_set:
            primary_type = "rights_and_obligations"
        elif "legal_agreement" in assigned_labels_set:
            primary_type = "legal_agreement"
        elif "table_heavy" in assigned_labels_set:
            primary_type = "table_heavy"
        else:
            primary_type = "general_body"

        # Section Context
        section_context = None
        if primary_type in ("balance_sheet", "profit_and_loss", "cash_flow_statement", "changes_in_equity", "notes_to_accounts"):
            section_context = "Financial Statements"
        elif primary_type == "auditor_report":
            section_context = "Auditor's Report"
        elif primary_type in ("legal_agreement", "definitions", "rights_and_obligations", "signature_page"):
            section_context = "Agreement Body"
        elif primary_type == "annexure_schedule":
            section_context = "Schedules & Exhibits"

        is_mixed = len(matched_labels) >= 2

        confidence_val = (
            max((l.confidence for l in matched_labels), default=0.75)
            if matched_labels
            else 0.70
        )

        return PageUnderstandingResult(
            page_number=page_num,
            primary_type=primary_type,
            content_labels=matched_labels,
            confidence=confidence_val,
            section_context=section_context,
            is_mixed_content=is_mixed,
            relationships={
                "preceding_page_type": None,
                "succeeding_page_type": None,
                "is_continuation": False,
            },
        )

    def classify_document_pages(
        self,
        pages: Sequence[ExtractedPage],
        regions_by_page: dict[int, list[LayoutRegion]] | None = None,
    ) -> list[PageUnderstandingResult]:
        """Classify all pages in a document and link cross-page contextual relationships."""
        results: list[PageUnderstandingResult] = []
        total_p = len(pages)
        regions_map = regions_by_page or {}

        for p in pages:
            regs = regions_map.get(p.page_number)
            res = self.classify_page(p, regions=regs, total_pages=total_p)
            results.append(res)

        # Second pass: link sequential relationships
        linked: list[PageUnderstandingResult] = []
        for idx, res in enumerate(results):
            prev_type = results[idx - 1].primary_type if idx > 0 else None
            next_type = results[idx + 1].primary_type if idx + 1 < len(results) else None
            is_cont = (prev_type == res.primary_type) and res.primary_type in (
                "auditor_report",
                "notes_to_accounts",
                "annexure_schedule",
                "rights_and_obligations",
            )

            linked.append(
                PageUnderstandingResult(
                    page_number=res.page_number,
                    primary_type=res.primary_type,
                    content_labels=res.content_labels,
                    confidence=res.confidence,
                    section_context=res.section_context,
                    is_mixed_content=res.is_mixed_content,
                    relationships={
                        "preceding_page_type": prev_type,
                        "succeeding_page_type": next_type,
                        "is_continuation": is_cont,
                    },
                )
            )

        return linked
