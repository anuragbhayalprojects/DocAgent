"""Unit Tests for Declarative SkillRegistry (Milestone 2F.2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from docagent.capabilities.catalog import CapabilityCatalog
from docagent.skills.catalog_adapter import SkillCapabilityAdapter
from docagent.skills.exceptions import (
    DuplicateSkillError,
    SkillNotFoundError,
    SkillValidationError,
)
from docagent.skills.models import SkillDefinition, SkillStep
from docagent.skills.registry import SkillRegistry


class TestSkillRegistry:
    """Test suite for loading, registering, and managing declarative skills."""

    @pytest.fixture
    def catalog(self) -> CapabilityCatalog:
        return CapabilityCatalog(auto_load_builtins=True)

    @pytest.fixture
    def registry(self, catalog: CapabilityCatalog) -> SkillRegistry:
        return SkillRegistry(catalog=catalog, auto_load=False)

    def test_register_and_get_skill(self, registry: SkillRegistry) -> None:
        """Verify registering a valid skill and retrieving an isolated deep copy."""
        skill = SkillDefinition(
            skill_id="sample_audit_skill",
            name="Sample Audit",
            version="1.0.0",
            description="Sample skill for testing registry",
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )

        registry.register_skill(skill)
        assert registry.has_skill("sample_audit_skill")
        assert registry.count() == 1

        retrieved = registry.get_skill("sample_audit_skill")
        assert retrieved.skill_id == "sample_audit_skill"

        # Verify retrieved object is a defensive copy
        assert retrieved is not skill

    def test_duplicate_registration_rejected(self, registry: SkillRegistry) -> None:
        """Verify registering duplicate skill ID without overwrite raises DuplicateSkillError."""
        skill = SkillDefinition(
            skill_id="duplicate_test",
            name="Duplicate Test",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )

        registry.register_skill(skill)
        with pytest.raises(DuplicateSkillError):
            registry.register_skill(skill, overwrite=False)

        # Overwrite=True should succeed
        registry.register_skill(skill, overwrite=True)
        assert registry.count() == 1

    def test_get_nonexistent_skill_raises_error(self, registry: SkillRegistry) -> None:
        """Verify get_skill for non-existent ID raises SkillNotFoundError."""
        with pytest.raises(SkillNotFoundError):
            registry.get_skill("does_not_exist")

    def test_load_from_yaml_file(self, registry: SkillRegistry, tmp_path: Path) -> None:
        """Verify safely loading a valid declarative skill YAML file."""
        yaml_content = """
skill:
  skill_id: "yaml_loaded_skill"
  name: "YAML Loaded Skill"
  version: "1.0.0"
  description: "Skill parsed directly from YAML"
  steps:
    - step_id: "ingest"
      capability_id: "ingest_document"
      parameters:
        source_path: "data/sample.pdf"
"""
        yaml_file = tmp_path / "test_skill.yaml"
        yaml_file.write_text(yaml_content, encoding="utf-8")

        loaded = registry.load_from_file(yaml_file)
        assert loaded.skill_id == "yaml_loaded_skill"
        assert registry.has_skill("yaml_loaded_skill")

        record = registry.get_record("yaml_loaded_skill")
        assert record is not None
        assert record.is_valid is True

    def test_malformed_yaml_rejected(self, registry: SkillRegistry, tmp_path: Path) -> None:
        """Verify invalid or non-dict YAML is rejected with SkillValidationError."""
        bad_file = tmp_path / "bad.yaml"
        bad_file.write_text("not_a_dictionary_just_a_string", encoding="utf-8")

        with pytest.raises(SkillValidationError):
            registry.load_from_file(bad_file)

    def test_set_enabled_toggle(self, registry: SkillRegistry) -> None:
        """Verify enabling and disabling a registered skill."""
        skill = SkillDefinition(
            skill_id="toggle_skill",
            name="Toggle",
            version="1.0.0",
            description="Desc",
            enabled=True,
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)
        assert len(registry.list_skills(enabled_only=True)) == 1

        registry.set_enabled("toggle_skill", False)
        assert len(registry.list_skills(enabled_only=True)) == 0
        assert len(registry.list_skills(enabled_only=False)) == 1

    def test_load_from_directory_and_catalog_adapter(self, catalog: CapabilityCatalog) -> None:
        """Verify loading built-in skills from directory and reflecting in CapabilityCatalog."""
        skills_dir = Path("skills_registry")
        reg = SkillRegistry(registry_dir=skills_dir, catalog=catalog, auto_load=True)
        assert reg.count() >= 1

        adapter = SkillCapabilityAdapter(registry=reg)
        descriptors = adapter.build_descriptors()
        assert len(descriptors) >= 1

        desc = descriptors[0]
        assert desc.category.value == "skill"
        assert desc.capability_id.startswith("skill:")
        assert "document_path" in desc.input_schema["properties"]

        # Load into catalog via catalog.load_skills()
        initial_count = catalog.count()
        loaded_count = catalog.load_skills(registry=reg)
        assert loaded_count >= 1
        assert catalog.count() == initial_count + loaded_count
