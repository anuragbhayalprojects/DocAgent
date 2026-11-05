"""DocAgent Model Router.

Performs deterministic, capability-aware routing of model requests based on
registered capabilities, model metadata, operational status, and provider health.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from docagent.models.capabilities.models import CapabilityRequirements, ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.exceptions import (
    CapabilityNotSupportedError,
    ProviderUnavailableError,
)
from docagent.models.gateway.models import ModelRequest, RoutingDecision
from docagent.models.providers.base import BaseProviderAdapter
from docagent.models.registry.models import ModelMetadata, ModelStatus
from docagent.models.registry.registry import ModelRegistry

logger = logging.getLogger(__name__)


class ModelRouter:
    """Routes model requests to appropriate registered models and provider adapters."""

    def __init__(
        self,
        capability_registry: CapabilityRegistry,
        model_registry: ModelRegistry,
        provider_adapters: Mapping[str, BaseProviderAdapter],
    ) -> None:
        self.capability_registry = capability_registry
        self.model_registry = model_registry
        self.provider_adapters = dict(provider_adapters)

    def register_provider(self, adapter: BaseProviderAdapter) -> None:
        """Register or update a provider adapter."""
        self.provider_adapters[adapter.provider_name.lower()] = adapter

    def route(
        self, request: ModelRequest
    ) -> tuple[ModelMetadata, BaseProviderAdapter, RoutingDecision]:
        """Determine the optimal model and provider for a request.

        Evaluation order:
        1. Resolve requested capability enum.
        2. Filter candidate models supporting the capability.
        3. Match caller preference (preferred_model/provider) if specified & compatible.
        4. Prioritize configured preferred models for the capability.
        5. Filter for requirement satisfaction (context window, structured output, vision).
        6. Verify provider registration and health/availability.
        7. Break ties using priority_rank.
        """
        # 1. Resolve capability
        if isinstance(request.capability, str):
            try:
                cap_enum = ModelCapability.from_str(request.capability)
            except ValueError as e:
                raise CapabilityNotSupportedError(
                    f"Unknown capability requested: '{request.capability}'"
                ) from e
        else:
            cap_enum = request.capability

        cap_spec = self.capability_registry.get(cap_enum)
        min_context = cap_spec.min_context_window if cap_spec else 4096

        requirements = CapabilityRequirements(
            capability=cap_enum,
            min_context_window=min_context,
            requires_structured_output=request.response_schema is not None,
            requires_vision="image" in request.metadata.get("features", []),
        )

        # 2. Get candidate models
        candidates = self.model_registry.find_by_capability(cap_enum)
        if not candidates:
            # Check if any model in registry matches requested capability
            raise CapabilityNotSupportedError(
                f"No registered models support capability '{cap_enum.value}'"
            )

        alternatives_considered: list[str] = [f"{m.provider}/{m.model_id}" for m in candidates]

        # 3. Build ranked candidate list
        ranked_candidates: list[ModelMetadata] = []
        resolved_pref = (
            self.model_registry.resolve_alias(request.preferred_model)
            if request.preferred_model
            else None
        )

        # If caller specified preferred model / provider
        if request.preferred_model:
            preferred = [
                m
                for m in candidates
                if (m.model_id in (request.preferred_model, resolved_pref))
                and (
                    not request.preferred_provider
                    or m.provider.lower() == request.preferred_provider.lower()
                )
            ]
            ranked_candidates.extend(preferred)

        # Then active models in capability preferred_models list
        if cap_spec:
            for pm in cap_spec.preferred_models:
                canon_pm = self.model_registry.resolve_alias(pm.model)
                matching = [
                    m
                    for m in candidates
                    if m.provider.lower() == pm.provider.lower()
                    and (m.model_id in (pm.model, canon_pm))
                    and m.is_active
                ]
                for m in matching:
                    if m not in ranked_candidates:
                        ranked_candidates.append(m)

        # Then remaining active candidates
        for m in [c for c in candidates if c.is_active]:
            if m not in ranked_candidates:
                ranked_candidates.append(m)

        # Then inactive preferred models as fallback
        if cap_spec:
            for pm in cap_spec.preferred_models:
                canon_pm = self.model_registry.resolve_alias(pm.model)
                matching = [
                    m
                    for m in candidates
                    if m.provider.lower() == pm.provider.lower()
                    and (m.model_id in (pm.model, canon_pm))
                ]
                for m in matching:
                    if m not in ranked_candidates:
                        ranked_candidates.append(m)

        # Finally any remaining candidates by priority rank
        for m in candidates:
            if m not in ranked_candidates:
                ranked_candidates.append(m)

        # 4. Iterate through ranked candidates and find first available that satisfies requirements
        selected_model: ModelMetadata | None = None
        selected_adapter: BaseProviderAdapter | None = None
        fallback_occurred = False
        fallback_reason: str | None = None
        rejection_reasons: list[str] = []

        primary_candidate = ranked_candidates[0] if ranked_candidates else None

        # Pass 1: Try active candidates (or user-preferred model) first
        active_candidates = [
            c for c in ranked_candidates if c.is_active or request.preferred_model
        ]
        for idx, candidate in enumerate(active_candidates):
            # Check model status
            if candidate.status == ModelStatus.UNAVAILABLE:
                rejection_reasons.append(
                    f"Model {candidate.provider}/{candidate.model_id} status is UNAVAILABLE"
                )
                continue

            # Check requirements
            satisfied, reason = self.capability_registry.satisfies_requirements(
                requirements=requirements,
                model_context_window=candidate.context_window_tokens,
                supports_structured_output=candidate.supports_structured_output,
                supports_vision=candidate.supports_vision,
            )
            if not satisfied:
                rejection_reasons.append(
                    f"Model {candidate.provider}/{candidate.model_id} unsatisfied: {reason}"
                )
                continue

            # Check provider adapter registration
            adapter = self.provider_adapters.get(candidate.provider.lower())
            if not adapter:
                rejection_reasons.append(
                    f"Provider '{candidate.provider}' has no registered adapter in gateway"
                )
                continue

            # Check provider availability
            if not adapter.is_available():
                rejection_reasons.append(
                    f"Provider '{candidate.provider}' is offline or unreachable"
                )
                continue

            # Found a match among active models!
            selected_model = candidate
            selected_adapter = adapter
            if idx > 0 and primary_candidate and candidate != primary_candidate:
                fallback_occurred = True
                rej_str = rejection_reasons[0] if rejection_reasons else "unavailable"
                fallback_reason = (
                    f"Primary model '{primary_candidate.provider}/{primary_candidate.model_id}' "
                    f"was not selectable ({rej_str}); fell back to "
                    f"'{candidate.provider}/{candidate.model_id}'."
                )
            break

        # Pass 2: If no active candidate succeeded, fall back to inactive candidates
        if not selected_model:
            remaining_candidates = [c for c in ranked_candidates if c not in active_candidates]
            for candidate in remaining_candidates:
                # Check model status
                if candidate.status == ModelStatus.UNAVAILABLE:
                    rejection_reasons.append(
                        f"Model {candidate.provider}/{candidate.model_id} status is UNAVAILABLE"
                    )
                    continue

                # Check requirements
                satisfied, reason = self.capability_registry.satisfies_requirements(
                    requirements=requirements,
                    model_context_window=candidate.context_window_tokens,
                    supports_structured_output=candidate.supports_structured_output,
                    supports_vision=candidate.supports_vision,
                )
                if not satisfied:
                    rejection_reasons.append(
                        f"Model {candidate.provider}/{candidate.model_id} unsatisfied: {reason}"
                    )
                    continue

                # Check provider adapter registration
                adapter = self.provider_adapters.get(candidate.provider.lower())
                if not adapter:
                    rejection_reasons.append(
                        f"Provider '{candidate.provider}' has no registered adapter in gateway"
                    )
                    continue

                # Check provider availability
                if not adapter.is_available():
                    rejection_reasons.append(
                        f"Provider '{candidate.provider}' is offline or unreachable"
                    )
                    continue

                # Found a fallback match!
                selected_model = candidate
                selected_adapter = adapter
                fallback_occurred = True
                rej_str = rejection_reasons[0] if rejection_reasons else "unavailable"
                fallback_reason = (
                    f"Active models were not selectable ({rej_str}); fell back to "
                    f"'{candidate.provider}/{candidate.model_id}'."
                )
                break

        if not selected_model or not selected_adapter:
            reasons_summary = "; ".join(rejection_reasons)
            raise ProviderUnavailableError(
                f"No available provider or model for capability '{cap_enum.value}'. "
                f"Evaluation notes: [{reasons_summary}]"
            )

        reason = (
            f"Selected model '{selected_model.model_id}' ({selected_model.provider}) "
            f"for capability '{cap_enum.value}'"
        )
        if fallback_occurred:
            reason += f" (fallback: {fallback_reason})"

        decision = RoutingDecision(
            selected_model_id=selected_model.model_id,
            selected_provider=selected_model.provider,
            capability_matched=cap_enum,
            reason=reason,
            fallback_occurred=fallback_occurred,
            fallback_reason=fallback_reason,
            alternatives_considered=alternatives_considered,
        )

        logger.info(
            "ModelRouter routed capability '%s' to '%s/%s' (fallback=%s)",
            cap_enum.value,
            selected_model.provider,
            selected_model.model_id,
            fallback_occurred,
        )

        return selected_model, selected_adapter, decision
