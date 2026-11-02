"""Unit Tests for Static Skill Validator and DAG Planner (Milestone 2F.2)."""

from __future__ import annotations

import pytest

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.skills.exceptions import (
    SkillDependencyError,
    SkillSecurityViolationError,
    SkillValidationError,
)
from docagent.skills.models import (
    SkillDefinition,
    SkillInputDefinition,
    SkillOutputDefinition,
    SkillStep,
)
from docagent.skills.validator import SkillValidator


class TestSkillValidator:
    """Test suite for static DAG validation, topological sorting, and security checks."""

    @pytest.fixture
    def populated_catalog(self) -> CapabilityCatalog:
        return CapabilityCatalog(auto_load_builtins=True)

    @pytest.fixture
    def validator(self, populated_catalog: CapabilityCatalog) -> SkillValidator:
        return SkillValidator(catalog=populated_catalog)

    def test_topological_sort_linear(self) -> None:
        """Verify strict topological ordering of linear sequence."""
        steps = [
            SkillStep(step_id="stepC", capability_id="export_report", depends_on=("stepB",)),
            SkillStep(step_id="stepA", capability_id="ingest_document"),
            SkillStep(step_id="stepB", capability_id="classify_document", depends_on=("stepA",)),
        ]

        ordered = SkillValidator.topological_sort(steps)
        ordered_ids = [s.step_id for s in ordered]
        assert ordered_ids == ["stepA", "stepB", "stepC"]

    def test_topological_sort_branching(self) -> None:
        """Verify topological sort with diamond branching dependencies."""
        steps = [
            SkillStep(step_id="root", capability_id="ingest_document"),
            SkillStep(step_id="branch1", capability_id="classify_document", depends_on=("root",)),
            SkillStep(step_id="branch2", capability_id="inspect_pdf", depends_on=("root",)),
            SkillStep(
                step_id="merge",
                capability_id="export_report",
                depends_on=("branch1", "branch2"),
            ),
        ]

        ordered = SkillValidator.topological_sort(steps)
        ordered_ids = [s.step_id for s in ordered]
        assert ordered_ids[0] == "root"
        assert ordered_ids[-1] == "merge"
        assert set(ordered_ids[1:3]) == {"branch1", "branch2"}

    def test_cycle_detection_raises_error(self) -> None:
        """Verify cyclic dependencies are detected and raise SkillDependencyError."""
        cyclic_steps = [
            SkillStep(step_id="A", capability_id="ingest_document", depends_on=("B",)),
            SkillStep(step_id="B", capability_id="classify_document", depends_on=("A",)),
        ]

        with pytest.raises(SkillDependencyError, match="Cyclic dependency"):
            SkillValidator.topological_sort(cyclic_steps)

    def test_self_dependency_rejected(self, validator: SkillValidator) -> None:
        """Verify step depending on itself raises validation error."""
        skill = SkillDefinition(
            skill_id="self_dep_skill",
            name="Self Dep",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    depends_on=("step1",),
                ),
            ),
        )

        with pytest.raises(SkillValidationError, match="cannot depend on itself"):
            validator.validate(skill)

    def test_unknown_dependency_rejected(self, validator: SkillValidator) -> None:
        """Verify step referencing non-existent dependency is rejected."""
        skill = SkillDefinition(
            skill_id="missing_dep_skill",
            name="Missing Dep",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    depends_on=("ghost_step",),
                ),
            ),
        )

        with pytest.raises(SkillValidationError, match="depends on unknown step 'ghost_step'"):
            validator.validate(skill)

    def test_unregistered_capability_rejected(self, validator: SkillValidator) -> None:
        """Verify referencing a capability not in catalog raises validation error."""
        skill = SkillDefinition(
            skill_id="bad_cap_skill",
            name="Bad Cap",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="non_existent_tool_xyz",
                ),
            ),
        )

        with pytest.raises(SkillValidationError, match="unknown capability"):
            validator.validate(skill)

    def test_level_3_autonomy_prohibited(self, validator: SkillValidator) -> None:
        """Verify declaring Level 3 autonomy raises security violation."""
        skill = SkillDefinition(
            skill_id="l3_skill",
            name="L3",
            version="1.0.0",
            description="Desc",
            autonomy_level=AutonomyLevel.LEVEL_3,
            steps=(SkillStep(step_id="s1", capability_id="ingest_document"),),
        )

        with pytest.raises(SkillSecurityViolationError, match="requests Autonomy Level 3"):
            validator.validate(skill)

    def test_undeclared_input_reference_rejected(self, validator: SkillValidator) -> None:
        """Verify parameter referencing an input not declared in inputs raises error."""
        skill = SkillDefinition(
            skill_id="undeclared_input_skill",
            name="Undeclared",
            version="1.0.0",
            description="Desc",
            inputs={"declared_path": SkillInputDefinition(type="string")},
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"path": "${inputs.undeclared_target}"},
                ),
            ),
        )

        with pytest.raises(SkillValidationError, match="not declared in skill inputs"):
            validator.validate(skill)

    def test_invalid_output_source_rejected(self, validator: SkillValidator) -> None:
        """Verify output referencing non-existent step or invalid path is rejected."""
        skill = SkillDefinition(
            skill_id="invalid_out_skill",
            name="Invalid Out",
            version="1.0.0",
            description="Desc",
            steps=(SkillStep(step_id="s1", capability_id="ingest_document"),),
            outputs={"res": SkillOutputDefinition(source="${steps.ghost_step.output.id}")},
        )

        with pytest.raises(SkillValidationError, match="references non-existent step"):
            validator.validate(skill)

    def test_skill_with_no_steps_rejected(self, validator: SkillValidator) -> None:
        """Verify skill with empty steps tuple raises validation error."""
        skill = SkillDefinition(
            skill_id="no_steps_skill",
            name="No Steps",
            version="1.0.0",
            description="Desc",
            steps=(),
        )
        with pytest.raises(SkillValidationError, match="must define at least one step"):
            validator.validate(skill)

    def test_duplicate_step_ids_rejected(self, validator: SkillValidator) -> None:
        """Verify duplicate step IDs within same skill raises error."""
        skill = SkillDefinition(
            skill_id="dup_steps_skill",
            name="Dup Steps",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(step_id="step1", capability_id="ingest_document"),
                SkillStep(step_id="step1", capability_id="classify_document"),
            ),
        )
        with pytest.raises(SkillValidationError, match="Duplicate step ID 'step1'"):
            validator.validate(skill)

    def test_step_referencing_own_output_rejected(self, validator: SkillValidator) -> None:
        """Verify step referencing its own output in parameters is rejected."""
        skill = SkillDefinition(
            skill_id="self_ref_skill",
            name="Self Ref",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"data": "${steps.step1.output.id}"},
                ),
            ),
        )
        with pytest.raises(SkillValidationError, match="cannot reference its own output"):
            validator.validate(skill)

    def test_output_source_not_step_output_rejected(self, validator: SkillValidator) -> None:
        """Verify output source not referencing steps.<step>.output is rejected."""
        skill = SkillDefinition(
            skill_id="bad_out_skill",
            name="Bad Out",
            version="1.0.0",
            description="Desc",
            steps=(SkillStep(step_id="step1", capability_id="ingest_document"),),
            outputs={"res": SkillOutputDefinition(source="${inputs.foo}")},
        )
        with pytest.raises(SkillValidationError, match="must reference valid step output"):
            validator.validate(skill)
