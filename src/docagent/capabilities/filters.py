"""Deterministic Capability Filtering and Suitability Assessment."""

from __future__ import annotations

from docagent.capabilities.models import (
    CapabilityCandidate,
    CapabilityDescriptor,
    CapabilityQuery,
)


def normalize_format(fmt: str) -> set[str]:
    """Normalize file format / MIME strings to a standard set of lookup tokens."""
    cleaned = fmt.strip().lower()
    mapping: dict[str, set[str]] = {
        "pdf": {"pdf", "application/pdf"},
        "application/pdf": {"pdf", "application/pdf"},
        "png": {"png", "image/png"},
        "image/png": {"png", "image/png"},
        "jpg": {"jpg", "jpeg", "image/jpeg"},
        "jpeg": {"jpg", "jpeg", "image/jpeg"},
        "image/jpeg": {"jpg", "jpeg", "image/jpeg"},
        "tiff": {"tiff", "tif", "image/tiff"},
        "image/tiff": {"tiff", "tif", "image/tiff"},
        "json": {"json", "application/json"},
        "application/json": {"json", "application/json"},
        "csv": {"csv", "text/csv"},
        "text/csv": {"csv", "text/csv"},
    }
    return mapping.get(cleaned, {cleaned})


class CapabilityFilter:
    """Evaluates whether a descriptor satisfies a query and assesses suitability."""

    @classmethod
    def evaluate(
        cls,
        descriptor: CapabilityDescriptor,
        query: CapabilityQuery,
    ) -> tuple[bool, str, float]:
        """Evaluate descriptor against query.

        Returns:
            (is_match, suitability_reason, relevance_score)
        """
        # 1. Enabled check
        if query.only_enabled and not descriptor.enabled:
            return False, "Capability is currently disabled", 0.0

        # 2. Autonomy level check
        if descriptor.autonomy_level.value > query.max_autonomy_level.value:
            return (
                False,
                f"Autonomy level {descriptor.autonomy_level.name} exceeds "
                f"permitted maximum {query.max_autonomy_level.name}",
                0.0,
            )

        # 3. Category match
        if query.category:
            query_cat = (
                query.category.value
                if hasattr(query.category, "value")
                else str(query.category).lower()
            )
            desc_cat = descriptor.category.value.lower()
            if query_cat != desc_cat:
                return False, f"Category mismatch: expected {query_cat}, found {desc_cat}", 0.0

        # 4. Format compatibility check
        format_matched = True
        if query.format:
            query_formats = normalize_format(query.format)
            desc_formats: set[str] = set()
            for df in descriptor.supported_formats:
                desc_formats.update(normalize_format(df))

            if (
                desc_formats
                and "*" not in descriptor.supported_formats
                and not query_formats.intersection(desc_formats)
            ):
                return (
                    False,
                    f"Format '{query.format}' not supported by capability "
                    f"(supported: {descriptor.supported_formats})",
                    0.0,
                )
            format_matched = True

        # 5. Document type match
        if query.document_type:
            q_dtype = query.document_type.strip().lower()
            if descriptor.supported_document_types:
                desc_types = [dt.lower() for dt in descriptor.supported_document_types]
                if q_dtype not in desc_types:
                    return (
                        False,
                        f"Document type '{query.document_type}' not in supported types: "
                        f"{descriptor.supported_document_types}",
                        0.0,
                    )

        # 6. Domain match
        domain_matched = False
        if query.domain:
            q_dom = query.domain.strip().lower()
            desc_apps = [a.lower() for a in descriptor.applicability]
            if q_dom in desc_apps or "general" in desc_apps:
                domain_matched = True
            elif desc_apps:
                return (
                    False,
                    f"Domain '{query.domain}' not covered by applicability "
                    f"{descriptor.applicability}",
                    0.0,
                )

        # 7. Operations match
        op_matched = False
        if query.operations:
            norm_ops = [op.strip().lower() for op in query.operations]
            desc_id = descriptor.capability_id.lower()
            desc_name = descriptor.name.lower()
            if any(op in desc_id or op in desc_name for op in norm_ops):
                op_matched = True

        # 8. Objective keyword matching & relevance scoring
        score = 0.5
        reasons: list[str] = []

        if op_matched:
            score += 0.3
            reasons.append("Matches requested operation")
        if domain_matched:
            score += 0.1
            reasons.append(f"Applicable to domain '{query.domain}'")
        if format_matched and query.format:
            score += 0.1
            reasons.append(f"Supports format '{query.format}'")

        if query.objective:
            obj_words = set(query.objective.lower().split())
            desc_words = set(
                f"{descriptor.name} {descriptor.description} {descriptor.purpose}".lower().split()
            )
            overlap = obj_words.intersection(desc_words)
            if overlap:
                score += min(0.2, len(overlap) * 0.05)
                reasons.append(f"Keywords matched: {sorted(overlap)[:3]}")

        final_score = min(1.0, max(0.1, score))
        suitability_reason = (
            "; ".join(reasons) if reasons else "General candidate matching category and constraints"
        )

        return True, suitability_reason, round(final_score, 2)

    @classmethod
    def to_candidate(
        cls,
        descriptor: CapabilityDescriptor,
        suitability_reason: str,
        relevance_score: float,
    ) -> CapabilityCandidate:
        """Construct a lightweight CapabilityCandidate from a full descriptor."""
        return CapabilityCandidate(
            capability_id=descriptor.capability_id,
            name=descriptor.name,
            version=descriptor.version,
            category=descriptor.category,
            description=descriptor.description,
            autonomy_level=descriptor.autonomy_level,
            supported_formats=descriptor.supported_formats,
            suitability_reason=suitability_reason,
            is_match=True,
            relevance_score=relevance_score,
        )
