"""Domain models for Document Transformation (Phase 2D).

Defines structured targets, intermediate representations, and evidence-grounded
transformation artifacts derived deterministically from Canonical Document Objects (CDO).
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import BoundingBox
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationStatus,
)


class TransformationTarget(StrEnum):
    """Supported deterministic transformation target representations."""

    STRUCTURED_JSON = "structured_json"
    MARKDOWN = "markdown"
    NORMALIZED_TABLES = "normalized_tables"
    STRUCTURED_FINDINGS = "structured_findings"
    EVIDENCE_LINKED_CONTENT = "evidence_linked_content"


class TransformedFinding(BaseModel):
    """An individual structured observation or quantitative fact extracted from the CDO."""

    model_config = ConfigDict(frozen=True)

    finding_id: str
    title: str
    description: str
    category: str
    classification: ResultClassification = ResultClassification.EXTRACTED
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    validation_status: ValidationStatus = ValidationStatus.VALID
    evidence_refs: list[str] = Field(default_factory=list)
    page_numbers: list[int] = Field(default_factory=list)
    raw_source_value: Any = None
    normalized_value: Any = None
    unit: str | None = None
    period: str | None = None


class TransformedTable(BaseModel):
    """A normalized tabular matrix extracted and aligned from a CDO table."""

    model_config = ConfigDict(frozen=True)

    table_id: str
    page_number: int
    title: str | None = None
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    footers: list[str] = Field(default_factory=list)
    row_count: int = 0
    col_count: int = 0
    evidence_ref: str
    bbox: BoundingBox | None = None
    numeric_values: list[dict[str, Any]] = Field(default_factory=list)


class EvidenceLink(BaseModel):
    """Provenance cross-reference linking an extracted element to physical coordinates."""

    model_config = ConfigDict(frozen=True)

    link_id: str
    source_element_id: str
    element_type: str
    page_number: int
    bbox: BoundingBox | None = None
    evidence_ref: str
    text_snippet: str | None = None


class TransformedDocument(BaseModel):
    """Versioned, immutable output of a deterministic CDO transformation."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    source_hash: str
    target_format: TransformationTarget
    transformation_version: str = "1.0.0"
    cdo_schema_version: str = "1.0.0"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    title: str
    domain: str
    document_type: str
    content_text: str | None = None
    content_json: dict[str, Any] | None = None
    tables: list[TransformedTable] = Field(default_factory=list)
    findings: list[TransformedFinding] = Field(default_factory=list)
    evidence_links: list[EvidenceLink] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
