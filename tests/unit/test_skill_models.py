"""Unit Tests for Declarative Skill Models (Milestone 2F.2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.skills.models import (
    SkillApplicability,
    SkillDefinition,
    SkillInputDefinition,
    SkillOutputDefinition,
    SkillStep,
)


class TestSkillModels:
    """Test suite verifying Pydantic schema validation and immutability of skill models."""

    def test_valid_skill_definition(self) -> None:
        """Verify constructing a fully valid SkillDefinition."""
        skill = SkillDefinition(
            skill_id="test_analysis",
            name="Test Analysis",
            version="1.0.0",
            schema_version="1.0.0",
            description="Performs test document analysis",
            autonomy_level=AutonomyLevel.LEVEL_1,
            applicability=SkillApplicability(
                domains=("financial",),
                document_formats=("pdf",),
            ),
            inputs={
                "doc_path": SkillInputDefinition(
                    type="string",
                    required=True,
                    description="Input path",
                )
            },
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"source_path": "${inputs.doc_path}"},
                ),
            ),
            outputs={
                "result": SkillOutputDefinition(
                    source="${steps.step1.output.document_id}",
                    description="Ingested ID",
                )
            },
        )
        assert skill.skill_id == "test_analysis"
        assert skill.steps[0].step_id == "step1"
        assert skill.enabled is True

    def test_extra_fields_forbidden(self) -> None:
        """Verify unknown YAML fields are strictly rejected per ConfigDict(extra='forbid')."""
        with pytest.raises(ValidationError):
            SkillDefinition.model_validate(
                {
                    "skill_id": "bad_skill",
                    "name": "Bad",
                    "version": "1.0.0",
                    "description": "Desc",
                    "unrecognized_field": "injected",
                }
            )

    def test_invalid_skill_id_format_rejected(self) -> None:
        """Verify skill_id with special characters or whitespace is rejected."""
        with pytest.raises(ValidationError):
            SkillDefinition(
                skill_id="invalid skill id with spaces",
                name="Invalid",
                version="1.0.0",
                description="Desc",
            )

        with pytest.raises(ValidationError):
            SkillDefinition(
                skill_id="bad;id",
                name="Invalid",
                version="1.0.0",
                description="Desc",
            )

    def test_invalid_semver_rejected(self) -> None:
        """Verify invalid SemVer version strings are rejected."""
        with pytest.raises(ValidationError):
            SkillDefinition(
                skill_id="valid_id",
                name="Valid",
                version="not_a_version",
                description="Desc",
            )

    def test_invalid_input_type_rejected(self) -> None:
        """Verify invalid input parameter types are rejected."""
        with pytest.raises(ValidationError):
            SkillInputDefinition(type="unsupported_custom_type")

    def test_deep_immutability_enforced(self) -> None:
        """Verify that SkillDefinition and nested attributes are immutable."""
        skill = SkillDefinition(
            skill_id="immutable_skill",
            name="Immutable",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"key": "val"},
                ),
            ),
        )

        with pytest.raises(ValidationError):
            skill.name = "Mutated"

        # Parameters FrozenDict mutation rejected
        with pytest.raises(TypeError):
            skill.steps[0].parameters["key"] = "hacked"
