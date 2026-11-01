"""Topology and Dependency Validator for Pipeline Definitions (Phase 2E).

Performs DAG topological verification, cycle detection, input satisfiability analysis,
and tool existence validation across pipeline stage definitions.
"""

from __future__ import annotations

import logging
from typing import Any

from docagent.document_intelligence.pipeline.exceptions import PipelineValidationError
from docagent.document_intelligence.pipeline.models import PipelineDefinition
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger("docagent.document_intelligence.pipeline.validator")


class PipelineValidator:
    """Validates structural soundness, acyclicity, and input satisfiability of pipelines."""

    def __init__(self, tool_registry: ToolRegistry | None = None) -> None:
        self.tool_registry = tool_registry

    def validate(
        self,
        pipeline_def: PipelineDefinition,
        raise_on_error: bool = False,
    ) -> dict[str, Any]:
        """Validate pipeline definition for acyclicity, dependencies, and tool availability."""
        errors: list[str] = []
        warnings: list[str] = []

        # 1. Basic validation
        if not pipeline_def.stages:
            errors.append(f"Pipeline '{pipeline_def.pipeline_id}' contains no stages")

        # 2. Stage ID uniqueness
        seen_ids: set[str] = set()
        stage_by_id = {}
        for s in pipeline_def.stages:
            if s.stage_id in seen_ids:
                errors.append(
                    f"Duplicate stage_id '{s.stage_id}' in pipeline '{pipeline_def.pipeline_id}'"
                )
            seen_ids.add(s.stage_id)
            stage_by_id[s.stage_id] = s

        # 3. Dependency existence & Cycle detection (DAG check)
        # Build adjacency graph: stage_id -> list of dependent stage_ids
        adj: dict[str, list[str]] = {s.stage_id: [] for s in pipeline_def.stages}
        in_degree: dict[str, int] = {s.stage_id: 0 for s in pipeline_def.stages}

        for s in pipeline_def.stages:
            for dep in s.dependencies:
                if dep not in seen_ids:
                    errors.append(f"Stage '{s.stage_id}' declares non-existent dependency '{dep}'")
                else:
                    adj[dep].append(s.stage_id)
                    in_degree[s.stage_id] += 1

        # Kahn's algorithm for topological sorting and cycle detection
        queue = [s_id for s_id, deg in in_degree.items() if deg == 0]
        visited_count = 0

        while queue:
            curr = queue.pop(0)
            visited_count += 1
            for neighbor in adj.get(curr, []):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if visited_count < len(seen_ids):
            errors.append(
                f"Cycle detected in stage dependencies for pipeline '{pipeline_def.pipeline_id}'"
            )

        # 4. Tool Registry presence
        if self.tool_registry:
            for s in pipeline_def.stages:
                meta = self.tool_registry.get_metadata(s.tool_id)
                if not meta:
                    warnings.append(
                        f"Stage '{s.stage_id}' references tool '{s.tool_id}' not found in registry"
                    )

        # 5. Input satisfiability analysis
        available_keys = set(pipeline_def.required_inputs)
        for s in pipeline_def.stages:
            for req in s.required_inputs:
                if req not in available_keys and not s.optional:
                    warnings.append(
                        f"Stage '{s.stage_id}' input '{req}' may not be populated upstream"
                    )
            available_keys.update(s.output_keys)

        valid = len(errors) == 0

        if not valid and raise_on_error:
            raise PipelineValidationError(
                f"Pipeline validation failed for '{pipeline_def.pipeline_id}': {errors}",
                details={"errors": errors, "warnings": warnings},
            )

        return {
            "valid": valid,
            "pipeline_id": pipeline_def.pipeline_id,
            "stage_count": len(pipeline_def.stages),
            "errors": errors,
            "warnings": warnings,
        }
