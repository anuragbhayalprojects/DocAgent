"""Document Classification Engine for DocAgent (Phase 2C).

Performs deterministic, evidence-grounded multi-label, page-level, and segment-level
document classification using external taxonomy, with optional Model Gateway resolution.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    ClassificationLabel,
    DocumentClassification,
    SegmentClassification,
)
from docagent.document_intelligence.classification.taxonomy import (
    TaxonomyManager,
    TaxonomyNode,
)
from docagent.document_intelligence.extraction.models import ExtractedPage

logger = logging.getLogger(__name__)

DEFAULT_UNKNOWN_LABEL = ClassificationLabel(
    taxonomy_id="general.other_unknown",
    domain="general",
    document_type="other_unknown",
    subtype="unclassified_document",
    confidence=0.0,
    evidence_ref=None,
    method="fallback_unknown",
)


class DocumentClassifier:
    """Classifies documents into hierarchical domains, types, and segments."""

    def __init__(
        self,
        taxonomy_manager: TaxonomyManager | None = None,
        model_gateway: Any | None = None,
    ) -> None:
        self.taxonomy = taxonomy_manager or TaxonomyManager()
        self.model_gateway = model_gateway

    def classify_document(
        self,
        pages: Sequence[ExtractedPage],
        document_title: str | None = None,
    ) -> DocumentClassification:
        """Execute full multi-level document classification.

        Args:
            pages: List of extracted document pages with text blocks.
            document_title: Optional document title or original filename.

        Returns:
            DocumentClassification with primary label, secondary labels, and segment mappings.
        """
        if not pages:
            return DocumentClassification(
                primary_label=DEFAULT_UNKNOWN_LABEL,
                secondary_labels=[],
                page_classifications={},
                segment_classifications=[],
                is_mixed_document=False,
                classification_method="empty_input",
                taxonomy_version=self.taxonomy.version,
            )

        page_classifications: dict[int, list[ClassificationLabel]] = {}
        type_cumulative_scores: dict[str, float] = {}
        type_nodes: dict[str, TaxonomyNode] = {}
        type_evidence: dict[str, str] = {}

        # 1. Page-level classification
        for p in pages:
            page_text_parts: list[str] = []
            if p.header_candidates:
                page_text_parts.extend(p.header_candidates)
            for b in p.blocks:
                page_text_parts.append(b.text)
            if p.footer_candidates:
                page_text_parts.extend(p.footer_candidates)

            combined_page_text = " ".join(page_text_parts)
            matched = self.taxonomy.match_text_aliases(combined_page_text)

            page_labels: list[ClassificationLabel] = []
            weight = 2.0 if p.page_number == 1 else 1.0  # Cover / title page weighting

            for node, score in matched:
                if score >= 0.40:  # Page-level candidate threshold
                    evidence_ref = f"page:{p.page_number}#text"
                    label = ClassificationLabel(
                        taxonomy_id=node.composite_id,
                        domain=node.domain,
                        document_type=node.id,
                        subtype=node.subtypes[0] if node.subtypes else None,
                        confidence=round(score, 3),
                        evidence_ref=evidence_ref,
                        method="deterministic_alias_match",
                    )
                    page_labels.append(label)

                    # Accumulate document-wide score
                    comp_id = node.composite_id
                    type_cumulative_scores[comp_id] = type_cumulative_scores.get(comp_id, 0.0) + (
                        score * weight
                    )
                    type_nodes[comp_id] = node
                    if comp_id not in type_evidence:
                        type_evidence[comp_id] = evidence_ref

            if not page_labels:
                page_labels.append(
                    ClassificationLabel(
                        taxonomy_id="general.other_unknown",
                        domain="general",
                        document_type="other_unknown",
                        subtype="unclassified_page",
                        confidence=0.0,
                        evidence_ref=f"page:{p.page_number}",
                        method="no_alias_match",
                    )
                )

            page_classifications[p.page_number] = page_labels

        # Factor in document title if provided
        if document_title:
            title_matches = self.taxonomy.match_text_aliases(document_title)
            for node, score in title_matches:
                comp_id = node.composite_id
                type_cumulative_scores[comp_id] = type_cumulative_scores.get(comp_id, 0.0) + (
                    score * 3.0
                )
                type_nodes[comp_id] = node
                if comp_id not in type_evidence:
                    type_evidence[comp_id] = "title"

        # 2. Determine document-level primary and secondary labels
        ranked_types = sorted(
            type_cumulative_scores.items(), key=lambda item: item[1], reverse=True
        )

        primary_label = DEFAULT_UNKNOWN_LABEL
        secondary_labels: list[ClassificationLabel] = []

        if ranked_types:
            top_id, top_raw_score = ranked_types[0]
            top_node = type_nodes[top_id]
            norm_confidence = min(0.99, top_raw_score / (2.0 + len(pages) * 0.5))

            if norm_confidence >= top_node.confidence_threshold:
                primary_label = ClassificationLabel(
                    taxonomy_id=top_node.composite_id,
                    domain=top_node.domain,
                    document_type=top_node.id,
                    subtype=top_node.subtypes[0] if top_node.subtypes else None,
                    confidence=round(norm_confidence, 3),
                    evidence_ref=type_evidence.get(top_id, f"page:{pages[0].page_number}"),
                    method="deterministic_rule",
                )

                # Secondary labels for multi-label classification
                for sec_id, sec_score in ranked_types[1:]:
                    sec_node = type_nodes[sec_id]
                    sec_conf = min(0.95, sec_score / (2.0 + len(pages) * 0.5))
                    if (
                        sec_conf >= sec_node.confidence_threshold
                        and sec_node.composite_id != primary_label.taxonomy_id
                    ):
                        secondary_labels.append(
                            ClassificationLabel(
                                taxonomy_id=sec_node.composite_id,
                                domain=sec_node.domain,
                                document_type=sec_node.id,
                                subtype=sec_node.subtypes[0] if sec_node.subtypes else None,
                                confidence=round(sec_conf, 3),
                                evidence_ref=type_evidence.get(
                                    sec_id, f"page:{pages[0].page_number}"
                                ),
                                method="multi_label_match",
                            )
                        )

        # 3. Detect multi-document segments and mixed document boundaries
        segment_classifications, is_mixed = self._detect_segments(
            pages, page_classifications, primary_label
        )

        return DocumentClassification(
            primary_label=primary_label,
            secondary_labels=secondary_labels,
            page_classifications=page_classifications,
            segment_classifications=segment_classifications,
            is_mixed_document=is_mixed,
            classification_method="deterministic_taxonomy",
            taxonomy_version=self.taxonomy.version,
        )

    def _detect_segments(
        self,
        pages: Sequence[ExtractedPage],
        page_classifications: dict[int, list[ClassificationLabel]],
        primary_label: ClassificationLabel | None = None,
    ) -> tuple[list[SegmentClassification], bool]:
        """Group contiguous pages into distinct document segments."""
        if not pages:
            return [], False

        segments: list[SegmentClassification] = []
        current_label: ClassificationLabel | None = None
        seg_start = 1
        seg_idx = 1

        for p in pages:
            p_num = p.page_number
            p_labels = page_classifications.get(p_num, [])
            dominant_label = p_labels[0] if p_labels else DEFAULT_UNKNOWN_LABEL

            if current_label is None:
                current_label = dominant_label
                seg_start = p_num
            elif dominant_label.taxonomy_id != current_label.taxonomy_id:
                # Segment boundary detected
                segments.append(
                    SegmentClassification(
                        segment_id=f"seg_{seg_idx}",
                        start_page=seg_start,
                        end_page=p_num - 1,
                        label=current_label,
                        title=f"{current_label.document_type.replace('_', ' ').title()} Section",
                    )
                )
                seg_idx += 1
                current_label = dominant_label
                seg_start = p_num

        # Append final trailing segment
        if current_label is not None:
            segments.append(
                SegmentClassification(
                    segment_id=f"seg_{seg_idx}",
                    start_page=seg_start,
                    end_page=pages[-1].page_number,
                    label=current_label,
                    title=f"{current_label.document_type.replace('_', ' ').title()} Section",
                )
            )

        # A document is mixed if segments belong to different domains or distinct from primary
        primary_node = self.taxonomy.get_type(primary_label.taxonomy_id) if primary_label else None
        expected_segments = set(primary_node.typical_segments) if primary_node else set()

        distinct_external_types: set[str] = set()
        for s in segments:
            t_id = s.label.taxonomy_id
            if t_id == "general.other_unknown":
                continue
            if primary_label and t_id == primary_label.taxonomy_id:
                continue
            # If segment type is an expected typical segment of primary, it is part of primary doc
            if s.label.document_type in expected_segments:
                continue
            distinct_external_types.add(t_id)

        is_mixed = len(distinct_external_types) >= 1 and len(segments) > 1

        return segments, is_mixed
