"""Model Capability Reference Adapter for Reflecting Model Gateway Capabilities."""

from __future__ import annotations

import logging
from pathlib import Path

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.models.capabilities.registry import CapabilityRegistry

logger = logging.getLogger(__name__)


def get_default_models_config_path() -> Path:
    """Resolve default path to config/models/registry.yaml."""
    return (
        Path(__file__).resolve().parent.parent.parent.parent.parent
        / "config"
        / "models"
        / "registry.yaml"
    )


class ModelCapabilityAdapter(BaseCapabilityAdapter):
    """Reflects ModelCapability definitions from Model Gateway into read-only descriptors.

    Maintains the architectural boundary: Model Gateway remains the sole owner of model invocation
    and model routing. The Capability Catalog exposes capabilities purely as metadata references.
    """

    def __init__(self, registry: CapabilityRegistry | None = None) -> None:
        self.registry = registry or CapabilityRegistry()
        if not self.registry.list_capabilities():
            cfg_path = get_default_models_config_path()
            if cfg_path.exists():
                try:
                    self.registry.load_from_yaml(cfg_path)
                except Exception as e:
                    logger.warning("Could not load model capabilities from %s: %s", cfg_path, e)

    def build_descriptors(self) -> list[CapabilityDescriptor]:
        """Construct read-only CapabilityDescriptors for registered model capabilities."""
        descriptors: list[CapabilityDescriptor] = []

        for spec in self.registry.list_capabilities():
            cap_id = f"model:{spec.capability.value}"
            preferred_models = [f"{pm.provider}/{pm.model}" for pm in spec.preferred_models]

            desc = CapabilityDescriptor(
                capability_id=cap_id,
                name=f"Model: {spec.name}",
                version="1.0.0",
                category=CapabilityCategory.MODEL,
                description=spec.description,
                purpose=f"Local LLM cognitive capability: {spec.description}",
                applicability=["general", "financial", "legal", "corporate", "regulatory"],
                input_schema={
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string"},
                        "system_instruction": {"type": "string"},
                        "schema": {"type": "object"},
                    },
                    "required": ["prompt"],
                },
                output_schema={
                    "type": "object",
                    "properties": {
                        "content": {"type": "string"},
                        "structured_data": {"type": "object"},
                    },
                    "required": ["content"],
                },
                prerequisites=["local_model_provider_online"],
                dependencies=preferred_models,
                supported_formats=["text/plain", "application/json"],
                supported_document_types=[],
                required_permissions=[],
                autonomy_level=AutonomyLevel.LEVEL_1,
                resource_requirements={
                    "min_context_window": spec.min_context_window,
                    "required_features": spec.required_features,
                    "concurrency_limit": 1,
                },
                expected_outputs=["content"],
                limitations=[
                    "Cognitive semantic capability; actual invocation is mediated "
                    "exclusively via ModelGateway",
                    f"Minimum context window: {spec.min_context_window} tokens",
                ],
                failure_modes=["MODEL_PROVIDER_OFFLINE", "CONTEXT_WINDOW_EXCEEDED"],
                verification_requirements=["optional_semantic_validation"],
                implementation_reference="docagent.models.gateway.gateway.ModelGateway",
                enabled=True,
                metadata={
                    "capability_enum": spec.capability.value,
                    "preferred_models": [pm.model_dump() for pm in spec.preferred_models],
                    "min_context_window": spec.min_context_window,
                },
            )
            descriptors.append(desc)

        return descriptors
