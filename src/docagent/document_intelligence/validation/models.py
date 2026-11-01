"""Validation and Result Classification Models for DocAgent (Phase 2C).

Defines explicit result classification semantics (EXTRACTED, CALCULATED, INFERRED,
CORRECTED, UNVERIFIED) and structured models for layered verification reports.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ResultClassification(StrEnum):
    """Explicit epistemological status of an extracted fact, entity, or value.

    - EXTRACTED: Directly obtained from source content with coordinates/bounding boxes.
    - CALCULATED: Derived through a reproducible deterministic calculation.
    - INFERRED: Interpreted or synthesized from source evidence (e.g. LLM or heuristic).
    - CORRECTED: Modified through a documented correction or schema repair process.
    - UNVERIFIED: Not yet sufficiently validated against source evidence.
    """

    EXTRACTED = "extracted"
    CALCULATED = "calculated"
    INFERRED = "inferred"
    CORRECTED = "corrected"
    UNVERIFIED = "unverified"


class ValidationLayer(StrEnum):
    """The specific validation boundary responsible for a verification check."""

    SOURCE_GROUNDING = "source_grounding"
    EXTRACTION = "extraction"
    SEMANTIC_TYPE = "semantic_type"
    MATHEMATICAL = "mathematical"
    CROSS_DOCUMENT = "cross_document"
    HUMAN = "human"


class ValidationSeverity(StrEnum):
    """Severity of a detected validation issue."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class ValidationStatus(StrEnum):
    """Overall validation status of a document, section, table, or value."""

    VALID = "valid"
    WARNING = "warning"
    INVALID = "invalid"


class ValidationIssue(BaseModel):
    """Structured record of a single validation discrepancy or warning."""

    model_config = ConfigDict(frozen=True)

    layer: ValidationLayer
    severity: ValidationSeverity
    code: str = Field(description="Machine-readable error/warning code (e.g. 'ERR_INVALID_BBOX')")
    message: str = Field(description="Human-readable explanation of the validation issue")
    evidence_ref: str | None = Field(default=None, description="Affected evidence reference")
    field_name: str | None = Field(default=None, description="Affected field or element ID")


class ValidationReport(BaseModel):
    """Comprehensive layered verification report for a Canonical Document Object."""

    model_config = ConfigDict(frozen=True)

    overall_status: ValidationStatus = ValidationStatus.VALID
    total_checks: int = Field(default=0, ge=0)
    passed_checks: int = Field(default=0, ge=0)
    failed_checks: int = Field(default=0, ge=0)
    warning_checks: int = Field(default=0, ge=0)
    issues: list[ValidationIssue] = Field(default_factory=list)
    validated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def is_valid(self) -> bool:
        """Convenience property: True if no error-level validation issues exist."""
        return self.overall_status in (ValidationStatus.VALID, ValidationStatus.WARNING)
