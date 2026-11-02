"""Unified Capability Catalog for DocAgent (Milestone 2F.1).

Central metadata and discovery layer reflecting tools, pipelines, task recipes, and models.
Maintains strict architectural separation: discovery only, zero capability execution.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.adapters.model_adapter import ModelCapabilityAdapter
from docagent.capabilities.adapters.pipeline_adapter import PipelineCapabilityAdapter
from docagent.capabilities.adapters.recipe_adapter import RecipeCapabilityAdapter
from docagent.capabilities.adapters.tool_adapter import ToolCapabilityAdapter
from docagent.capabilities.discovery import ProgressiveDiscoveryEngine
from docagent.capabilities.exceptions import (
    CapabilityNotFoundError,
    CapabilityValidationError,
    DuplicateCapabilityError,
)
from docagent.capabilities.models import (
    CapabilityCandidate,
    CapabilityCategory,
    CapabilityDescriptor,
    CapabilityQuery,
    ParameterBindingResult,
)
from docagent.document_intelligence.pipeline.pipeline_factory import PipelineFactory
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class CapabilityCatalog:
    """Unified catalog managing capability registration, reflection, and progressive discovery."""

    def __init__(self, auto_load_builtins: bool = True) -> None:
        self._descriptors: dict[str, CapabilityDescriptor] = {}
        self._builtin_ids: set[str] = set()
        self._discovery_engine = ProgressiveDiscoveryEngine(self)

        if auto_load_builtins:
            self.load_all_builtins()

    def register_descriptor(
        self,
        descriptor: CapabilityDescriptor,
        overwrite: bool = False,
    ) -> None:
        """Register a CapabilityDescriptor in the catalog."""
        cid = descriptor.capability_id
        if cid in self._descriptors and not overwrite:
            raise DuplicateCapabilityError(cid)

        # Defensive deep copy guarantees catalog-owned metadata isolation
        self._descriptors[cid] = descriptor.model_copy(deep=True)
        logger.debug(
            "Registered capability '%s' (category: %s, v%s)",
            cid,
            descriptor.category.value,
            descriptor.version,
        )

    def get_descriptor(self, capability_id: str) -> CapabilityDescriptor | None:
        """Retrieve capability descriptor by ID, returning an isolated deep copy or None."""
        desc = self._descriptors.get(capability_id)
        return desc.model_copy(deep=True) if desc is not None else None

    def get_descriptor_or_raise(self, capability_id: str) -> CapabilityDescriptor:
        """Retrieve capability descriptor by ID, raising CapabilityNotFoundError if not found."""
        desc = self.get_descriptor(capability_id)
        if desc is None:
            raise CapabilityNotFoundError(capability_id, available=self.list_ids())
        return desc

    def has_capability(self, capability_id: str) -> bool:
        """Check if capability is registered in catalog."""
        return capability_id in self._descriptors

    def list_descriptors(
        self,
        category: CapabilityCategory | str | None = None,
    ) -> list[CapabilityDescriptor]:
        """List all registered capability descriptors, returning isolated deep copies."""
        if category is None:
            return [d.model_copy(deep=True) for d in self._descriptors.values()]

        cat_val = category.value if hasattr(category, "value") else str(category).lower()
        return [
            d.model_copy(deep=True)
            for d in self._descriptors.values()
            if d.category.value.lower() == cat_val
        ]

    def list_ids(self) -> list[str]:
        """List all registered capability identifiers in sorted order."""
        return sorted(self._descriptors.keys())

    def count(self, category: CapabilityCategory | str | None = None) -> int:
        """Return the count of registered capabilities, optionally filtered by category."""
        return len(self.list_descriptors(category))

    def clear(self) -> None:
        """Clear all registered descriptors and built-in tracking."""
        self._descriptors.clear()
        self._builtin_ids.clear()

    def is_builtin(self, capability_id: str) -> bool:
        """Check whether a capability is a protected built-in component."""
        return capability_id in self._builtin_ids

    # -------------------------------------------------------------------------
    # Subsystem Reflection & Builtin Loaders
    # -------------------------------------------------------------------------

    def load_tools(self, registry: ToolRegistry | None = None) -> int:
        """Load document intelligence tools via ToolCapabilityAdapter."""
        adapter = ToolCapabilityAdapter(registry=registry)
        count = 0
        for desc in adapter.build_descriptors():
            self.register_descriptor(desc, overwrite=True)
            self._builtin_ids.add(desc.capability_id)
            count += 1
        logger.info("Loaded %d tool capabilities into catalog", count)
        return count

    def load_pipelines(self, factory: PipelineFactory | None = None) -> int:
        """Load document intelligence pipelines via PipelineCapabilityAdapter."""
        adapter = PipelineCapabilityAdapter(factory=factory)
        count = 0
        for desc in adapter.build_descriptors():
            self.register_descriptor(desc, overwrite=True)
            self._builtin_ids.add(desc.capability_id)
            count += 1
        logger.info("Loaded %d pipeline capabilities into catalog", count)
        return count

    def load_recipes(self, registry: RecipeRegistry | None = None) -> int:
        """Load task recipes via RecipeCapabilityAdapter."""
        adapter = RecipeCapabilityAdapter(registry=registry)
        count = 0
        for desc in adapter.build_descriptors():
            self.register_descriptor(desc, overwrite=True)
            self._builtin_ids.add(desc.capability_id)
            count += 1
        logger.info("Loaded %d recipe capabilities into catalog", count)
        return count

    def load_models(self, registry: CapabilityRegistry | None = None) -> int:
        """Load model capabilities via ModelCapabilityAdapter (read-only references)."""
        adapter = ModelCapabilityAdapter(registry=registry)
        count = 0
        for desc in adapter.build_descriptors():
            self.register_descriptor(desc, overwrite=True)
            self._builtin_ids.add(desc.capability_id)
            count += 1
        logger.info("Loaded %d model capability references into catalog", count)
        return count

    def load_skills(self, registry: Any | None = None) -> int:
        """Load declarative skills via SkillCapabilityAdapter (read-only discovery)."""
        from docagent.skills.catalog_adapter import SkillCapabilityAdapter
        from docagent.skills.registry import SkillRegistry

        reg = registry or SkillRegistry(catalog=self, auto_load=True)
        adapter = SkillCapabilityAdapter(registry=reg)
        count = 0
        for desc in adapter.build_descriptors():
            self.register_descriptor(desc, overwrite=True)
            self._builtin_ids.add(desc.capability_id)
            count += 1
        logger.info("Loaded %d skill capability references into catalog", count)
        return count

    def load_all_builtins(self) -> dict[str, int]:
        """Reflect and load all tools, pipelines, recipes, and model references."""
        return {
            "tools": self.load_tools(),
            "pipelines": self.load_pipelines(),
            "recipes": self.load_recipes(),
            "models": self.load_models(),
        }

    def load_from_yaml(self, path: Path | str) -> int:
        """Load external capability descriptors from a YAML file with strict security controls."""
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Capability configuration file not found: {p}")

        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if not isinstance(data, dict):
            raise CapabilityValidationError(f"Invalid YAML content in {p}: root must be a mapping")

        capabilities_list = data.get("capabilities", [])
        if isinstance(capabilities_list, dict):
            capabilities_list = list(capabilities_list.values())

        if not isinstance(capabilities_list, list):
            raise CapabilityValidationError(
                f"Invalid YAML content in {p}: 'capabilities' must be a list or mapping"
            )

        seen_ids: set[str] = set()
        count = 0
        for cap_entry in capabilities_list:
            if not isinstance(cap_entry, dict):
                raise CapabilityValidationError(f"Malformed entry in {p}: expected dictionary")

            try:
                desc = CapabilityDescriptor.model_validate(cap_entry)
            except Exception as e:
                raise CapabilityValidationError(f"Malformed descriptor in {p}: {e}") from e

            cid = desc.capability_id

            # 1. Reject duplicate capability IDs defined within the same YAML file
            if cid in seen_ids:
                raise DuplicateCapabilityError(
                    f"Duplicate capability ID '{cid}' defined in YAML file {p}"
                )
            seen_ids.add(cid)

            # 2. Prevent custom YAML from overwriting protected built-in capabilities
            if cid in self._builtin_ids:
                raise CapabilityValidationError(
                    f"Security violation: custom YAML in {p} cannot overwrite "
                    f"protected built-in capability '{cid}'"
                )

            # 3. Disallow Level 3 privilege declaration in custom declarative YAML
            if desc.autonomy_level == AutonomyLevel.LEVEL_3:
                raise CapabilityValidationError(
                    f"Security violation: custom capability '{cid}' in {p} cannot declare "
                    f"Autonomy Level 3 (disabled in POC and prohibited from custom elevation)"
                )

            # 4. Register with overwrite=False
            self.register_descriptor(desc, overwrite=False)
            count += 1

        return count

    # -------------------------------------------------------------------------
    # Progressive Discovery API (Stages A, B, C)
    # -------------------------------------------------------------------------

    def discover(self, query: CapabilityQuery) -> list[CapabilityCandidate]:
        """Stage A: Coarse candidate discovery based on objective, domain, and operations."""
        return self._discovery_engine.stage_a_discover_candidates(query)

    def resolve_schemas(self, candidate_ids: list[str]) -> dict[str, CapabilityDescriptor]:
        """Stage B: Resolve full capability descriptors and JSON schemas for selected candidates."""
        return self._discovery_engine.stage_b_resolve_schemas(candidate_ids)

    def resolve_schema(self, capability_id: str) -> CapabilityDescriptor:
        """Stage B (Single): Retrieve full descriptor and JSON schemas for one capability."""
        return self.get_descriptor_or_raise(capability_id)

    def bind_parameters(
        self,
        capability_id: str,
        proposed_parameters: dict[str, Any],
        strict_unknown: bool = False,
        strict_unsupported: bool = False,
    ) -> ParameterBindingResult:
        """Stage C: Validate proposed parameters against the capability's input schema."""
        return self._discovery_engine.stage_c_bind_parameters(
            capability_id,
            proposed_parameters,
            strict_unknown=strict_unknown,
            strict_unsupported=strict_unsupported,
        )

    # -------------------------------------------------------------------------
    # Governance & Execution Readiness Verification
    # -------------------------------------------------------------------------

    def verify_execution_readiness(
        self,
        capability_id: str,
        task_context: dict[str, Any] | None = None,
        max_autonomy_level: AutonomyLevel = AutonomyLevel.LEVEL_2,
    ) -> tuple[bool, list[str]]:
        """Verify whether a capability is ready for execution under governance rules.

        Note: This is a metadata pre-check. It does NOT bypass the PermissionBroker,
        which remains the sole authority for evaluating and dispatching tool executions.
        """
        issues: list[str] = []
        desc = self.get_descriptor(capability_id)

        if not desc:
            return False, [f"Capability '{capability_id}' not found in catalog"]

        if not desc.enabled:
            issues.append(f"Capability '{capability_id}' is currently disabled")

        if desc.autonomy_level.value > max_autonomy_level.value:
            issues.append(
                f"Capability autonomy level {desc.autonomy_level.name} exceeds "
                f"permitted maximum {max_autonomy_level.name}"
            )

        if desc.autonomy_level == AutonomyLevel.LEVEL_3:
            issues.append(
                "Level 3 actions require explicit human approval and are disabled in initial POC"
            )

        # Check declared prerequisites against provided task context
        if task_context and desc.prerequisites:
            for prereq in desc.prerequisites:
                if prereq not in task_context and not task_context.get(prereq):
                    issues.append(f"Prerequisite '{prereq}' not satisfied in task context")

        is_ready = len(issues) == 0
        return is_ready, issues
