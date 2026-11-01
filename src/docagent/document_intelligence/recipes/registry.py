"""Recipe Registry for Loading and Discovering Task Blueprints (Phase 2E).

Provides central loading, validation, and discovery for declarative task recipes
mapping user objectives to document intelligence pipelines.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from docagent.document_intelligence.recipes.models import TaskRecipe

logger = logging.getLogger("docagent.document_intelligence.recipes.registry")


def get_default_recipes_dir() -> Path:
    """Resolve default path to config/recipes/ relative to project root."""
    return Path(__file__).resolve().parent.parent.parent.parent.parent / "config" / "recipes"


class RecipeRegistry:
    """Catalog managing task recipe discovery, indexing, and lookup."""

    def __init__(self, recipes_dir: Path | str | None = None) -> None:
        self.recipes_dir = Path(recipes_dir) if recipes_dir else get_default_recipes_dir()
        self._recipes: dict[str, TaskRecipe] = {}

        if self.recipes_dir.exists():
            self.load_from_directory(self.recipes_dir)

    def load_from_file(self, file_path: Path | str) -> TaskRecipe:
        """Parse and register a single YAML task recipe file."""
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Recipe file not found: {p}")

        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if not isinstance(data, dict):
            raise ValueError(f"Invalid YAML content in {p}: root must be a mapping")

        recipe_data = data.get("recipe", data)
        recipe = TaskRecipe.model_validate(recipe_data)
        self._recipes[recipe.recipe_id] = recipe
        logger.info("Loaded task recipe '%s' (intent: %s)", recipe.recipe_id, recipe.user_intent)
        return recipe

    def load_from_directory(self, dir_path: Path | str) -> int:
        """Load all YAML recipes from a directory."""
        d = Path(dir_path)
        if not d.exists() or not d.is_dir():
            logger.warning("Recipes directory '%s' does not exist", d)
            return 0

        count = 0
        for p in sorted(d.glob("*.yaml")) + sorted(d.glob("*.yml")):
            try:
                self.load_from_file(p)
                count += 1
            except Exception as e:
                logger.error("Failed to load task recipe from '%s': %s", p, e)
        return count

    def get_recipe(self, recipe_id: str) -> TaskRecipe:
        """Retrieve recipe by recipe_id, raising KeyError if not found."""
        if recipe_id not in self._recipes:
            available = list(self._recipes.keys())
            raise KeyError(f"Recipe '{recipe_id}' not found. Available recipes: {available}")
        return self._recipes[recipe_id]

    def list_recipes(self) -> list[TaskRecipe]:
        """Return list of all registered recipes."""
        return list(self._recipes.values())

    def find_by_intent(self, intent: str) -> list[TaskRecipe]:
        """Find recipes matching a specific user intent keyword."""
        normalized = intent.strip().lower()
        return [r for r in self._recipes.values() if r.user_intent.lower() == normalized]

    def register_recipe(self, recipe: TaskRecipe) -> None:
        """Programmatically register a TaskRecipe."""
        self._recipes[recipe.recipe_id] = recipe
