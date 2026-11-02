"""Base Capability Adapter Abstract Class."""

from abc import ABC, abstractmethod

from docagent.capabilities.models import CapabilityDescriptor


class BaseCapabilityAdapter(ABC):
    """Abstract contract for transforming underlying subsystem assets into CapabilityDescriptors."""

    @abstractmethod
    def build_descriptors(self) -> list[CapabilityDescriptor]:
        """Construct and return standardized capability descriptors."""
        ...
