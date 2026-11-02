"""Unified Capability Catalog and Discovery Bridge for DocAgent (Phase 2F)."""

from docagent.capabilities.catalog import CapabilityCatalog
from docagent.capabilities.discovery import CapabilityProvider, ProgressiveDiscoveryEngine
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
    ParameterBindingResult,
)
from docagent.capabilities.schema_resolver import (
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
    "IncompatibleCapabilityError",
    "ParameterBindingError",
    "ParameterBindingResult",
    "PrerequisiteNotMetError",
    "ProgressiveDiscoveryEngine",
    "resolve_json_schema",
    "validate_parameters_against_schema",
]
