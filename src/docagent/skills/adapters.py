"""Typed Capability Execution Adapters for Skill Engine (Milestone 2F.2).

Coordinates execution of individual skill steps across registered document tools,
pipelines, task recipes, and model inference through authoritative governance interfaces.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
)
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.document_intelligence.pipeline.models import PipelineStatus
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.pipeline_factory import PipelineFactory
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.recipes.models import TaskRecipe
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelRequest
from docagent.skills.exceptions import (
    SkillExecutionError,
    SkillSecurityViolationError,
)
from docagent.skills.models import SkillStep
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger("docagent.skills.adapters")


class BaseStepAdapter(ABC):
    """Abstract contract for dispatching an executable skill step."""

    @abstractmethod
    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        """Check whether this adapter handles the target capability."""
        ...

    @abstractmethod
    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Execute step and return structured output dictionary."""
        ...


class ToolStepAdapter(BaseStepAdapter):
    """Executes registered document intelligence tools governed through PermissionBroker."""

    def __init__(
        self,
        broker: PermissionBroker,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self.broker = broker
        self.tool_registry = tool_registry

    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        if descriptor and descriptor.category == CapabilityCategory.DOCUMENT_TOOL:
            return True
        return bool(
            self.tool_registry and self.tool_registry.get_metadata(capability_id) is not None
        )

    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        req = PermissionCheckRequest(
            tool_id=step.capability_id,
            parameters=resolved_parameters,
            task_id=task_id,
            step_id=step.step_id,
            action_type="tool_invocation",
        )

        res = self.broker.evaluate_and_execute(req, deadline=deadline)

        if res.decision == PermissionDecision.DENY:
            raise SkillSecurityViolationError(
                f"Step '{step.step_id}' denied by PermissionBroker: {res.explanation} "
                f"(code={res.reason_code})"
            )
        if res.decision == PermissionDecision.REQUIRE_APPROVAL:
            raise SkillSecurityViolationError(
                f"Step '{step.step_id}' requires explicit human approval, which cannot "
                "be satisfied during autonomous skill execution."
            )

        if not res.executed:
            err_detail = res.error or "Execution not executed"
            raise SkillExecutionError(
                f"Tool '{step.capability_id}' execution failed: {err_detail}",
                step_id=step.step_id,
            )

        return res.output or {}


class PipelineStepAdapter(BaseStepAdapter):
    """Executes pre-configured DocumentIntelligencePipelines."""

    def __init__(
        self,
        pipeline_factory: PipelineFactory,
        stage_executor: StageExecutor | None = None,
        tool_execution_engine: ToolExecutionEngine | None = None,
    ) -> None:
        self.factory = pipeline_factory
        if stage_executor is not None:
            self.stage_executor = stage_executor
        else:
            engine = tool_execution_engine or ToolExecutionEngine(ToolRegistry())
            self.stage_executor = StageExecutor(execution_engine=engine)

    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        if descriptor and descriptor.category == CapabilityCategory.DOCUMENT_PIPELINE:
            return True
        return self.factory.get_pipeline(capability_id) is not None

    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        pipeline_def = self.factory.get_pipeline(step.capability_id)
        if pipeline_def is None:
            raise SkillExecutionError(
                f"Pipeline '{step.capability_id}' not found in PipelineFactory",
                step_id=step.step_id,
            )

        context = PipelineContext(
            task_id=task_id,
            execution_id=f"{execution_id}_{step.step_id}",
            initial_inputs=resolved_parameters,
        )

        pipeline = DocumentIntelligencePipeline(
            definition=pipeline_def,
            stage_executor=self.stage_executor,
        )

        pipeline_exec = pipeline.execute(context)
        if pipeline_exec.status != PipelineStatus.COMPLETED:
            err_str = (
                "; ".join(pipeline_exec.errors)
                if pipeline_exec.errors
                else f"status {pipeline_exec.status}"
            )
            raise SkillExecutionError(
                f"Pipeline '{step.capability_id}' failed: {err_str}",
                step_id=step.step_id,
            )

        # Return snapshot of context state data
        return dict(context.get_snapshot())


class RecipeStepAdapter(BaseStepAdapter):
    """Executes declarative task recipes via their underlying pipelines."""

    def __init__(
        self,
        recipe_registry: RecipeRegistry,
        pipeline_adapter: PipelineStepAdapter,
    ) -> None:
        self.recipe_registry = recipe_registry
        self.pipeline_adapter = pipeline_adapter

    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        if descriptor and descriptor.category == CapabilityCategory.TASK_RECIPE:
            return True
        return self.recipe_registry.get_recipe(capability_id) is not None

    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        recipe: TaskRecipe | None = self.recipe_registry.get_recipe(step.capability_id)
        if recipe is None:
            raise SkillExecutionError(
                f"Recipe '{step.capability_id}' not found in RecipeRegistry",
                step_id=step.step_id,
            )

        # Merge recipe defaults with caller parameters
        merged_params = dict(recipe.default_parameters)
        merged_params.update(resolved_parameters)

        # Delegate execution to underlying pipeline through PipelineStepAdapter
        proxy_step = step.model_copy(update={"capability_id": recipe.pipeline_id})
        return self.pipeline_adapter.execute_step(
            proxy_step,
            merged_params,
            task_id=task_id,
            execution_id=execution_id,
            deadline=deadline,
        )


class ModelStepAdapter(BaseStepAdapter):
    """Executes local LLM inferences through ModelGateway."""

    def __init__(self, model_gateway: ModelGateway) -> None:
        self.gateway = model_gateway

    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        if descriptor and descriptor.category == CapabilityCategory.MODEL:
            return True
        return capability_id.startswith("model:")

    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        cap_name = step.capability_id
        if cap_name.startswith("model:"):
            cap_name = cap_name[6:]

        prompt = resolved_parameters.get("prompt", "")
        if not prompt:
            raise SkillExecutionError(
                f"Model step '{step.step_id}' requires a 'prompt' parameter.",
                step_id=step.step_id,
            )

        req = ModelRequest(
            capability=cap_name,
            prompt=str(prompt),
            system_prompt=resolved_parameters.get("system_prompt"),
            temperature=float(resolved_parameters.get("temperature", 0.1)),
            max_tokens=resolved_parameters.get("max_tokens"),
            timeout_seconds=step.timeout_seconds,
        )

        try:
            resp = self.gateway.generate(req, task_id=task_id, correlation_id=execution_id)
        except Exception as exc:
            raise SkillExecutionError(
                f"Model execution failed for step '{step.step_id}': {exc}",
                step_id=step.step_id,
            ) from exc
        return {
            "content": resp.content,
            "model_id": resp.model_id,
            "provider": resp.provider,
            "structured_data": resp.structured_data,
        }
