"""Declarative Skill Registry for Loading, Indexing, and Managing Skills (Milestone 2F.2).

Discovers approved declarative skill definitions from skills_registry/, parses YAML safely,
validates schema contracts, and manages skill lifecycle.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from docagent.skills.exceptions import (
    DuplicateSkillError,
    SkillNotFoundError,
    SkillValidationError,
)
from docagent.skills.models import SkillDefinition
from docagent.skills.validator import SkillValidator

logger = logging.getLogger("docagent.skills.registry")


def get_default_skills_registry_dir() -> Path:
    """Resolve default path to skills_registry/ relative to project root."""
    return Path(__file__).resolve().parent.parent.parent.parent / "skills_registry"


@dataclass(frozen=True)
class SkillRegistrationRecord:
    """Audit and traceability record for a registered skill."""

    skill_id: str
    version: str
    source_path: str
    registered_at: datetime
    is_valid: bool
    validation_errors: tuple[str, ...]


class SkillRegistry:
    """Central registry managing discovery, loading, and querying of declarative skills."""

    def __init__(
        self,
        registry_dir: Path | str | None = None,
        catalog: Any | None = None,
        auto_load: bool = True,
        strict_validation: bool = True,
    ) -> None:
        self.registry_dir = (
            Path(registry_dir) if registry_dir else get_default_skills_registry_dir()
        )
        self.catalog = catalog
        self.validator = SkillValidator(catalog=self.catalog)
        self.strict_validation = strict_validation

        self._skills: dict[str, SkillDefinition] = {}
        self._records: dict[str, SkillRegistrationRecord] = {}

        if auto_load and self.registry_dir.exists():
            self.load_from_directory(self.registry_dir)

    def register_skill(
        self,
        skill: SkillDefinition,
        source_path: str = "memory://direct_registration",
        overwrite: bool = False,
    ) -> None:
        """Register a validated declarative SkillDefinition in the registry."""
        sid = skill.skill_id
        if sid in self._skills and not overwrite:
            raise DuplicateSkillError(sid)

        errors = self.validator.validate(skill, raise_on_error=self.strict_validation)
        is_valid = len(errors) == 0

        # Store defensive deep copy ensuring registry-owned isolation
        self._skills[sid] = skill.model_copy(deep=True)
        self._records[sid] = SkillRegistrationRecord(
            skill_id=sid,
            version=skill.version,
            source_path=str(source_path),
            registered_at=datetime.now(UTC),
            is_valid=is_valid,
            validation_errors=tuple(errors),
        )

        logger.info(
            "Registered skill '%s' (v%s, status=%s) from %s",
            sid,
            skill.version,
            skill.status,
            source_path,
        )

    def load_from_file(self, file_path: Path | str, overwrite: bool = False) -> SkillDefinition:
        """Parse and register a single YAML skill definition file."""
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Skill definition file not found: {p}")

        try:
            raw_text = p.read_text(encoding="utf-8")
            data = yaml.safe_load(raw_text)
        except Exception as e:
            raise SkillValidationError(f"Malformed YAML in {p}: {e}") from e

        if not isinstance(data, dict):
            raise SkillValidationError(f"Invalid YAML content in {p}: root must be a mapping")

        # Support both root skill object and nested 'skill' key
        skill_payload = data.get("skill", data)
        if not isinstance(skill_payload, dict):
            raise SkillValidationError(f"Invalid skill structure in {p}: 'skill' must be a mapping")

        try:
            skill = SkillDefinition.model_validate(skill_payload)
        except Exception as e:
            raise SkillValidationError(f"Schema validation failed for {p}: {e}") from e

        self.register_skill(skill, source_path=str(p), overwrite=overwrite)
        return self.get_skill(skill.skill_id)  # Returns defensive copy

    def load_from_directory(self, dir_path: Path | str, overwrite: bool = False) -> int:
        """Recursively discover and load all YAML skills from a directory tree."""
        target_dir = Path(dir_path)
        if not target_dir.exists() or not target_dir.is_dir():
            logger.warning("Skills directory does not exist: %s", target_dir)
            return 0

        yaml_files = sorted(target_dir.rglob("*.yaml")) + sorted(target_dir.rglob("*.yml"))
        count = 0

        for yf in yaml_files:
            # Skip template and test scratch files
            if yf.name.startswith((".", "_")) or "template" in yf.name.lower():
                continue

            try:
                self.load_from_file(yf, overwrite=overwrite)
                count += 1
            except Exception as e:
                logger.error("Failed to load skill from %s: %e", yf, e)
                if self.strict_validation:
                    raise

        logger.info("Discovered and loaded %d declarative skills from %s", count, target_dir)
        return count

    def get_skill(self, skill_id: str) -> SkillDefinition:
        """Retrieve a skill definition by ID, returning an isolated deep copy."""
        skill = self._skills.get(skill_id)
        if skill is None:
            raise SkillNotFoundError(skill_id, available=self.list_ids())
        return skill.model_copy(deep=True)

    def has_skill(self, skill_id: str) -> bool:
        """Check whether a skill is registered."""
        return skill_id in self._skills

    def list_skills(
        self,
        domain: str | None = None,
        enabled_only: bool = True,
    ) -> list[SkillDefinition]:
        """List registered skills, optionally filtered by domain and enabled status."""
        results: list[SkillDefinition] = []
        for s in self._skills.values():
            if enabled_only and not s.enabled:
                continue
            if domain and domain.lower() not in [d.lower() for d in s.applicability.domains]:
                continue
            results.append(s.model_copy(deep=True))
        return sorted(results, key=lambda s: s.skill_id)

    def list_ids(self) -> list[str]:
        """List all registered skill IDs in sorted order."""
        return sorted(self._skills.keys())

    def count(self) -> int:
        """Return total count of registered skills."""
        return len(self._skills)

    def get_record(self, skill_id: str) -> SkillRegistrationRecord | None:
        """Retrieve traceability record for a registered skill."""
        return self._records.get(skill_id)

    def set_enabled(self, skill_id: str, enabled: bool) -> None:
        """Enable or disable a registered skill."""
        skill = self._skills.get(skill_id)
        if skill is None:
            raise SkillNotFoundError(skill_id, available=self.list_ids())
        # Since SkillDefinition is frozen, update via model_copy
        self._skills[skill_id] = skill.model_copy(update={"enabled": enabled})
        logger.info("Skill '%s' enabled set to %s", skill_id, enabled)
