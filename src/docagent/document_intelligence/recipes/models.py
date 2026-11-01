"""Domain Models for Declarative Document Task Recipes (Phase 2E).

Maps user intents and task objectives to modular pipeline invocations,
parameter bindings, expected deliverables, and verification criteria.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskRecipe(BaseModel):
    """Declarative blueprint mapping a high-level user objective to processing stages."""

    model_config = ConfigDict(frozen=True)

    recipe_id: str = Field(description="Unique recipe identifier, e.g. 'extract_tables_and_values'")
    name: str = Field(description="Human-readable recipe name")
    description: str = Field(description="Scope and objective of the task recipe")
    user_intent: str = Field(
        description="Semantic intent keyword, e.g. 'extract_tables', 'summarize'"
    )
    pipeline_id: str = Field(description="Underlying pipeline ID invoked to fulfill the recipe")
    required_inputs: list[str] = Field(default_factory=lambda: ["source_path"])
    optional_inputs: list[str] = Field(default_factory=list)
    default_parameters: dict[str, Any] = Field(default_factory=dict)
    target_stages: list[str] = Field(
        default_factory=list, description="Specific stage IDs relevant to this recipe"
    )
    expected_deliverables: list[str] = Field(
        default_factory=list, description="Primary output keys or artifact types expected"
    )
    verification_criteria: list[str] = Field(
        default_factory=list, description="Quality and completeness assertions"
    )
    failure_handling: str = Field(
        default="continue_on_optional",
        description="Policy on partial failure: 'continue_on_optional' or 'fail_fast'",
    )
