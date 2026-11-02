"""Progressive Discovery Engine Implementing Stages A, B, and C."""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

from docagent.capabilities.exceptions import CapabilityNotFoundError
from docagent.capabilities.filters import CapabilityFilter
from docagent.capabilities.models import (
    CapabilityCandidate,
    CapabilityDescriptor,
    CapabilityQuery,
    ParameterBindingResult,
)
from docagent.capabilities.schema_resolver import validate_parameters_against_schema

logger = logging.getLogger(__name__)


@runtime_checkable
class CapabilityProvider(Protocol):
    """Protocol for capability providers consumed by the progressive discovery engine."""

    def list_descriptors(self) -> list[CapabilityDescriptor]:
        """Return all registered capability descriptors."""
        ...

    def get_descriptor(self, capability_id: str) -> CapabilityDescriptor | None:
        """Return a descriptor by ID or None."""
        ...

    def list_ids(self) -> list[str]:
        """Return all registered capability IDs."""
        ...


class ProgressiveDiscoveryEngine:
    """Implements 3-stage progressive capability discovery for Agent Core planning.

    Stage A: Coarse Discovery (Lightweight candidate filtering by domain/format/intent).
    Stage B: Schema Resolution (Resolving detailed input/output JSON schemas for candidates).
    Stage C: Parameter Binding (Validating proposed execution parameters against input schema).
    """

    def __init__(self, catalog: CapabilityProvider) -> None:
        self.catalog = catalog

    def stage_a_discover_candidates(
        self,
        query: CapabilityQuery,
    ) -> list[CapabilityCandidate]:
        """Stage A: Filter capabilities and return candidate summaries with grounded reasons.

        Token footprint is kept minimal (typically <= 150 tokens per candidate) to preserve
        local LLM prompt context budgets on Apple Silicon.
        """
        all_descriptors = self.catalog.list_descriptors()
        candidates: list[CapabilityCandidate] = []

        for desc in all_descriptors:
            is_match, reason, score = CapabilityFilter.evaluate(desc, query)
            if is_match:
                cand = CapabilityFilter.to_candidate(desc, reason, score)
                candidates.append(cand)

        # Sort candidates by relevance score descending, then by name
        candidates.sort(key=lambda c: (-c.relevance_score, c.name))
        return candidates

    def stage_b_resolve_schemas(
        self,
        candidate_ids: list[str],
    ) -> dict[str, CapabilityDescriptor]:
        """Stage B: Retrieve full descriptors and schemas for selected candidates."""
        resolved: dict[str, CapabilityDescriptor] = {}
        missing: list[str] = []

        for cid in candidate_ids:
            desc = self.catalog.get_descriptor(cid)
            if desc:
                resolved[cid] = desc
            else:
                missing.append(cid)

        if missing:
            raise CapabilityNotFoundError(missing[0], available=list(self.catalog.list_ids()))

        return resolved

    def stage_c_bind_parameters(
        self,
        capability_id: str,
        proposed_parameters: dict[str, Any],
        strict_unknown: bool = False,
    ) -> ParameterBindingResult:
        """Stage C: Validate proposed execution parameters against the capability's input schema.

        Does NOT execute the capability. Verifies type conformance and required parameter presence.
        """
        desc = self.catalog.get_descriptor(capability_id)
        if not desc:
            raise CapabilityNotFoundError(capability_id, available=list(self.catalog.list_ids()))

        schema = desc.input_schema or {}
        is_valid, errors, missing, unknown = validate_parameters_against_schema(
            proposed_parameters, schema, strict_unknown=strict_unknown
        )

        return ParameterBindingResult(
            capability_id=capability_id,
            is_valid=is_valid,
            bound_parameters=dict(proposed_parameters) if is_valid else {},
            validation_errors=errors,
            missing_required=missing,
            unknown_parameters=unknown,
        )
