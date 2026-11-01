"""Extensible Multi-Label Document Taxonomy Manager for DocAgent (Phase 2C).

Provides hierarchical, non-closed document taxonomy loaded from external configuration,
supporting multi-label scoring, alias matching, parent-child relationships, and dynamic
runtime registration without application code changes.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

DEFAULT_TAXONOMY_PATH = Path("config/document_taxonomy/taxonomy.yaml")


class TaxonomyNode(BaseModel):
    """Represents a specific document type within a domain."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="Unique stable identifier (e.g., 'annual_report')")
    name: str = Field(description="Human-readable display name")
    domain: str = Field(description="Parent domain identifier (e.g., 'financial')")
    description: str = Field(default="", description="Scope and purpose of this document type")
    aliases: list[str] = Field(default_factory=list, description="Synonyms and trigger keywords")
    subtypes: list[str] = Field(default_factory=list, description="Recognized specific subtypes")
    typical_segments: list[str] = Field(
        default_factory=list, description="Common section/segment names expected in this type"
    )
    confidence_threshold: float = Field(
        default=0.60, ge=0.0, le=1.0, description="Minimum confidence for classification"
    )
    is_active: bool = Field(default=True, description="Whether this type is active in routing")

    @property
    def composite_id(self) -> str:
        """Fully qualified taxonomic identifier: domain.type."""
        return f"{self.domain}.{self.id}"


class TaxonomyDomain(BaseModel):
    """Represents a broad business, legal, or technical document domain."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="Stable domain identifier (e.g., 'financial')")
    name: str = Field(description="Human-readable domain name")
    description: str = Field(default="")
    confidence_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    types: dict[str, TaxonomyNode] = Field(default_factory=dict)


class TaxonomyManager:
    """Manages hierarchical document taxonomy loading, querying, and dynamic extension."""

    def __init__(self, taxonomy_path: Path | str | None = None) -> None:
        self.taxonomy_path = Path(taxonomy_path) if taxonomy_path else DEFAULT_TAXONOMY_PATH
        self.version = "1.0.0"
        self._domains: dict[str, TaxonomyDomain] = {}
        self._types_by_id: dict[str, TaxonomyNode] = {}
        self._alias_index: dict[str, list[TaxonomyNode]] = {}
        self.load()

    def load(self, path: Path | str | None = None) -> None:
        """Load or reload taxonomy from YAML configuration."""
        target_path = Path(path) if path else self.taxonomy_path
        if not target_path.exists():
            logger.warning(
                "Taxonomy file not found at %s; initializing empty taxonomy", target_path
            )
            self._domains = {}
            self._types_by_id = {}
            self._alias_index = {}
            return

        with target_path.open("r", encoding="utf-8") as f:
            raw_data: dict[str, Any] = yaml.safe_load(f) or {}

        self.version = str(raw_data.get("version", "1.0.0"))
        domains_data = raw_data.get("domains", {})

        new_domains: dict[str, TaxonomyDomain] = {}
        new_types: dict[str, TaxonomyNode] = {}
        new_alias_index: dict[str, list[TaxonomyNode]] = {}

        for dom_key, dom_val in domains_data.items():
            if not isinstance(dom_val, dict):
                continue
            dom_name = dom_val.get("name", dom_key.replace("_", " ").title())
            dom_desc = dom_val.get("description", "")
            dom_thresh = float(dom_val.get("confidence_threshold", 0.55))
            node_dict: dict[str, TaxonomyNode] = {}

            raw_types = dom_val.get("types", {})
            for type_key, type_val in raw_types.items():
                if isinstance(type_val, dict):
                    t_name = type_val.get("name", type_key.replace("_", " ").title())
                    t_desc = type_val.get("description", "")
                    t_aliases = [str(a).lower() for a in type_val.get("aliases", [])]
                    t_subtypes = [str(s) for s in type_val.get("subtypes", [])]
                    t_segments = [str(seg) for seg in type_val.get("typical_segments", [])]
                    t_thresh = float(type_val.get("confidence_threshold", dom_thresh))
                    t_active = bool(type_val.get("is_active", True))
                else:
                    # Minimal subtype-only dictionary format
                    t_name = type_key.replace("_", " ").title()
                    t_desc = ""
                    t_aliases = []
                    t_subtypes = [str(s) for s in type_val] if isinstance(type_val, list) else []
                    t_segments = []
                    t_thresh = dom_thresh
                    t_active = True

                # Always include the type_key and human-readable name in alias searches
                all_aliases = list(
                    set(t_aliases + [type_key.lower(), t_name.lower(), type_key.replace("_", " ")])
                )

                node = TaxonomyNode(
                    id=type_key,
                    name=t_name,
                    domain=dom_key,
                    description=t_desc,
                    aliases=all_aliases,
                    subtypes=t_subtypes,
                    typical_segments=t_segments,
                    confidence_threshold=t_thresh,
                    is_active=t_active,
                )
                node_dict[type_key] = node
                new_types[node.composite_id] = node
                new_types[type_key] = node  # Short-form alias

                # Build alias index for fast keyword matching
                for alias in all_aliases:
                    new_alias_index.setdefault(alias, []).append(node)

            new_domains[dom_key] = TaxonomyDomain(
                id=dom_key,
                name=dom_name,
                description=dom_desc,
                confidence_threshold=dom_thresh,
                types=node_dict,
            )

        self._domains = new_domains
        self._types_by_id = new_types
        self._alias_index = new_alias_index
        logger.info(
            "Loaded document taxonomy v%s (%d domains, %d document types)",
            self.version,
            len(self._domains),
            len(self._domains),
        )

    def get_domain(self, domain_id: str) -> TaxonomyDomain | None:
        """Retrieve domain definition by ID."""
        return self._domains.get(domain_id)

    def get_type(self, type_identifier: str) -> TaxonomyNode | None:
        """Retrieve node by short ID or composite ID (e.g. 'financial.annual_report')."""
        return self._types_by_id.get(type_identifier)

    def list_domains(self) -> list[str]:
        """List all registered domain keys."""
        return list(self._domains.keys())

    def list_types(self, domain_id: str | None = None) -> list[TaxonomyNode]:
        """List active document types, optionally filtered by domain."""
        if domain_id:
            dom = self._domains.get(domain_id)
            return [t for t in dom.types.values() if t.is_active] if dom else []
        # Return all unique types across domains
        seen: set[str] = set()
        res: list[TaxonomyNode] = []
        for dom in self._domains.values():
            for t in dom.types.values():
                if t.composite_id not in seen and t.is_active:
                    seen.add(t.composite_id)
                    res.append(t)
        return res

    def register_type(
        self,
        domain_id: str,
        type_id: str,
        name: str,
        subtypes: list[str] | None = None,
        aliases: list[str] | None = None,
        typical_segments: list[str] | None = None,
        confidence_threshold: float = 0.60,
    ) -> TaxonomyNode:
        """Dynamically register or override a document type at runtime without modifying code."""
        domain = self._domains.get(domain_id)
        if not domain:
            domain = TaxonomyDomain(
                id=domain_id,
                name=domain_id.replace("_", " ").title(),
                confidence_threshold=0.55,
                types={},
            )
            self._domains[domain_id] = domain

        raw_aliases = aliases or []
        all_aliases = list(
            set(
                [a.lower() for a in raw_aliases]
                + [type_id.lower(), name.lower(), type_id.replace("_", " ")]
            )
        )

        node = TaxonomyNode(
            id=type_id,
            name=name,
            domain=domain_id,
            description="",
            aliases=all_aliases,
            subtypes=subtypes or [],
            typical_segments=typical_segments or [],
            confidence_threshold=confidence_threshold,
            is_active=True,
        )

        # Update in-memory collections
        new_types = dict(domain.types)
        new_types[type_id] = node
        self._domains[domain_id] = TaxonomyDomain(
            id=domain.id,
            name=domain.name,
            description=domain.description,
            confidence_threshold=domain.confidence_threshold,
            types=new_types,
        )
        self._types_by_id[node.composite_id] = node
        self._types_by_id[type_id] = node

        for alias in all_aliases:
            self._alias_index.setdefault(alias, []).append(node)

        logger.info("Dynamically registered document type: %s", node.composite_id)
        return node

    def validate_label(self, domain_id: str, type_id: str, subtype: str | None = None) -> bool:
        """Check whether a given domain/type/subtype triple is valid under the current taxonomy."""
        dom = self._domains.get(domain_id)
        if not dom:
            return False
        node = dom.types.get(type_id)
        if not node or not node.is_active:
            return False
        return not (subtype and subtype not in node.subtypes)

    def match_text_aliases(self, text: str) -> list[tuple[TaxonomyNode, float]]:
        """Score document types against text content using alias matching.

        Returns list of (TaxonomyNode, match_score) sorted in descending order of score.
        """
        if not text:
            return []

        lower_text = text.lower()
        scores: dict[str, tuple[TaxonomyNode, float]] = {}

        for alias, nodes in self._alias_index.items():
            if len(alias) < 3:
                continue
            # Simple substring and word boundary presence
            if alias in lower_text:
                # Give higher weight to longer, specific multi-word aliases
                weight = 0.5 + min(0.45, len(alias.split()) * 0.15)
                for node in nodes:
                    if not node.is_active:
                        continue
                    curr_node, curr_score = scores.get(node.composite_id, (node, 0.0))
                    new_score = min(0.98, curr_score + (weight * (1.0 - curr_score)))
                    scores[node.composite_id] = (node, new_score)

        ranked = sorted(scores.values(), key=lambda item: item[1], reverse=True)
        return ranked
