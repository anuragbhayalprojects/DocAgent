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


def calculate_discovery_token_budget(
    model_context_window: int,
    reserved_for_prompt: int = 2048,
    reserved_for_history: int = 2048,
    reserved_for_completion: int = 1024,
) -> int:
    """Derive safe Stage A candidate discovery token budget from model specifications.

    Ensures context budgeting is derived from model capabilities rather than hardcoded limits.
    """
    reserved_total = reserved_for_prompt + reserved_for_history + reserved_for_completion
    available = model_context_window - reserved_total
    return max(200, available)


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

        # Sort candidates by relevance score descending, then by name for stable ordering
        candidates.sort(key=lambda c: (-c.relevance_score, c.name))

        # Enforce configurable token budget if requested
        if query.token_budget is not None:
            budget_limited: list[CapabilityCandidate] = []
            used_tokens = 0.0
            for cand in candidates:
                cand_json = cand.model_dump_json()
                cand_tokens = len(cand_json) / 4.0
                if used_tokens + cand_tokens > query.token_budget and budget_limited:
                    break
                budget_limited.append(cand)
                used_tokens += cand_tokens
            candidates = budget_limited

        # Enforce max candidates cap if requested
        if query.max_candidates is not None:
            candidates = candidates[: query.max_candidates]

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
        strict_unsupported: bool = False,
    ) -> ParameterBindingResult:
        """Stage C: Validate proposed execution parameters against the capability's input schema.

        Does NOT execute the capability. Verifies type conformance and required parameter presence.
        """
        desc = self.catalog.get_descriptor(capability_id)
        if not desc:
            raise CapabilityNotFoundError(capability_id, available=list(self.catalog.list_ids()))

        schema = desc.input_schema or {}
        is_valid, errors, missing, unknown = validate_parameters_against_schema(
            proposed_parameters,
            schema,
            strict_unknown=strict_unknown,
            strict_unsupported=strict_unsupported,
        )

        return ParameterBindingResult(
            capability_id=capability_id,
            is_valid=is_valid,
            bound_parameters=dict(proposed_parameters) if is_valid else {},
            validation_errors=errors,
            missing_required=missing,
            unknown_parameters=unknown,
        )
