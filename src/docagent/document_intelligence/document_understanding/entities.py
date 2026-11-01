"""Entity and Relationship Extraction Engine for DocAgent (Phase 2C).

Extracts grounded named entities (companies, regulators, persons, financial instruments)
and explicitly asserted syntactic relationships with evidence grounding.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    CDOEntity,
    CDORelationship,
    EntityMention,
    EntityType,
    RelationType,
)
from docagent.document_intelligence.extraction.models import ExtractedPage
from docagent.document_intelligence.validation.models import ResultClassification

logger = logging.getLogger(__name__)

# Entity recognition patterns
COMPANY_SUFFIX_PATTERN = re.compile(
    r"\b([A-Z][A-Za-z0-9&]*(?:\s+[A-Z0-9][A-Za-z0-9&,\.\-]*){0,5}\s+"
    r"(?:Limited|Ltd|Corporation|Corp|Inc|Incorporated|LLC|LLP|Pvt\.?\s*Ltd\.?|GmbH|PLC|S\.A\.))\b"
)
REGULATOR_PATTERN = re.compile(
    r"\b(Securities and Exchange Board of India|SEBI|Reserve Bank of India|RBI|"
    r"Ministry of Corporate Affairs|MCA|Securities and Exchange Commission|SEC|"
    r"Internal Revenue Service|IRS|National Company Law Tribunal|NCLT|"
    r"Competition Commission of India|CCI|Federal Reserve|Financial Conduct Authority|FCA)\b",
    re.IGNORECASE,
)
GOV_PATTERN = re.compile(
    r"\b(Government of India|Government of the United States|Department of Justice|DoJ|"
    r"Ministry of Finance|Central Board of Direct Taxes|CBDT)\b",
    re.IGNORECASE,
)
INSTRUMENT_PATTERN = re.compile(
    r"\b(Equity Shares?|Compulsorily Convertible Preference Shares?|CCPS|"
    r"Optionally Convertible Debentures?|OCD|Non-Convertible Debentures?|NCD|"
    r"Common Stock|Preferred Stock|Treasury Bills?|Commercial Paper)\b",
    re.IGNORECASE,
)
PERSON_TITLE_PATTERN = re.compile(
    r"\b(?:Mr\.|Ms\.|Mrs\.|Dr\.|Shri|Smt\.)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b"
)

# Explicit relationship patterns (connecting Entity A to Entity B)
REL_SUBSIDIARY_PATTERN = re.compile(
    r"([A-Za-z0-9\s&,\.\-]+?)\s+(?:is a|acts as a|wholly owned)\s+subsidiary of\s+"
    r"([A-Za-z0-9\s&,\.\-]+)",
    re.IGNORECASE,
)
REL_DIRECTOR_PATTERN = re.compile(
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+),?\s+(?:Managing\s+)?Director of\s+([A-Za-z0-9\s&,\.\-]+)",
    re.IGNORECASE,
)
REL_OWNS_PATTERN = re.compile(
    r"([A-Za-z0-9\s&,\.\-]+?)\s+(?:holds|owns|controls)\s+"
    r"(?:\d+(?:\.\d+)?%\s+(?:of|shares in)\s+)?([A-Za-z0-9\s&,\.\-]+)",
    re.IGNORECASE,
)


class EntityExtractor:
    """Extracts named entities and evidence-backed relationships from document text."""

    def __init__(self) -> None:
        pass

    def extract_entities_and_relationships(
        self, pages: Sequence[ExtractedPage]
    ) -> tuple[list[CDOEntity], list[CDORelationship]]:
        """Extract all grounded entities and syntactically grounded relationships from pages."""
        if not pages:
            return [], []

        entities_by_name: dict[str, CDOEntity] = {}
        relationships: list[CDORelationship] = []
        rel_idx = 1

        for p in pages:
            for b in p.blocks:
                text = b.text
                if not text:
                    continue

                # 1. Regulators
                for m in REGULATOR_PATTERN.finditer(text):
                    r_name = m.group(1).strip()
                    self._add_mention(
                        entities_by_name=entities_by_name,
                        name=r_name,
                        entity_type=EntityType.REGULATOR,
                        page_number=p.page_number,
                        bbox=b.bbox,
                        evidence_ref=b.evidence_ref,
                        matched_text=r_name,
                    )

                # 2. Government Bodies
                for m in GOV_PATTERN.finditer(text):
                    g_name = m.group(1).strip()
                    self._add_mention(
                        entities_by_name=entities_by_name,
                        name=g_name,
                        entity_type=EntityType.GOVERNMENT_BODY,
                        page_number=p.page_number,
                        bbox=b.bbox,
                        evidence_ref=b.evidence_ref,
                        matched_text=g_name,
                    )

                # 3. Companies / Corporate Entities
                for m in COMPANY_SUFFIX_PATTERN.finditer(text):
                    c_name = m.group(1).strip()
                    # Clean trailing punctuation
                    c_name = re.sub(r"[\,\.\s]+$", "", c_name)
                    if len(c_name) > 3:
                        self._add_mention(
                            entities_by_name=entities_by_name,
                            name=c_name,
                            entity_type=EntityType.COMPANY,
                            page_number=p.page_number,
                            bbox=b.bbox,
                            evidence_ref=b.evidence_ref,
                            matched_text=c_name,
                        )

                # 4. Financial Instruments
                for m in INSTRUMENT_PATTERN.finditer(text):
                    i_name = m.group(1).strip()
                    self._add_mention(
                        entities_by_name=entities_by_name,
                        name=i_name,
                        entity_type=EntityType.FINANCIAL_INSTRUMENT,
                        page_number=p.page_number,
                        bbox=b.bbox,
                        evidence_ref=b.evidence_ref,
                        matched_text=i_name,
                    )

                # 5. Persons with Titles
                for m in PERSON_TITLE_PATTERN.finditer(text):
                    p_name = m.group(1).strip()
                    self._add_mention(
                        entities_by_name=entities_by_name,
                        name=p_name,
                        entity_type=EntityType.PERSON,
                        page_number=p.page_number,
                        bbox=b.bbox,
                        evidence_ref=b.evidence_ref,
                        matched_text=m.group(0).strip(),
                    )

                # 6. Explicit Grounded Relationships (Syntactic only)
                for sm in REL_SUBSIDIARY_PATTERN.finditer(text):
                    sub_cand = sm.group(1).strip()
                    parent_cand = sm.group(2).strip()
                    rel = self._create_relationship_if_entities_exist(
                        entities_by_name=entities_by_name,
                        source_cand=sub_cand,
                        target_cand=parent_cand,
                        relation_type=RelationType.SUBSIDIARY_OF,
                        evidence_ref=b.evidence_ref,
                        rel_id=f"rel_{rel_idx}",
                    )
                    if rel:
                        relationships.append(rel)
                        rel_idx += 1

                for dm in REL_DIRECTOR_PATTERN.finditer(text):
                    person_cand = dm.group(1).strip()
                    comp_cand = dm.group(2).strip()
                    rel = self._create_relationship_if_entities_exist(
                        entities_by_name=entities_by_name,
                        source_cand=person_cand,
                        target_cand=comp_cand,
                        relation_type=RelationType.DIRECTOR_OF,
                        evidence_ref=b.evidence_ref,
                        rel_id=f"rel_{rel_idx}",
                    )
                    if rel:
                        relationships.append(rel)
                        rel_idx += 1

                for om in REL_OWNS_PATTERN.finditer(text):
                    owner_cand = om.group(1).strip()
                    owned_cand = om.group(2).strip()
                    rel = self._create_relationship_if_entities_exist(
                        entities_by_name=entities_by_name,
                        source_cand=owner_cand,
                        target_cand=owned_cand,
                        relation_type=RelationType.OWNS,
                        evidence_ref=b.evidence_ref,
                        rel_id=f"rel_{rel_idx}",
                    )
                    if rel:
                        relationships.append(rel)
                        rel_idx += 1

        return list(entities_by_name.values()), relationships

    def _add_mention(
        self,
        entities_by_name: dict[str, CDOEntity],
        name: str,
        entity_type: EntityType,
        page_number: int,
        bbox: Any,
        evidence_ref: str,
        matched_text: str,
    ) -> None:
        """Register entity mention and create or enrich entity record."""
        std_key = name.lower()
        mention_id = f"mnt_{uuid.uuid4().hex[:8]}"
        mention = EntityMention(
            mention_id=mention_id,
            page_number=page_number,
            bbox=bbox,
            text=matched_text,
            evidence_ref=evidence_ref,
            confidence=0.95,
        )

        if std_key in entities_by_name:
            existing = entities_by_name[std_key]
            # Create updated CDOEntity with appended mention
            updated_mentions = list(existing.mentions) + [mention]
            entities_by_name[std_key] = CDOEntity(
                entity_id=existing.entity_id,
                name=existing.name,
                entity_type=existing.entity_type,
                mentions=updated_mentions,
                aliases=existing.aliases,
                attributes=existing.attributes,
                result_classification=ResultClassification.EXTRACTED,
            )
        else:
            e_id = f"ent_{uuid.uuid4().hex[:8]}"
            entities_by_name[std_key] = CDOEntity(
                entity_id=e_id,
                name=name,
                entity_type=entity_type,
                mentions=[mention],
                aliases=[name],
                attributes={},
                result_classification=ResultClassification.EXTRACTED,
            )

    def _create_relationship_if_entities_exist(
        self,
        entities_by_name: dict[str, CDOEntity],
        source_cand: str,
        target_cand: str,
        relation_type: RelationType,
        evidence_ref: str,
        rel_id: str,
    ) -> CDORelationship | None:
        """Create relationship only when source and target match known recognized entities."""
        src_entity = self._find_best_entity_match(entities_by_name, source_cand)
        tgt_entity = self._find_best_entity_match(entities_by_name, target_cand)

        if not src_entity or not tgt_entity or src_entity.entity_id == tgt_entity.entity_id:
            return None

        return CDORelationship(
            relationship_id=rel_id,
            source_entity_id=src_entity.entity_id,
            target_entity_id=tgt_entity.entity_id,
            relation_type=relation_type,
            evidence_ref=evidence_ref,
            confidence=0.88,
            result_classification=ResultClassification.EXTRACTED,
        )

    def _find_best_entity_match(
        self, entities_by_name: dict[str, CDOEntity], candidate: str
    ) -> CDOEntity | None:
        """Match candidate string against recognized entities."""
        cand_lower = candidate.lower().strip()
        if cand_lower in entities_by_name:
            return entities_by_name[cand_lower]
        # Partial substring match
        for key, entity in entities_by_name.items():
            if len(key) >= 4 and (key in cand_lower or cand_lower in key):
                return entity
        return None
