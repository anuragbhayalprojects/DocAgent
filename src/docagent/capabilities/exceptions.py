"""Exception Definitions for the DocAgent Unified Capability Catalog."""

from typing import Any


class CapabilityCatalogError(Exception):
    """Base exception for all capability catalog errors."""

    def __init__(
        self,
        message: str,
        code: str = "CAPABILITY_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class CapabilityNotFoundError(CapabilityCatalogError):
    """Raised when a requested capability identifier is not found in the catalog."""

    def __init__(self, capability_id: str, available: list[str] | None = None) -> None:
        msg = f"Capability '{capability_id}' not found in catalog."
        details: dict[str, Any] = {"capability_id": capability_id}
        if available:
            details["available_capabilities"] = available
            msg += f" Available candidates: {available[:10]}"
        super().__init__(msg, code="CAPABILITY_NOT_FOUND", details=details)


class DuplicateCapabilityError(CapabilityCatalogError):
    """Raised when attempting to register a capability with an already existing identifier."""

    def __init__(self, capability_id: str) -> None:
        super().__init__(
            f"Capability '{capability_id}' is already registered in the catalog.",
            code="DUPLICATE_CAPABILITY",
            details={"capability_id": capability_id},
        )


class CapabilityValidationError(CapabilityCatalogError):
    """Raised when a capability descriptor fails schema validation or invariants."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(
            f"Capability validation error: {message}",
            code="CAPABILITY_VALIDATION_ERROR",
            details={"errors": errors or []},
        )


class ParameterBindingError(CapabilityCatalogError):
    """Raised when proposed execution parameters fail validation against a capability schema."""

    def __init__(
        self,
        capability_id: str,
        message: str,
        missing: list[str] | None = None,
        invalid: list[str] | None = None,
    ) -> None:
        details = {
            "capability_id": capability_id,
            "missing_parameters": missing or [],
            "invalid_parameters": invalid or [],
        }
        super().__init__(
            f"Parameter binding failed for capability '{capability_id}': {message}",
            code="PARAMETER_BINDING_ERROR",
            details=details,
        )


class PrerequisiteNotMetError(CapabilityCatalogError):
    """Raised when a capability's declared prerequisites are not met."""

    def __init__(self, capability_id: str, unmet_prerequisites: list[str]) -> None:
        super().__init__(
            f"Prerequisites not met for capability '{capability_id}': {unmet_prerequisites}",
            code="PREREQUISITE_NOT_MET",
            details={
                "capability_id": capability_id,
                "unmet_prerequisites": unmet_prerequisites,
            },
        )


class IncompatibleCapabilityError(CapabilityCatalogError):
    """Raised when a capability is incompatible with the requested document format or type."""

    def __init__(self, capability_id: str, reason: str) -> None:
        super().__init__(
            f"Capability '{capability_id}' is incompatible: {reason}",
            code="INCOMPATIBLE_CAPABILITY",
            details={"capability_id": capability_id, "reason": reason},
        )
