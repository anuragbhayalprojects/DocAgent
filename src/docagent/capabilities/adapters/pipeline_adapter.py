"""Pipeline Adapter for Reflecting Document Pipelines into CapabilityDescriptors."""

from __future__ import annotations

import logging
from typing import Any

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.document_intelligence.pipeline.pipeline_factory import PipelineFactory

logger = logging.getLogger(__name__)

MODALITY_FORMAT_MAP: dict[str, list[str]] = {
    "digital": ["application/pdf", "pdf"],
    "scanned": ["image/png", "image/jpeg", "image/tiff", "pdf", "png", "jpg", "tiff"],
    "mixed": ["application/pdf", "pdf", "image/png", "image/tiff", "png", "tiff"],
}


class PipelineCapabilityAdapter(BaseCapabilityAdapter):
    """Reflects PipelineDefinitions from PipelineFactory into standardized CapabilityDescriptors."""

    def __init__(self, factory: PipelineFactory | None = None) -> None:
        self.factory = factory or PipelineFactory()

    def build_descriptors(self) -> list[CapabilityDescriptor]:
        """Construct CapabilityDescriptor for every registered pipeline."""
        descriptors: list[CapabilityDescriptor] = []

        for pipeline_def in self.factory.list_pipelines():
            # Derive supported formats from declared modalities
            formats: set[str] = set()
            for mod in pipeline_def.applicable_modalities:
                formats.update(MODALITY_FORMAT_MAP.get(mod, ["application/pdf", "pdf"]))
            if not formats:
                formats = {"application/pdf", "pdf"}

            # Build standardized input schema
            input_props: dict[str, Any] = {}
            for req in pipeline_def.required_inputs:
                input_props[req] = {
                    "type": "string",
                    "description": f"Pipeline input parameter: {req}",
                }
            input_schema = {
                "type": "object",
                "properties": input_props,
                "required": list(pipeline_def.required_inputs),
                "additionalProperties": True,
            }

            # Build standardized output schema
            output_props: dict[str, Any] = {}
            for out in pipeline_def.expected_outputs:
                output_props[out] = {
                    "type": "object" if out in {"cdo", "generated_report"} else "string",
                    "description": f"Pipeline produced artifact/field: {out}",
                }
            output_schema = {
                "type": "object",
                "properties": output_props,
                "required": list(pipeline_def.expected_outputs),
                "additionalProperties": True,
            }

            # Sum execution timeouts across all stages
            total_timeout = sum(stage.timeout_seconds for stage in pipeline_def.stages)
            underlying_tools = [stage.tool_id for stage in pipeline_def.stages]

            desc = CapabilityDescriptor(
                capability_id=pipeline_def.pipeline_id,
                name=pipeline_def.name,
                version=pipeline_def.version,
                category=CapabilityCategory.DOCUMENT_PIPELINE,
                description=pipeline_def.description,
                purpose=f"Multi-stage document processing workflow: {pipeline_def.name}",
                applicability=["general", "financial", "legal", "corporate", "regulatory"],
                input_schema=input_schema,
                output_schema=output_schema,
                prerequisites=["source_path_exists"],
                dependencies=underlying_tools,
                supported_formats=sorted(formats),
                supported_document_types=list(pipeline_def.applicable_doc_types),
                required_permissions=[],
                autonomy_level=AutonomyLevel.LEVEL_1,
                resource_requirements={
                    "timeout_seconds": total_timeout,
                    "stages_count": len(pipeline_def.stages),
                    "max_memory_mb": 512,
                    "concurrency_limit": 1,
                },
                expected_outputs=list(pipeline_def.expected_outputs),
                limitations=[
                    f"Failure policy: {pipeline_def.failure_policy}",
                    f"Applicable modalities: {pipeline_def.applicable_modalities}",
                ],
                failure_modes=[
                    "STAGE_TIMEOUT",
                    "STAGE_DEPENDENCY_ERROR",
                    "PIPELINE_EXECUTION_FAILURE",
                ],
                verification_requirements=["cdo_validation_check"],
                implementation_reference=f"config/pipelines/{pipeline_def.pipeline_id}.yaml",
                enabled=True,
                metadata={
                    "stages": [s.stage_id for s in pipeline_def.stages],
                    "failure_policy": str(pipeline_def.failure_policy),
                    "modalities": pipeline_def.applicable_modalities,
                },
            )
            descriptors.append(desc)

        return descriptors
