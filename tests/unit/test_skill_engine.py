"""Unit Tests for Declarative SkillEngine (Milestone 2F.2)."""

from __future__ import annotations

from typing import Any

import pytest

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.capabilities.models import CapabilityDescriptor
from docagent.skills.adapters import BaseStepAdapter
from docagent.skills.engine import SkillEngine
from docagent.skills.exceptions import (
    SkillExecutionError,
    SkillValidationError,
)
from docagent.skills.models import (
    SkillDefinition,
    SkillExecutionStatus,
    SkillInputDefinition,
    SkillOutputDefinition,
    SkillStep,
    StepExecutionStatus,
)
from docagent.skills.registry import SkillRegistry


class MockStepAdapter(BaseStepAdapter):
    """Configurable mock adapter for testing step execution, failures, and retries."""

    def __init__(self) -> None:
        self.invocations: list[tuple[str, dict[str, Any]]] = []
        self.outputs: dict[str, dict[str, Any]] = {}
        self.fail_steps: dict[str, int] = {}  # step_id -> failure count before success

    def can_handle(self, capability_id: str, descriptor: CapabilityDescriptor | None) -> bool:
        return True

    def execute_step(
        self,
        step: SkillStep,
        resolved_parameters: dict[str, Any],
        task_id: str,
        execution_id: str,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        self.invocations.append((step.step_id, resolved_parameters))

        if step.step_id in self.fail_steps and self.fail_steps[step.step_id] > 0:
            self.fail_steps[step.step_id] -= 1
            raise RuntimeError(f"Simulated transient error in {step.step_id}")

        return self.outputs.get(
            step.step_id,
            {"status": "ok", f"{step.step_id}_result": "success"},
        )


class TestSkillEngine:
    """Test suite for SkillEngine input validation, dry_run, execution, and failure recovery."""

    @pytest.fixture
    def catalog(self) -> CapabilityCatalog:
        return CapabilityCatalog(auto_load_builtins=True)

    @pytest.fixture
    def registry(self, catalog: CapabilityCatalog) -> SkillRegistry:
        return SkillRegistry(catalog=catalog, auto_load=False)

    @pytest.fixture
    def mock_adapter(self) -> MockStepAdapter:
        return MockStepAdapter()

    @pytest.fixture
    def engine(
        self,
        registry: SkillRegistry,
        catalog: CapabilityCatalog,
        mock_adapter: MockStepAdapter,
    ) -> SkillEngine:
        eng = SkillEngine(skill_registry=registry, capability_catalog=catalog)
        eng.register_adapter(mock_adapter)
        return eng

    def test_input_validation_and_defaults(self, engine: SkillEngine) -> None:
        """Verify input validation handles required, optional, default, and enum constraints."""
        skill = SkillDefinition(
            skill_id="input_test_skill",
            name="Input Test",
            version="1.0.0",
            description="Desc",
            inputs={
                "mandatory_str": SkillInputDefinition(type="string", required=True),
                "optional_int": SkillInputDefinition(type="integer", required=False, default=42),
                "enum_choice": SkillInputDefinition(
                    type="string", required=False, default="a", enum=("a", "b")
                ),
            },
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )

        # Missing required raises
        with pytest.raises(SkillValidationError, match="Missing required skill input"):
            engine.validate_inputs(skill, {})

        # Type mismatch raises
        with pytest.raises(SkillValidationError, match="invalid type"):
            engine.validate_inputs(skill, {"mandatory_str": 12345})

        # Enum mismatch raises
        with pytest.raises(SkillValidationError, match="not in permitted enum"):
            engine.validate_inputs(
                skill, {"mandatory_str": "valid", "enum_choice": "invalid_choice"}
            )

        # Successful validation with applied defaults
        validated = engine.validate_inputs(skill, {"mandatory_str": "hello"})
        assert validated["mandatory_str"] == "hello"
        assert validated["optional_int"] == 42
        assert validated["enum_choice"] == "a"

    def test_dry_run_produces_complete_plan_without_execution(
        self,
        engine: SkillEngine,
        registry: SkillRegistry,
        mock_adapter: MockStepAdapter,
    ) -> None:
        """Verify dry_run produces a comprehensive execution plan with zero side effects."""
        skill = SkillDefinition(
            skill_id="dry_run_demo",
            name="Dry Run Demo",
            version="1.0.0",
            description="Desc",
            autonomy_level=AutonomyLevel.LEVEL_1,
            inputs={
                "document_path": SkillInputDefinition(type="string", required=True),
                "format": SkillInputDefinition(type="string", required=False, default="json"),
            },
            steps=(
                SkillStep(
                    step_id="ingest",
                    capability_id="ingest_document",
                    parameters={"source_path": "${inputs.document_path}"},
                ),
                SkillStep(
                    step_id="classify",
                    capability_id="classify_document",
                    depends_on=("ingest",),
                    parameters={"file_path": "${inputs.document_path}"},
                ),
                SkillStep(
                    step_id="export",
                    capability_id="export_report",
                    depends_on=("classify",),
                    parameters={
                        "format": "${inputs.format}",
                        "output_path": "data/artifacts/test.json",
                    },
                ),
            ),
        )
        registry.register_skill(skill)

        plan = engine.dry_run("dry_run_demo", {"document_path": "data/test.pdf"})

        # Verify no execution occurred
        assert len(mock_adapter.invocations) == 0

        # Plan inspection
        assert plan.skill_id == "dry_run_demo"
        assert plan.ordered_step_ids == ("ingest", "classify", "export")
        assert "ingest_document" in plan.required_capabilities
        assert "classify_document" in plan.required_capabilities
        assert "export_report" in plan.required_capabilities
        assert plan.potential_approval_required is False
        assert len(plan.errors) == 0
        assert plan.bound_parameters["ingest"]["source_path"] == "data/test.pdf"

    def test_end_to_end_skill_execution_success(
        self,
        engine: SkillEngine,
        registry: SkillRegistry,
        mock_adapter: MockStepAdapter,
    ) -> None:
        """Verify successful multi-step execution with parameter passing and exported outputs."""
        skill = SkillDefinition(
            skill_id="e2e_mock_pipeline",
            name="E2E Mock",
            version="1.0.0",
            description="Desc",
            inputs={"doc_path": SkillInputDefinition(type="string", required=True)},
            steps=(
                SkillStep(
                    step_id="ingest",
                    capability_id="ingest_document",
                    parameters={"source_path": "${inputs.doc_path}"},
                ),
                SkillStep(
                    step_id="classify",
                    capability_id="classify_document",
                    depends_on=("ingest",),
                    parameters={"file_path": "${steps.ingest.output.canonical_path}"},
                ),
            ),
            outputs={
                "final_doc_id": SkillOutputDefinition(source="${steps.ingest.output.document_id}"),
                "classified_type": SkillOutputDefinition(
                    source="${steps.classify.output.doc_type}"
                ),
            },
        )
        registry.register_skill(skill)

        # Set mock outputs
        mock_adapter.outputs["ingest"] = {
            "document_id": "doc_abc123",
            "canonical_path": "data/artifacts/cdo.json",
        }
        mock_adapter.outputs["classify"] = {"doc_type": "annual_report", "confidence": 0.98}

        res = engine.execute_skill("e2e_mock_pipeline", {"doc_path": "sample.pdf"})

        assert res.status == SkillExecutionStatus.COMPLETED
        assert len(res.step_results) == 2
        assert res.step_results["ingest"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["classify"].status == StepExecutionStatus.COMPLETED

        # Verify exported outputs
        assert res.outputs["final_doc_id"] == "doc_abc123"
        assert res.outputs["classified_type"] == "annual_report"

        # Verify invocation parameters
        assert mock_adapter.invocations[0] == ("ingest", {"source_path": "sample.pdf"})
        assert mock_adapter.invocations[1] == (
            "classify",
            {"file_path": "data/artifacts/cdo.json"},
        )

    def test_mandatory_step_failure_halts_downstream_steps(
        self,
        engine: SkillEngine,
        registry: SkillRegistry,
        mock_adapter: MockStepAdapter,
    ) -> None:
        """Verify failure of mandatory step stops execution and skips downstream steps."""
        skill = SkillDefinition(
            skill_id="failure_chain",
            name="Failure Chain",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="step2",
                    capability_id="classify_document",
                    depends_on=("step1",),
                    parameters={"file_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="step3",
                    capability_id="export_report",
                    depends_on=("step2",),
                    parameters={"format": "json", "output_path": "data/artifacts/out.json"},
                ),
            ),
        )
        registry.register_skill(skill)

        # Force step1 to fail
        mock_adapter.fail_steps["step1"] = 1

        res = engine.execute_skill("failure_chain", {})

        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["step1"].status == StepExecutionStatus.FAILED
        assert res.step_results["step2"].status == StepExecutionStatus.SKIPPED
        assert res.step_results["step3"].status == StepExecutionStatus.SKIPPED

        # Only step1 was attempted
        assert len(mock_adapter.invocations) == 1

    def test_optional_step_failure_allows_partial_completion(
        self,
        engine: SkillEngine,
        registry: SkillRegistry,
        mock_adapter: MockStepAdapter,
    ) -> None:
        """Verify optional step failure yields PARTIALLY_COMPLETED without blocking downstream."""
        skill = SkillDefinition(
            skill_id="optional_step_skill",
            name="Optional Step Skill",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="mandatory1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="optional_inspect",
                    capability_id="inspect_pdf",
                    depends_on=("mandatory1",),
                    optional=True,
                    parameters={"pdf_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="mandatory2",
                    capability_id="export_report",
                    depends_on=("mandatory1",),  # Depends only on mandatory1
                    parameters={"format": "json", "output_path": "data/artifacts/out.json"},
                ),
            ),
        )
        registry.register_skill(skill)

        # Force optional_inspect to fail
        mock_adapter.fail_steps["optional_inspect"] = 1

        res = engine.execute_skill("optional_step_skill", {})

        assert res.status == SkillExecutionStatus.PARTIALLY_COMPLETED
        assert res.step_results["mandatory1"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["optional_inspect"].status == StepExecutionStatus.FAILED
        assert res.step_results["mandatory2"].status == StepExecutionStatus.COMPLETED

    def test_step_retries_on_transient_failure(
        self,
        engine: SkillEngine,
        registry: SkillRegistry,
        mock_adapter: MockStepAdapter,
    ) -> None:
        """Verify step with max_retries retries upon transient error and succeeds."""
        skill = SkillDefinition(
            skill_id="retry_skill",
            name="Retry Skill",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="flaky_step",
                    capability_id="classify_document",
                    max_retries=2,
                    parameters={"file_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)

        # Fail once, then succeed on retry attempt 1
        mock_adapter.fail_steps["flaky_step"] = 1

        res = engine.execute_skill("retry_skill", {})

        assert res.status == SkillExecutionStatus.COMPLETED
        assert res.step_results["flaky_step"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["flaky_step"].retry_count == 1
        assert len(mock_adapter.invocations) == 2

    def test_disabled_skill_rejected_at_execution(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Verify executing a disabled skill raises SkillExecutionError."""
        skill = SkillDefinition(
            skill_id="disabled_skill",
            name="Disabled",
            version="1.0.0",
            description="Desc",
            enabled=False,
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)

        with pytest.raises(SkillExecutionError, match="disabled"):
            engine.execute_skill("disabled_skill", {})

    def test_dependency_failure_propagation(
        self, engine: SkillEngine, registry: SkillRegistry, mock_adapter: MockStepAdapter
    ) -> None:
        """Verify downstream steps are skipped when an upstream dependency fails."""
        skill = SkillDefinition(
            skill_id="dep_fail_skill",
            name="Dep Fail",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step_a",
                    capability_id="ingest_document",
                    optional=True,
                    parameters={"source_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="step_b",
                    capability_id="classify_document",
                    depends_on=("step_a",),
                    parameters={"file_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)
        mock_adapter.fail_steps["step_a"] = 10  # always fail step_a

        res = engine.execute_skill("dep_fail_skill", {})
        assert res.step_results["step_a"].status == StepExecutionStatus.FAILED
        assert res.step_results["step_b"].status == StepExecutionStatus.SKIPPED
        assert "did not complete" in (res.step_results["step_b"].error or "")

    def test_parameter_binding_failure_halts_step(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Verify runtime parameter binding failure transitions step to FAILED."""
        skill = SkillDefinition(
            skill_id="bad_binding_skill",
            name="Bad Binding",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step_1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
                SkillStep(
                    step_id="step_2",
                    capability_id="classify_document",
                    depends_on=("step_1",),
                    parameters={"file_path": "${steps.step_1.output.nonexistent_field}"},
                ),
            ),
        )
        registry.register_skill(skill)

        res = engine.execute_skill("bad_binding_skill", {})
        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["step_1"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["step_2"].status == StepExecutionStatus.FAILED
        assert "Parameter binding failed" in (res.step_results["step_2"].error or "")

    def test_missing_adapter_fails_step(
        self, registry: SkillRegistry, catalog: CapabilityCatalog
    ) -> None:
        """Verify step fails if no adapter can handle the capability."""
        from docagent.capabilities.models import CapabilityCategory

        catalog.register_descriptor(
            CapabilityDescriptor(
                capability_id="custom_unhandled_cap",
                category=CapabilityCategory.DOCUMENT_TOOL,
                name="Custom Cap",
                description="desc",
            )
        )
        bare_engine = SkillEngine(skill_registry=registry, capability_catalog=catalog)
        skill = SkillDefinition(
            skill_id="no_adapter_skill",
            name="No Adapter",
            version="1.0.0",
            description="Desc",
            steps=(SkillStep(step_id="step_unknown", capability_id="custom_unhandled_cap"),),
        )
        registry.register_skill(skill)

        res = bare_engine.execute_skill("no_adapter_skill", {})
        assert res.status == SkillExecutionStatus.FAILED
        assert "No execution adapter available" in (res.step_results["step_unknown"].error or "")
