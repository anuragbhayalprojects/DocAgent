"""Document Task Recipes Module (Phase 2E).

Exports task recipe domain models and the central recipe registry.
"""

from docagent.document_intelligence.recipes.models import TaskRecipe
from docagent.document_intelligence.recipes.registry import RecipeRegistry

__all__ = [
    "RecipeRegistry",
    "TaskRecipe",
]
