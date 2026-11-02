"""DocAgent Declarative Skill Engine Package (Milestone 2F.2).

Provides declarative workflow definition, static schema and DAG validation,
allowlisted expression-based parameter binding, and governed multi-step execution.
"""

from __future__ import annotations

from docagent.skills.adapters import (
    BaseStepAdapter,
    ModelStepAdapter,
    PipelineStepAdapter,
    RecipeStepAdapter,
    ToolStepAdapter,
)
from docagent.skills.catalog_adapter import SkillCapabilityAdapter
from docagent.skills.engine import SkillEngine
from docagent.skills.exceptions import (
    DuplicateSkillError,
    ParameterBindingError,
    SkillDependencyError,
    SkillError,
    SkillExecutionError,
    SkillNotFoundError,
    SkillSecurityViolationError,
    SkillValidationError,
)
from docagent.skills.expression import (
    extract_expression_references,
    resolve_parameter_value,
    resolve_reference,
    resolve_step_parameters,
)
from docagent.skills.models import (
    SkillApplicability,
    SkillDefinition,
    SkillExecutionPlan,
    SkillExecutionResult,
    SkillExecutionStatus,
    SkillInputDefinition,
    SkillOutputDefinition,
    SkillStep,
    StepExecutionResult,
    StepExecutionStatus,
)
from docagent.skills.registry import SkillRegistrationRecord, SkillRegistry
from docagent.skills.validator import SkillValidator

__all__ = [
    # Core Engine & Registry
    "SkillEngine",
    "SkillRegistry",
    "SkillValidator",
    "SkillRegistrationRecord",
    # Models
    "SkillApplicability",
    "SkillDefinition",
    "SkillExecutionPlan",
    "SkillExecutionResult",
    "SkillExecutionStatus",
    "SkillInputDefinition",
    "SkillOutputDefinition",
    "SkillStep",
    "StepExecutionResult",
    "StepExecutionStatus",
    # Adapters
    "BaseStepAdapter",
    "ModelStepAdapter",
    "PipelineStepAdapter",
    "RecipeStepAdapter",
    "SkillCapabilityAdapter",
    "ToolStepAdapter",
    # Expression Grammar
    "extract_expression_references",
    "resolve_parameter_value",
    "resolve_reference",
    "resolve_step_parameters",
    # Exceptions
    "DuplicateSkillError",
    "ParameterBindingError",
    "SkillDependencyError",
    "SkillError",
    "SkillExecutionError",
    "SkillNotFoundError",
    "SkillSecurityViolationError",
    "SkillValidationError",
]
