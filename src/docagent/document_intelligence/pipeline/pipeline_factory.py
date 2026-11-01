"""Pipeline Factory for Loading and Registering Pipeline Definitions (Phase 2E).

Loads declarative YAML pipeline definitions, performs schema validation, resolves
topological dependencies, and maintains an in-memory catalog of pipeline templates.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from docagent.document_intelligence.pipeline.exceptions import PipelineValidationError
from docagent.document_intelligence.pipeline.models import PipelineDefinition
from docagent.document_intelligence.pipeline.pipeline_validator import PipelineValidator
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger("docagent.document_intelligence.pipeline.factory")


def get_default_pipelines_dir() -> Path:
    """Resolve default path to config/pipelines/ relative to project root."""
    return Path(__file__).resolve().parent.parent.parent.parent.parent / "config" / "pipelines"


class PipelineFactory:
    """Loads, validates, and serves pre-configured PipelineDefinitions."""

    def __init__(
        self,
        config_dir: Path | str | None = None,
        tool_registry: ToolRegistry | None = None,
        validator: PipelineValidator | None = None,
    ) -> None:
        self.config_dir = Path(config_dir) if config_dir else get_default_pipelines_dir()
        self.validator = validator or PipelineValidator(tool_registry=tool_registry)
        self._definitions: dict[str, PipelineDefinition] = {}

        if self.config_dir.exists():
            self.load_from_directory(self.config_dir)

    def load_from_file(self, file_path: Path | str) -> PipelineDefinition:
        """Parse, validate, and register a single YAML pipeline definition."""
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Pipeline definition file not found: {p}")

        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if not isinstance(data, dict):
            raise PipelineValidationError(f"Invalid YAML content in {p}: root must be a mapping")

        # Support both root pipeline object and nested 'pipeline' key
        pipeline_data = data.get("pipeline", data)
        pipeline_def = PipelineDefinition.model_validate(pipeline_data)

        # Validate topological consistency
        self.validator.validate(pipeline_def, raise_on_error=True)
        self._definitions[pipeline_def.pipeline_id] = pipeline_def
        logger.info(
            "Loaded pipeline definition '%s' (v%s)", pipeline_def.pipeline_id, pipeline_def.version
        )
        return pipeline_def

    def load_from_directory(self, dir_path: Path | str) -> int:
        """Scan directory for *.yaml / *.yml files and load pipeline definitions."""
        d = Path(dir_path)
        if not d.exists() or not d.is_dir():
            logger.warning("Pipeline directory '%s' does not exist", d)
            return 0

        count = 0
        for p in sorted(d.glob("*.yaml")) + sorted(d.glob("*.yml")):
            try:
                self.load_from_file(p)
                count += 1
            except Exception as e:
                logger.error("Failed to load pipeline definition from '%s': %s", p, e)
        return count

    def get_pipeline(self, pipeline_id: str) -> PipelineDefinition:
        """Retrieve a pipeline definition by ID, raising KeyError if not found."""
        if pipeline_id not in self._definitions:
            available = list(self._definitions.keys())
            raise KeyError(f"Pipeline '{pipeline_id}' not found. Available pipelines: {available}")
        return self._definitions[pipeline_id]

    def list_pipelines(self) -> list[PipelineDefinition]:
        """Return list of all registered pipeline definitions."""
        return list(self._definitions.values())

    def register_pipeline(self, pipeline_def: PipelineDefinition) -> None:
        """Programmatically register a PipelineDefinition instance."""
        self.validator.validate(pipeline_def, raise_on_error=True)
        self._definitions[pipeline_def.pipeline_id] = pipeline_def
