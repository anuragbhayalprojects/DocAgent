"""Exception hierarchy for the DocAgent Declarative Skill Engine (Milestone 2F.2)."""

from __future__ import annotations

from typing import Any


class SkillError(Exception):
    """Base exception for all skill engine errors."""


class SkillValidationError(SkillError):
    """Raised when a skill definition fails static schema or semantic validation."""


class SkillNotFoundError(SkillError):
    """Raised when a requested skill cannot be found in the registry."""

    def __init__(self, skill_id: str, available: list[str] | None = None) -> None:
        avail_str = f" Available skills: {available}" if available else ""
        super().__init__(f"Skill '{skill_id}' not found in registry.{avail_str}")
        self.skill_id = skill_id


class DuplicateSkillError(SkillError):
    """Raised when registering a skill with an existing ID without overwrite."""

    def __init__(self, skill_id: str) -> None:
        super().__init__(f"Skill '{skill_id}' is already registered in registry.")
        self.skill_id = skill_id


class SkillDependencyError(SkillError):
    """Raised when step dependencies are cyclic, missing, or topologically invalid."""


class ParameterBindingError(SkillError):
    """Raised when expression evaluation, reference resolution, or parameter binding fails."""


class SkillExecutionError(SkillError):
    """Raised during runtime skill execution when a step or workflow fails."""

    def __init__(
        self,
        message: str,
        skill_id: str | None = None,
        step_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.skill_id = skill_id
        self.step_id = step_id
        self.details = details or {}


class SkillSecurityViolationError(SkillError):
    """Raised when a skill attempts prohibited operations or unauthorized privilege escalation."""
