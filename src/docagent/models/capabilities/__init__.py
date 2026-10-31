"""Capability specifications and registry."""

from docagent.models.capabilities.models import (
    CapabilityRequirements,
    CapabilitySpec,
    ModelCapability,
    PreferredModelSpec,
)
from docagent.models.capabilities.registry import CapabilityRegistry

__all__ = [
    "CapabilityRegistry",
    "CapabilityRequirements",
    "CapabilitySpec",
    "ModelCapability",
    "PreferredModelSpec",
]
