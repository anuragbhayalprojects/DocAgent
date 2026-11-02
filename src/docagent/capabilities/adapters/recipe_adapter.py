"""Recipe Adapter for Reflecting Task Recipes into CapabilityDescriptors."""

from __future__ import annotations

import logging
from typing import Any

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.document_intelligence.recipes.registry import RecipeRegistry

logger = logging.getLogger(__name__)


class RecipeCapabilityAdapter(BaseCapabilityAdapter):
    """Reflects TaskRecipes from RecipeRegistry into standardized CapabilityDescriptors."""

    def __init__(self, registry: RecipeRegistry | None = None) -> None:
        self.registry = registry or RecipeRegistry()

    def build_descriptors(self) -> list[CapabilityDescriptor]:
        """Construct CapabilityDescriptor for every registered task recipe."""
        descriptors: list[CapabilityDescriptor] = []

        for recipe in self.registry.list_recipes():
            # Construct input schema from required and optional inputs
            input_props: dict[str, Any] = {}
            for req in recipe.required_inputs:
                input_props[req] = {
                    "type": "string",
                    "description": f"Required recipe input parameter: {req}",
                }
            for opt in recipe.optional_inputs:
                default_val = recipe.default_parameters.get(opt)
                prop_info: dict[str, Any] = {
                    "type": "string",
                    "description": f"Optional recipe input parameter: {opt}",
                }
                if default_val is not None:
                    prop_info["default"] = str(default_val)
                input_props[opt] = prop_info

            input_schema = {
                "type": "object",
                "properties": input_props,
                "required": list(recipe.required_inputs),
                "additionalProperties": True,
            }

            # Construct output schema from expected deliverables
            output_props: dict[str, Any] = {}
            for deliv in recipe.expected_deliverables:
                output_props[deliv] = {
                    "type": "object"
                    if deliv in {"generated_report", "cdo", "export_result"}
                    else "string",
                    "description": f"Recipe deliverable: {deliv}",
                }
            output_schema = {
                "type": "object",
                "properties": output_props,
                "required": list(recipe.expected_deliverables),
                "additionalProperties": True,
            }

            # Constitution-aligned autonomy classification:
            # Level 1: In-memory analytical operations (read, parse, extract, structure)
            # Level 2: Scoped workspace modifications (exporting artifact files to workspace)
            is_workspace_export = (
                "export" in recipe.target_stages
                or "export_result" in recipe.expected_deliverables
                or "primary_export" in recipe.expected_deliverables
            )
            recipe_autonomy = (
                AutonomyLevel.LEVEL_2 if is_workspace_export else AutonomyLevel.LEVEL_1
            )

            desc = CapabilityDescriptor(
                capability_id=recipe.recipe_id,
                name=recipe.name,
                version="1.0.0",
                category=CapabilityCategory.TASK_RECIPE,
                description=recipe.description,
                purpose=f"Intent: {recipe.user_intent}. {recipe.description}",
                applicability=["general", "financial", "legal", "corporate", "regulatory"],
                input_schema=input_schema,
                output_schema=output_schema,
                prerequisites=["source_path_exists"],
                dependencies=[recipe.pipeline_id],
                supported_formats=[
                    "application/pdf",
                    "pdf",
                    "image/png",
                    "image/tiff",
                    "png",
                    "tiff",
                ],
                supported_document_types=[],
                required_permissions=[],
                autonomy_level=recipe_autonomy,
                resource_requirements={
                    "pipeline_id": recipe.pipeline_id,
                    "target_stages_count": len(recipe.target_stages),
                    "concurrency_limit": 1,
                },
                expected_outputs=list(recipe.expected_deliverables),
                limitations=[
                    f"Underlying pipeline: {recipe.pipeline_id}",
                    f"Failure handling: {recipe.failure_handling}",
                ],
                failure_modes=["PIPELINE_ERROR", "UNMET_VERIFICATION_CRITERIA"],
                verification_requirements=list(recipe.verification_criteria),
                implementation_reference=f"config/recipes/{recipe.recipe_id}.yaml",
                enabled=True,
                metadata={
                    "user_intent": recipe.user_intent,
                    "pipeline_id": recipe.pipeline_id,
                    "default_parameters": recipe.default_parameters,
                    "target_stages": recipe.target_stages,
                },
            )
            descriptors.append(desc)

        return descriptors
