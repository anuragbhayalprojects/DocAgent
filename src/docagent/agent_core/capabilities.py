"""Agent Core Capability Discovery Bridge (Milestone 2F.1).

Re-exports the Unified Capability Catalog and discovery interfaces for Agent Core consumers.
"""

from docagent.capabilities import (
    CapabilityCandidate,
    CapabilityCatalog,
    CapabilityCategory,
    CapabilityDescriptor,
    CapabilityNotFoundError,
    CapabilityQuery,
    ParameterBindingResult,
)

__all__ = [
    "CapabilityCandidate",
    "CapabilityCatalog",
    "CapabilityCategory",
    "CapabilityDescriptor",
    "CapabilityNotFoundError",
    "CapabilityQuery",
    "ParameterBindingResult",
]
