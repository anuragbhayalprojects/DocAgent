"""Authoritative Agent Constitution Loader and Validator.

Loads, validates, and exposes the DocAgent Constitution as the foundational
governance baseline.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class GovernanceConfigurationError(Exception):
    """Raised when governance configuration files are missing, malformed, or invalid."""


class IdentityConfig(BaseModel):
    name: str
    version: str
    role: str
    mandate: str


class PrincipleConfig(BaseModel):
    description: str
    enforcement: str


class AutonomyLevelConfig(BaseModel):
    name: str
    description: str
    approval_required: bool
    status: str | None = None
    permitted_actions: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)


class ConstitutionModel(BaseModel):
    identity: IdentityConfig
    core_principles: dict[str, PrincipleConfig]
    autonomy_levels: dict[str, AutonomyLevelConfig]
    precedence_hierarchy: dict[int, str]


class ConstitutionRoot(BaseModel):
    constitution: ConstitutionModel


def get_default_constitution_path() -> Path:
    """Resolve default path to constitution.yaml relative to project root."""
    return (
        Path(__file__).resolve().parent.parent.parent.parent
        / "config"
        / "policies"
        / "constitution.yaml"
    )


def load_constitution(path: Path | str | None = None) -> ConstitutionModel:
    """Load and validate the authoritative DocAgent Constitution.

    Raises GovernanceConfigurationError if missing or invalid.
    """
    target_path = Path(path) if path else get_default_constitution_path()

    if not target_path.exists():
        raise GovernanceConfigurationError(
            f"Constitution configuration file not found: {target_path}"
        )

    try:
        raw_text = target_path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw_text)
    except Exception as e:
        raise GovernanceConfigurationError(
            f"Failed to parse constitution YAML at {target_path}: {e}"
        ) from e

    if not isinstance(data, dict) or "constitution" not in data:
        raise GovernanceConfigurationError(
            f"Invalid constitution YAML format at {target_path}: missing 'constitution' root key"
        )

    try:
        root = ConstitutionRoot.model_validate(data)
        return root.constitution
    except Exception as e:
        raise GovernanceConfigurationError(
            f"Constitution validation failed against schema: {e}"
        ) from e
