"""
Unit Tests for Governed DAG Compiler and Validator (Phase 2A).
"""

from __future__ import annotations

import pytest

from docagent.workflows.compiler import (
    DAGCompiler,
    WorkflowCompilationError,
)
from docagent.workflows.contracts import (
    CapabilityClassification,
    SideEffectClassification,
    StepDefinition,
    WorkflowDefinition,
)
from docagent.workflows.registry import StepRegistration, StepRegistry


@pytest.fixture
def test_registry() -> StepRegistry:
    """Fixture providing a StepRegistry with standard test capabilities."""
    reg = StepRegistry()
    for name in ["step_a", "step_b", "step_c", "step_d", "step_e", "validate_input", "inspect_cdo"]:
        reg.register(
            StepRegistration(
                step_type=name,
                version="1.0.0",
                capability=CapabilityClassification.INSPECTION,
                side_effect=SideEffectClassification.READ_ONLY,
                handler=lambda inputs, ctx: {"status": "ok"},
            )
        )
    return reg


class TestDAGCompiler:
    """Verifies deterministic compilation, cycle detection, and DAG validation."""

    def test_compile_linear_dag(self, test_registry: StepRegistry) -> None:
        """Linear chain A -> B -> C compiles into ordered TaskPlan."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_linear",
            name="Linear Workflow",
            steps=[
                StepDefinition(step_id="step_1", step_type="step_a", dependencies=[]),
                StepDefinition(step_id="step_2", step_type="step_b", dependencies=["step_1"]),
                StepDefinition(step_id="step_3", step_type="step_c", dependencies=["step_2"]),
            ],
        )

        compiled = compiler.compile(wf)
        assert compiled.execution_order == ("step_1", "step_2", "step_3")
        assert len(compiled.task_plan.steps) == 3
        assert compiled.task_plan.steps[0].step_id == "step_1"
        assert compiled.task_plan.steps[1].dependencies == ["step_1"]
        assert compiled.task_plan.steps[2].dependencies == ["step_2"]

    def test_compile_branching_dag_with_stable_sort(self, test_registry: StepRegistry) -> None:
        """Branching DAG (A -> B, A -> C, [B, C] -> D) produces deterministic topological sort."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_branch",
            name="Branching Workflow",
            steps=[
                StepDefinition(step_id="step_d", step_type="step_d", dependencies=["step_b", "step_c"]),
                StepDefinition(step_id="step_c", step_type="step_c", dependencies=["step_a"]),
                StepDefinition(step_id="step_b", step_type="step_b", dependencies=["step_a"]),
                StepDefinition(step_id="step_a", step_type="step_a", dependencies=[]),
            ],
        )

        compiled = compiler.compile(wf)
        # Lexicographical tie-breaking ensures step_b comes before step_c
        assert compiled.execution_order == ("step_a", "step_b", "step_c", "step_d")

    def test_detects_circular_dependency(self, test_registry: StepRegistry) -> None:
        """Cycles (A -> B -> C -> A) are rejected with WorkflowCompilationError."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_cycle",
            name="Cycle Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="step_a", dependencies=["s3"]),
                StepDefinition(step_id="s2", step_type="step_b", dependencies=["s1"]),
                StepDefinition(step_id="s3", step_type="step_c", dependencies=["s2"]),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "Circular dependency detected" in str(exc_info.value)

    def test_detects_self_dependency(self, test_registry: StepRegistry) -> None:
        """Self-dependencies (A -> A) are rejected."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_self_dep",
            name="Self Dep Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="step_a", dependencies=["s1"]),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "cannot depend on itself" in str(exc_info.value)

    def test_detects_missing_dependency(self, test_registry: StepRegistry) -> None:
        """Dangling/non-existent dependencies are rejected."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_missing_dep",
            name="Missing Dep Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="step_a", dependencies=["non_existent_step"]),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "depends on non-existent prerequisite step" in str(exc_info.value)

    def test_detects_duplicate_step_ids(self, test_registry: StepRegistry) -> None:
        """Duplicate step IDs in definition are rejected."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_duplicate_ids",
            name="Duplicate IDs Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="step_a", dependencies=[]),
                StepDefinition(step_id="s1", step_type="step_b", dependencies=[]),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "Duplicate step ID detected" in str(exc_info.value)

    def test_detects_unregistered_step_type(self, test_registry: StepRegistry) -> None:
        """Referencing an unregistered step type fails compilation."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_bad_type",
            name="Bad Step Type Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="unknown_rogue_type", dependencies=[]),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "references unregistered step_type 'unknown_rogue_type'" in str(exc_info.value)

    def test_detects_undeclared_output_reference(self, test_registry: StepRegistry) -> None:
        """Referencing step output without declaring it in dependencies fails compilation."""
        compiler = DAGCompiler(step_registry=test_registry)
        wf = WorkflowDefinition(
            workflow_id="wf_bad_ref",
            name="Bad Output Ref Workflow",
            steps=[
                StepDefinition(step_id="s1", step_type="step_a", dependencies=[]),
                StepDefinition(
                    step_id="s2",
                    step_type="step_b",
                    inputs={"val": "${steps.s1.outputs.data}"},
                    dependencies=[],  # s1 not declared in dependencies!
                ),
            ],
        )

        with pytest.raises(WorkflowCompilationError) as exc_info:
            compiler.compile(wf)
        assert "does not declare it in 'dependencies'" in str(exc_info.value)
