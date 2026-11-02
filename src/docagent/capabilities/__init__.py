"""Unified Capability Catalog and Discovery Bridge for DocAgent (Phase 2F)."""

from docagent.capabilities.catalog import CapabilityCatalog
from docagent.capabilities.discovery import (
    CapabilityProvider,
    ProgressiveDiscoveryEngine,
    calculate_discovery_token_budget,
)
from docagent.capabilities.exceptions import (
    CapabilityCatalogError,
    CapabilityNotFoundError,
    CapabilityValidationError,
    DuplicateCapabilityError,
    IncompatibleCapabilityError,
    ParameterBindingError,
    PrerequisiteNotMetError,
)
from docagent.capabilities.filters import CapabilityFilter
from docagent.capabilities.models import (
    CapabilityCandidate,
    CapabilityCategory,
    CapabilityDescriptor,
    CapabilityQuery,
    FrozenDict,
    ParameterBindingResult,
)
from docagent.capabilities.schema_resolver import (
    UNSUPPORTED_KEYWORDS,
    resolve_json_schema,
    validate_parameters_against_schema,
)

__all__ = [
    "CapabilityCandidate",
    "CapabilityCatalog",
    "CapabilityCatalogError",
    "CapabilityCategory",
    "CapabilityDescriptor",
    "CapabilityFilter",
    "CapabilityNotFoundError",
    "CapabilityProvider",
    "CapabilityQuery",
    "CapabilityValidationError",
    "DuplicateCapabilityError",
    "FrozenDict",
    "IncompatibleCapabilityError",
    "ParameterBindingError",
    "ParameterBindingResult",
    "PrerequisiteNotMetError",
    "ProgressiveDiscoveryEngine",
    "UNSUPPORTED_KEYWORDS",
    "calculate_discovery_token_budget",
    "resolve_json_schema",
    "validate_parameters_against_schema",
]
