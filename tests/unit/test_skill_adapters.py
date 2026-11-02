"""Unit Tests for Capability Execution Adapters (Milestone 2F.2).

Verifies execution adapters for:
- ToolStepAdapter (PermissionBroker governance, denials, approvals, execution failure)
- PipelineStepAdapter (factory lookup, execution lifecycle, context snapshot)
- RecipeStepAdapter (recipe parameter merging, delegation to pipeline)
- ModelStepAdapter (ModelGateway integration, prompt template binding, error propagation)
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionDecision,
    PermissionExecutionResult,
)
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.document_intelligence.pipeline.models import PipelineStatus
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.pipeline_factory import PipelineFactory
from docagent.document_intelligence.recipes.models import TaskRecipe
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelResponse
from docagent.skills.adapters import (
    ModelStepAdapter,
    PipelineStepAdapter,
    RecipeStepAdapter,
    ToolStepAdapter,
)
from docagent.skills.exceptions import (
    SkillExecutionError,
    SkillSecurityViolationError,
)
from docagent.skills.models import SkillStep


class TestToolStepAdapter:
    """Test suite for ToolStepAdapter with PermissionBroker governance."""

    def test_can_handle(self) -> None:
        mock_broker = MagicMock(spec=PermissionBroker)
        adapter = ToolStepAdapter(broker=mock_broker)

        desc_tool = CapabilityDescriptor(
            capability_id="tool_1",
            category=CapabilityCategory.DOCUMENT_TOOL,
            name="Tool 1",
            description="desc",
        )
        desc_other = CapabilityDescriptor(
            capability_id="pipeline_1",
            category=CapabilityCategory.DOCUMENT_PIPELINE,
            name="Pipeline 1",
            description="desc",
        )

        assert adapter.can_handle("tool_1", desc_tool) is True
        assert adapter.can_handle("pipeline_1", desc_other) is False

    def test_execute_step_denial_raises_security_violation(self) -> None:
        mock_broker = MagicMock(spec=PermissionBroker)
        mock_broker.evaluate_and_execute.return_value = PermissionExecutionResult(
            decision=PermissionDecision.DENY,
            executed=False,
            reason_code="DENIED_BY_POLICY",
            explanation="Prohibited by safety policy",
        )

        adapter = ToolStepAdapter(broker=mock_broker)
        step = SkillStep(step_id="step1", capability_id="delete_all")

        with pytest.raises(SkillSecurityViolationError, match="denied by PermissionBroker"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_execute_step_require_approval_raises_security_violation(self) -> None:
        mock_broker = MagicMock(spec=PermissionBroker)
        mock_broker.evaluate_and_execute.return_value = PermissionExecutionResult(
            decision=PermissionDecision.REQUIRE_APPROVAL,
            executed=False,
            reason_code="APPROVAL_REQUIRED",
            explanation="Requires human approval",
        )

        adapter = ToolStepAdapter(broker=mock_broker)
        step = SkillStep(step_id="step1", capability_id="consequential_tool")

        with pytest.raises(SkillSecurityViolationError, match="requires explicit human approval"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_execute_step_failed_execution_raises_skill_error(self) -> None:
        mock_broker = MagicMock(spec=PermissionBroker)
        mock_broker.evaluate_and_execute.return_value = PermissionExecutionResult(
            decision=PermissionDecision.ALLOW,
            executed=False,
            reason_code="EXEC_ERROR",
            explanation="Execution failed",
            error="Subprocess crashed with SIGSEGV",
        )

        adapter = ToolStepAdapter(broker=mock_broker)
        step = SkillStep(step_id="step1", capability_id="crasher_tool")

        with pytest.raises(SkillExecutionError, match="Tool 'crasher_tool' execution failed"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_execute_step_success(self) -> None:
        mock_broker = MagicMock(spec=PermissionBroker)
        mock_broker.evaluate_and_execute.return_value = PermissionExecutionResult(
            decision=PermissionDecision.ALLOW,
            executed=True,
            reason_code="ALLOWED",
            explanation="Policy check passed",
            output={"result": "data_extracted"},
        )

        adapter = ToolStepAdapter(broker=mock_broker)
        step = SkillStep(step_id="step1", capability_id="good_tool")

        out = adapter.execute_step(step, {"key": "val"}, "task_1", "exec_1")
        assert out == {"result": "data_extracted"}


class TestPipelineStepAdapter:
    """Test suite for PipelineStepAdapter."""

    def test_can_handle(self) -> None:
        mock_factory = MagicMock(spec=PipelineFactory)
        adapter = PipelineStepAdapter(pipeline_factory=mock_factory)

        desc_pipe = CapabilityDescriptor(
            capability_id="pipeline_1",
            category=CapabilityCategory.DOCUMENT_PIPELINE,
            name="Pipe 1",
            description="desc",
        )
        assert adapter.can_handle("pipeline_1", desc_pipe) is True

    def test_pipeline_not_found_raises_error(self) -> None:
        mock_factory = MagicMock(spec=PipelineFactory)
        mock_factory.get_pipeline.return_value = None

        adapter = PipelineStepAdapter(pipeline_factory=mock_factory)
        step = SkillStep(step_id="p1", capability_id="missing_pipeline")

        with pytest.raises(SkillExecutionError, match="not found in PipelineFactory"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_pipeline_execution_failure_raises_error(self) -> None:
        mock_factory = MagicMock(spec=PipelineFactory)
        mock_def = MagicMock()
        mock_factory.get_pipeline.return_value = mock_def

        adapter = PipelineStepAdapter(pipeline_factory=mock_factory)
        step = SkillStep(step_id="p1", capability_id="failing_pipeline")

        # Mock DocumentIntelligencePipeline inside execution
        exec_mock = MagicMock()
        exec_mock.status = PipelineStatus.FAILED
        exec_mock.errors = ["OCR stage failed"]

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                "docagent.skills.adapters.DocumentIntelligencePipeline.execute",
                lambda self, ctx: exec_mock,
            )
            with pytest.raises(SkillExecutionError, match="Pipeline 'failing_pipeline' failed"):
                adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_pipeline_execution_success(self) -> None:
        mock_factory = MagicMock(spec=PipelineFactory)
        mock_def = MagicMock()
        mock_factory.get_pipeline.return_value = mock_def

        adapter = PipelineStepAdapter(pipeline_factory=mock_factory)
        step = SkillStep(step_id="p1", capability_id="successful_pipeline")

        exec_mock = MagicMock()
        exec_mock.status = PipelineStatus.COMPLETED
        exec_mock.errors = []

        def mock_exec(self: Any, ctx: PipelineContext) -> Any:
            ctx.set("extracted_cdo", {"id": "cdo_123"})
            return exec_mock

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                "docagent.skills.adapters.DocumentIntelligencePipeline.execute",
                mock_exec,
            )
            res = adapter.execute_step(step, {"doc_path": "a.pdf"}, "task_1", "exec_1")
            assert res.get("extracted_cdo") == {"id": "cdo_123"}


class TestRecipeStepAdapter:
    """Test suite for RecipeStepAdapter."""

    def test_can_handle(self) -> None:
        mock_recipes = MagicMock(spec=RecipeRegistry)
        mock_pipe_adapter = MagicMock(spec=PipelineStepAdapter)
        adapter = RecipeStepAdapter(
            recipe_registry=mock_recipes, pipeline_adapter=mock_pipe_adapter
        )

        desc_recipe = CapabilityDescriptor(
            capability_id="recipe_1",
            category=CapabilityCategory.TASK_RECIPE,
            name="Recipe 1",
            description="desc",
        )
        assert adapter.can_handle("recipe_1", desc_recipe) is True

    def test_recipe_not_found_raises_error(self) -> None:
        mock_recipes = MagicMock(spec=RecipeRegistry)
        mock_recipes.get_recipe.return_value = None
        mock_pipe_adapter = MagicMock(spec=PipelineStepAdapter)

        adapter = RecipeStepAdapter(
            recipe_registry=mock_recipes, pipeline_adapter=mock_pipe_adapter
        )
        step = SkillStep(step_id="r1", capability_id="missing_recipe")

        with pytest.raises(SkillExecutionError, match="not found in RecipeRegistry"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_recipe_execution_delegates_to_pipeline(self) -> None:
        mock_recipes = MagicMock(spec=RecipeRegistry)
        recipe = TaskRecipe(
            recipe_id="extract_tables_recipe",
            name="Extract Tables Recipe",
            description="Recipe desc",
            user_intent="extract_tables",
            pipeline_id="target_pipeline_id",
            default_parameters={"threshold": 0.8, "mode": "fast"},
            required_inputs=["doc_path"],
        )
        mock_recipes.get_recipe.return_value = recipe

        mock_pipe_adapter = MagicMock(spec=PipelineStepAdapter)
        mock_pipe_adapter.execute_step.return_value = {"tables": [1, 2, 3]}

        adapter = RecipeStepAdapter(
            recipe_registry=mock_recipes, pipeline_adapter=mock_pipe_adapter
        )
        step = SkillStep(step_id="r1", capability_id="extract_tables_recipe")

        out = adapter.execute_step(
            step, {"doc_path": "test.pdf", "mode": "thorough"}, "task_1", "exec_1"
        )
        assert out == {"tables": [1, 2, 3]}

        # Verify delegated parameters merged defaults
        mock_pipe_adapter.execute_step.assert_called_once()
        call_args = mock_pipe_adapter.execute_step.call_args
        passed_params = call_args[0][1]
        assert passed_params["threshold"] == 0.8
        assert passed_params["mode"] == "thorough"
        assert passed_params["doc_path"] == "test.pdf"


class TestModelStepAdapter:
    """Test suite for ModelStepAdapter."""

    def test_can_handle(self) -> None:
        mock_gateway = MagicMock(spec=ModelGateway)
        adapter = ModelStepAdapter(model_gateway=mock_gateway)

        desc_model = CapabilityDescriptor(
            capability_id="model:reasoning",
            category=CapabilityCategory.MODEL,
            name="Model",
            description="desc",
        )
        assert adapter.can_handle("model:reasoning", desc_model) is True
        assert adapter.can_handle("model:custom", None) is True
        assert adapter.can_handle("other_cap", None) is False

    def test_model_step_missing_prompt_raises_error(self) -> None:
        mock_gateway = MagicMock(spec=ModelGateway)
        adapter = ModelStepAdapter(model_gateway=mock_gateway)
        step = SkillStep(step_id="m1", capability_id="model:reasoning")

        with pytest.raises(SkillExecutionError, match="requires a 'prompt' parameter"):
            adapter.execute_step(step, {}, "task_1", "exec_1")

    def test_model_step_failure_raises_skill_error(self) -> None:
        mock_gateway = MagicMock(spec=ModelGateway)
        mock_gateway.generate.side_effect = RuntimeError("Ollama connection refused")

        adapter = ModelStepAdapter(model_gateway=mock_gateway)
        step = SkillStep(step_id="m1", capability_id="model:reasoning")

        with pytest.raises(SkillExecutionError, match="Model execution failed"):
            adapter.execute_step(step, {"prompt": "Analyze"}, "task_1", "exec_1")

    def test_model_step_success(self) -> None:
        mock_gateway = MagicMock(spec=ModelGateway)
        mock_gateway.generate.return_value = ModelResponse(
            request_id="req_1",
            content="Analysis completed.",
            model_id="mock_llama",
            provider="ollama",
        )

        adapter = ModelStepAdapter(model_gateway=mock_gateway)
        step = SkillStep(step_id="m1", capability_id="model:reasoning")

        out = adapter.execute_step(step, {"prompt": "Analyze"}, "task_1", "exec_1")
        assert out["content"] == "Analysis completed."
        assert out["model_id"] == "mock_llama"
