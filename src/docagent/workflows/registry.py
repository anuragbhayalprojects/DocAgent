"""
Pluggable Step Registry and Capability Contracts for DocAgent Workflow Engine (Phase 2A).

Provides an auditable registry of approved step implementations.
Workflows refer to registered capability identifiers, not arbitrary Python code or paths.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from docagent.workflows.contracts import (
    CapabilityClassification,
    SideEffectClassification,
    StepHandler,
    StepRegistration,
)

logger = logging.getLogger(__name__)


class DuplicateStepRegistrationError(ValueError):
    """Raised when attempting to register an already existing step type without allow_override=True."""

    pass


class UnregisteredStepTypeError(KeyError):
    """Raised when a workflow attempts to reference an unknown or unregistered step type."""

    pass


class StepRegistry:
    """Central governed registry for approved workflow step implementations."""

    def __init__(self) -> None:
        self._registry: dict[str, StepRegistration] = {}

    def register(
        self,
        registration: StepRegistration,
        allow_override: bool = False,
    ) -> None:
        """Register a new step implementation under its unique step_type."""
        st = registration.step_type
        if st in self._registry and not allow_override:
            raise DuplicateStepRegistrationError(
                f"Step type '{st}' is already registered (version {self._registry[st].version}). "
                f"Use allow_override=True to explicitly replace."
            )
        self._registry[st] = registration
        logger.debug("Registered workflow step type '%s' (v%s, %s)", st, registration.version, registration.capability)

    def get(self, step_type: str) -> StepRegistration | None:
        """Retrieve a step registration by type, or None if not found."""
        return self._registry.get(step_type)

    def get_or_raise(self, step_type: str) -> StepRegistration:
        """Retrieve a step registration or raise UnregisteredStepTypeError."""
        reg = self.get(step_type)
        if reg is None:
            raise UnregisteredStepTypeError(
                f"Step type '{step_type}' is not registered in the Workflow StepRegistry. "
                f"Available step types: {list(self._registry.keys())}"
            )
        return reg

    def is_registered(self, step_type: str) -> bool:
        """Check whether a step type is registered."""
        return step_type in self._registry

    def list_steps(self) -> list[StepRegistration]:
        """Return a list of all currently registered steps."""
        return list(self._registry.values())

    def clear(self) -> None:
        """Clear all registered steps (primarily for testing)."""
        self._registry.clear()


# Default singleton instance for the application
_DEFAULT_REGISTRY: StepRegistry | None = None


def get_default_step_registry() -> StepRegistry:
    """Retrieve or initialize the default workflow step registry with built-in standard steps."""
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = StepRegistry()
        from docagent.workflows.steps.builtins import register_builtin_steps

        register_builtin_steps(_DEFAULT_REGISTRY)
    return _DEFAULT_REGISTRY
