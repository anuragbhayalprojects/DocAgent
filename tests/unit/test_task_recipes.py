"""Unit tests for Phase 2E Task Recipes and RecipeRegistry."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from docagent.document_intelligence.recipes.models import TaskRecipe
from docagent.document_intelligence.recipes.registry import (
    RecipeRegistry,
)


def test_task_recipe_model_validation() -> None:
    """Verify TaskRecipe model creation, frozen immutability, and validation."""
    recipe = TaskRecipe(
        recipe_id="test_recipe",
        name="Test Recipe",
        description="A recipe for testing",
        user_intent="test_intent",
        pipeline_id="standard_document_pipeline",
        required_inputs=["source_path"],
        optional_inputs=["output_format"],
        default_parameters={"quality": "high"},
        target_stages=["ingest", "parse"],
        expected_deliverables=["text_output"],
        verification_criteria=["text_not_empty"],
        failure_handling="fail_fast",
    )

    assert recipe.recipe_id == "test_recipe"
    assert recipe.name == "Test Recipe"
    assert recipe.user_intent == "test_intent"
    assert recipe.pipeline_id == "standard_document_pipeline"
    assert recipe.failure_handling == "fail_fast"

    # Immutability check
    with pytest.raises(ValidationError):
        setattr(recipe, "name", "Modified")


def test_default_recipes_loaded_in_registry() -> None:
    """Verify all 8 declarative recipes from config/recipes/ are loaded by default."""
    registry = RecipeRegistry()
    recipes = registry.list_recipes()

    expected_recipe_ids = {
        "extract_document_text",
        "extract_tables_and_values",
        "identify_type_and_sections",
        "summarise_document",
        "generate_extraction_report",
        "generate_analytical_report",
        "compare_documents_structurally",
        "export_structured_findings",
    }

    loaded_ids = {r.recipe_id for r in recipes}
    assert expected_recipe_ids.issubset(
        loaded_ids
    ), f"Missing recipes: {expected_recipe_ids - loaded_ids}"


def test_find_by_intent_all_recipes() -> None:
    """Verify intent lookup works for each registered task recipe."""
    registry = RecipeRegistry()

    intent_map = {
        "extract_text": "extract_document_text",
        "extract_tables": "extract_tables_and_values",
        "identify_sections": "identify_type_and_sections",
        "summarize": "summarise_document",
        "extraction_report": "generate_extraction_report",
        "analytical_report": "generate_analytical_report",
        "compare_documents": "compare_documents_structurally",
        "export_findings": "export_structured_findings",
    }

    for intent, expected_id in intent_map.items():
        matches = registry.find_by_intent(intent)
        assert len(matches) >= 1, f"No recipe found for intent: {intent}"
        assert matches[0].recipe_id == expected_id

    # Case-insensitivity check
    matches = registry.find_by_intent("EXTRACT_TEXT")
    assert len(matches) >= 1
    assert matches[0].recipe_id == "extract_document_text"

    # Non-existent intent
    assert registry.find_by_intent("non_existent_intent") == []


def test_get_recipe_and_not_found() -> None:
    """Verify recipe retrieval by ID and KeyError on missing recipe."""
    registry = RecipeRegistry()
    recipe = registry.get_recipe("extract_document_text")
    assert recipe.recipe_id == "extract_document_text"
    assert recipe.pipeline_id in ["standard_document_pipeline", "pdf_extraction_pipeline"]

    with pytest.raises(KeyError, match="Recipe 'missing_recipe_id' not found"):
        registry.get_recipe("missing_recipe_id")


def test_load_from_file_and_errors(tmp_path: Path) -> None:
    """Verify loading from file, missing file errors, and invalid YAML content."""
    registry = RecipeRegistry(recipes_dir=tmp_path)
    assert len(registry.list_recipes()) == 0

    # Missing file
    missing_file = tmp_path / "missing.yaml"
    with pytest.raises(FileNotFoundError):
        registry.load_from_file(missing_file)

    # Invalid non-dict YAML
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid YAML content"):
        registry.load_from_file(bad_yaml)

    # Valid YAML file
    good_yaml = tmp_path / "custom.yaml"
    good_yaml.write_text(
        """
recipe_id: custom_recipe
name: Custom Recipe
description: Custom test recipe
user_intent: custom_intent
pipeline_id: standard_document_pipeline
required_inputs:
  - source_path
""",
        encoding="utf-8",
    )
    loaded = registry.load_from_file(good_yaml)
    assert loaded.recipe_id == "custom_recipe"
    assert registry.get_recipe("custom_recipe").recipe_id == "custom_recipe"


def test_programmatic_registration() -> None:
    """Verify manual registration of a TaskRecipe."""
    registry = RecipeRegistry(recipes_dir=None)
    recipe = TaskRecipe(
        recipe_id="prog_recipe",
        name="Programmatic Recipe",
        description="Manually created recipe",
        user_intent="prog_intent",
        pipeline_id="pdf_extraction_pipeline",
    )
    registry.register_recipe(recipe)
    assert registry.get_recipe("prog_recipe") == recipe


def test_nonexistent_directory(tmp_path: Path) -> None:
    """Verify RecipeRegistry handles non-existent directory gracefully."""
    non_existent = tmp_path / "does_not_exist"
    registry = RecipeRegistry(recipes_dir=non_existent)
    assert registry.list_recipes() == []
