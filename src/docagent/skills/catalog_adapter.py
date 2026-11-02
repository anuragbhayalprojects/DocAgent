"""Capability Catalog Adapter for Declarative Skills (Milestone 2F.2).

Exposes registered skills as standardized CapabilityDescriptors with category=SKILL
for progressive discovery within CapabilityCatalog without altering execution semantics.
"""

from __future__ import annotations

import logging
from typing import Any

from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.skills.models import SkillDefinition
from docagent.skills.registry import SkillRegistry

logger = logging.getLogger("docagent.skills.catalog_adapter")


class SkillCapabilityAdapter(BaseCapabilityAdapter):
    """Adapter transforming declarative skills into standardized CapabilityDescriptors."""

    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    def build_descriptors(self, enabled_only: bool = True) -> list[CapabilityDescriptor]:
        """Construct CapabilityDescriptor for every registered, valid, and active skill."""
        descriptors: list[CapabilityDescriptor] = []

        for skill in self.registry.list_skills(enabled_only=enabled_only):
            record = self.registry.get_record(skill.skill_id)
            if record and not record.is_valid:
                continue
            desc = self._skill_to_descriptor(skill)
            descriptors.append(desc)

        logger.debug("Built %d skill capability descriptors", len(descriptors))
        return descriptors

    @staticmethod
    def _skill_to_descriptor(skill: SkillDefinition) -> CapabilityDescriptor:
        """Map a declarative SkillDefinition to a CapabilityDescriptor."""
        # Synthesize JSON schema for inputs
        properties: dict[str, Any] = {}
        required: list[str] = []

        for name, spec in skill.inputs.items():
            prop: dict[str, Any] = {
                "type": spec.type,
                "description": spec.description,
            }
            if spec.default is not None:
                prop["default"] = spec.default
            if spec.enum:
                prop["enum"] = list(spec.enum)
            properties[name] = prop

            if spec.required and spec.default is None:
                required.append(name)

        input_schema: dict[str, Any] = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

        # Synthesize JSON schema for outputs
        out_properties: dict[str, Any] = {
            name: {"type": "string", "description": out_def.description}
            for name, out_def in skill.outputs.items()
        }
        output_schema: dict[str, Any] = {
            "type": "object",
            "properties": out_properties,
            "additionalProperties": True,
        }

        # Collect prerequisite capability dependencies
        dependencies: list[str] = []
        for step in skill.steps:
            if step.capability_id not in dependencies:
                dependencies.append(step.capability_id)

        cid = (
            f"skill:{skill.skill_id}" if not skill.skill_id.startswith("skill:") else skill.skill_id
        )

        return CapabilityDescriptor(
            capability_id=cid,
            name=skill.name,
            version=skill.version,
            category=CapabilityCategory.SKILL,
            description=skill.description,
            purpose=skill.description,
            applicability=skill.applicability.domains or ("general",),
            input_schema=input_schema,
            output_schema=output_schema,
            prerequisites=(),
            dependencies=dependencies,
            supported_formats=skill.applicability.document_formats or ("pdf",),
            supported_document_types=skill.applicability.document_types,
            required_permissions=(),
            autonomy_level=skill.autonomy_level,
            resource_requirements={"step_count": len(skill.steps)},
            expected_outputs=tuple(skill.outputs.keys()),
            limitations=("Procedural workflow execution; requires valid step capability bindings",),
            failure_modes=("Step dependency failure", "Timeout", "Permission denial"),
            verification_requirements=skill.verification_requirements,
            implementation_reference=f"docagent.skills.registry.{skill.skill_id}",
            enabled=skill.enabled,
            metadata=skill.metadata,
        )
