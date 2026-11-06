"""
Unit Tests for Step Registry and Plugin Architecture (Phase 2A).
"""

from __future__ import annotations

import pytest

from docagent.workflows.contracts import (
    CapabilityClassification,
    SideEffectClassification,
)
from docagent.workflows.registry import (
    DuplicateStepRegistrationError,
    StepRegistration,
    StepRegistry,
    UnregisteredStepTypeError,
    get_default_step_registry,
)


class TestStepRegistry:
    """Verifies registration, validation, and retrieval of step implementations."""

    def test_default_registry_has_builtins(self) -> None:
        """The default registry initializes with all standard built-in steps."""
        reg = get_default_step_registry()
        expected = ["validate_input", "inspect_cdo", "validate_cdo", "transform_cdo", "produce_report"]
        for st in expected:
            assert reg.is_registered(st)
            step_reg = reg.get_or_raise(st)
            assert step_reg.step_type == st
            assert callable(step_reg.handler)

    def test_custom_step_registration_and_retrieval(self) -> None:
        """Custom steps can be registered and retrieved by type."""
        reg = StepRegistry()
        custom = StepRegistration(
            step_type="custom_parser",
            version="1.0.0",
            description="Custom demonstration parser",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=45.0,
            handler=lambda inputs, ctx: {"parsed": True},
        )
        reg.register(custom)
        assert reg.is_registered("custom_parser")
        retrieved = reg.get("custom_parser")
        assert retrieved is not None
        assert retrieved.step_type == "custom_parser"

    def test_duplicate_registration_raises_error(self) -> None:
        """Registering an existing step type without allow_override raises DuplicateStepRegistrationError."""
        reg = StepRegistry()
        s1 = StepRegistration(
            step_type="duplicate_step",
            version="1.0.0",
            capability=CapabilityClassification.VALIDATION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=lambda inputs, ctx: {},
        )
        reg.register(s1)

        s2 = StepRegistration(
            step_type="duplicate_step",
            version="1.1.0",
            capability=CapabilityClassification.VALIDATION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=lambda inputs, ctx: {},
        )
        with pytest.raises(DuplicateStepRegistrationError) as exc_info:
            reg.register(s2)
        assert "is already registered" in str(exc_info.value)

        # Allowed with allow_override=True
        reg.register(s2, allow_override=True)
        assert reg.get_or_raise("duplicate_step").version == "1.1.0"

    def test_unregistered_step_raises_error(self) -> None:
        """Requesting an unregistered step raises UnregisteredStepTypeError."""
        reg = StepRegistry()
        with pytest.raises(UnregisteredStepTypeError) as exc_info:
            reg.get_or_raise("non_existent_capability")
        assert "is not registered in the Workflow StepRegistry" in str(exc_info.value)
