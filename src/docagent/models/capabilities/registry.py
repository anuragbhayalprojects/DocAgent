"""DocAgent Capability Registry.

Maintains independently defined, extensible capabilities and provides
matching logic against model specifications.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from docagent.models.capabilities.models import (
    CapabilityRequirements,
    CapabilitySpec,
    ModelCapability,
    PreferredModelSpec,
)

logger = logging.getLogger(__name__)


class CapabilityRegistry:
    """Registry managing capability definitions, feature requirements, and model preferences."""

    def __init__(self) -> None:
        self._capabilities: dict[ModelCapability, CapabilitySpec] = {}

    def register(self, spec: CapabilitySpec) -> None:
        """Register or update a capability specification."""
        self._capabilities[spec.capability] = spec
        logger.debug(
            "Registered capability '%s' (%s) with %d preferred models",
            spec.name,
            spec.capability.value,
            len(spec.preferred_models),
        )

    def get(self, capability: ModelCapability | str) -> CapabilitySpec | None:
        """Look up a capability specification by enum or string identifier."""
        if isinstance(capability, str):
            try:
                cap_enum = ModelCapability.from_str(capability)
            except ValueError:
                return None
        else:
            cap_enum = capability
        return self._capabilities.get(cap_enum)

    def list_capabilities(self) -> list[CapabilitySpec]:
        """Return all registered capability specifications."""
        return list(self._capabilities.values())

    def has_capability(self, capability: ModelCapability | str) -> bool:
        """Check if a capability is registered."""
        return self.get(capability) is not None

    def satisfies_requirements(
        self,
        requirements: CapabilityRequirements,
        model_context_window: int,
        supports_structured_output: bool,
        supports_vision: bool,
    ) -> tuple[bool, str]:
        """Check if a candidate model's attributes satisfy the capability requirements."""
        if model_context_window < requirements.min_context_window:
            return (
                False,
                f"Context window ({model_context_window} tokens) below required minimum "
                f"({requirements.min_context_window} tokens)",
            )
        if requirements.requires_structured_output and not supports_structured_output:
            return False, "Model does not declare structured output support"
        if requirements.requires_vision and not supports_vision:
            return False, "Model does not declare vision / multimodal input support"
        return True, "Requirements satisfied"

    def load_from_yaml(self, path: Path | str) -> None:
        """Load capability specifications from a YAML configuration file."""
        cfg_path = Path(path)
        if not cfg_path.exists():
            raise FileNotFoundError(f"Capability configuration not found: {cfg_path}")

        with open(cfg_path, encoding="utf-8") as f:
            data: dict[str, Any] = yaml.safe_load(f) or {}

        capabilities_data = data.get("capabilities", {})
        for cap_key, cap_data in capabilities_data.items():
            try:
                cap_enum = ModelCapability.from_str(cap_key)
            except ValueError:
                logger.warning("Skipping unrecognized capability key in YAML: '%s'", cap_key)
                continue

            preferred_models: list[PreferredModelSpec] = []
            for idx, pm in enumerate(cap_data.get("preferred_models", [])):
                preferred_models.append(
                    PreferredModelSpec(
                        provider=pm.get("provider", ""),
                        model=pm.get("model", ""),
                        priority=idx + 1,
                    )
                )

            spec = CapabilitySpec(
                name=cap_key,
                capability=cap_enum,
                description=cap_data.get("description", ""),
                min_context_window=cap_data.get("min_context_window", 4096),
                required_features=cap_data.get("required_features", []),
                preferred_models=preferred_models,
                metadata=cap_data.get("metadata", {}),
            )
            self.register(spec)

        logger.info(
            "Loaded %d capabilities from %s",
            len(self._capabilities),
            cfg_path,
        )
