"""Domain Models for Report Generation in DocAgent (Phase 2D).

Defines structured, versioned representations of generated reports, sections,
tables, findings, citations, and metadata.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationStatus,
)


class ReportType(StrEnum):
    """Supported report generation types."""

    GENERAL_SUMMARY = "general_summary"
    EXTRACTION_REPORT = "extraction_report"
    FINDINGS_REPORT = "findings_report"
    ANALYTICAL_REPORT = "analytical_report"
    COMPARISON_REPORT = "comparison_report"


class ReportCitation(BaseModel):
    """Citation linking report statements back to source document evidence."""

    model_config = ConfigDict(frozen=True)

    citation_id: str = Field(description="Unique citation identifier e.g. cit_1")
    source_element_id: str = Field(description="Underlying CDO element id")
    evidence_ref: str = Field(description="Document evidence reference e.g. page:1#block_0")
    page_number: int = Field(ge=1, description="Page number where evidence appears")
    snippet: str | None = Field(default=None, description="Verbatim or summarized text snippet")


class ReportFinding(BaseModel):
    """Synthesized observation or factual finding grounded in source evidence."""

    model_config = ConfigDict(frozen=True)

    finding_id: str = Field(description="Unique finding identifier")
    title: str = Field(description="Summary title of finding")
    category: str = Field(description="Category e.g. financial.metric, legal.obligation")
    description: str = Field(description="Detailed narrative description")
    severity: str | None = Field(
        default=None, description="Severity if risk/defect e.g. high, medium, low"
    )
    evidence_refs: list[str] = Field(
        default_factory=list, description="Associated evidence references"
    )
    pages: list[int] = Field(default_factory=list, description="Pages containing finding")
    raw_value: Any = Field(default=None, description="Raw source value")
    normalized_value: Any = Field(default=None, description="Normalized typed value")
    unit: str | None = Field(default=None, description="Currency or measurement unit")
    period: str | None = Field(default=None, description="Fiscal or temporal period")
    classification: ResultClassification = Field(default=ResultClassification.EXTRACTED)
    validation_status: ValidationStatus = Field(default=ValidationStatus.VALID)


class ReportTable(BaseModel):
    """Structured tabular deliverable formatted for report presentation."""

    model_config = ConfigDict(frozen=True)

    table_id: str = Field(description="Unique table identifier")
    title: str = Field(description="Presentation title of table")
    headers: list[str] = Field(default_factory=list, description="Column headers")
    rows: list[list[str]] = Field(default_factory=list, description="2D cell rows")
    footers: list[str] = Field(default_factory=list, description="Table footers or notes")
    row_count: int = Field(default=0, ge=0)
    col_count: int = Field(default=0, ge=0)
    evidence_ref: str = Field(description="Source table evidence reference")
    page_number: int = Field(default=1, ge=1)


class ReportSection(BaseModel):
    """Structured section within a generated report."""

    model_config = ConfigDict(frozen=True)

    section_id: str = Field(description="Unique section identifier")
    title: str = Field(description="Display title of section")
    order: int = Field(ge=1, description="1-based ordering index")
    content: str = Field(description="Formatted markdown or textual content of section")
    content_json: dict[str, Any] | list[Any] | None = Field(
        default=None, description="Structured machine-readable section payload"
    )
    required: bool = Field(default=True, description="Whether section was required by template")
    element_types: list[str] = Field(
        default_factory=list, description="Types of elements included in section"
    )
    citations: list[str] = Field(
        default_factory=list, description="Citation IDs or evidence references referenced"
    )


class ReportMetadata(BaseModel):
    """Descriptive metadata for the generated report deliverable."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(description="Report title")
    author: str | None = Field(default="DocAgent", description="Generating agent or author")
    organization: str | None = Field(default=None, description="Subject organization or entity")
    document_types: list[str] = Field(default_factory=list, description="Types of source documents")
    domains: list[str] = Field(default_factory=list, description="Subject domains")
    page_count: int = Field(default=0, ge=0, description="Total source pages analyzed")
    reporting_period: str | None = Field(default=None, description="Relevant reporting period")
    custom_attributes: dict[str, Any] = Field(
        default_factory=dict, description="Arbitrary additional metadata"
    )


class GeneratedReport(BaseModel):
    """Complete, validated deliverable report model ready for export."""

    model_config = ConfigDict(frozen=True)

    report_id: str = Field(description="Unique report identifier e.g. rep_20261101_001")
    report_type: ReportType = Field(description="Classification type of report")
    template_name: str = Field(description="Name of template used")
    template_version: str = Field(default="1.0.0", description="Version of template used")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    title: str = Field(description="Presentation title of report")
    document_ids: list[str] = Field(default_factory=list, description="IDs of source CDOs")
    source_hashes: list[str] = Field(default_factory=list, description="Content hashes of sources")
    sections: list[ReportSection] = Field(
        default_factory=list, description="Ordered report sections"
    )
    tables: list[ReportTable] = Field(default_factory=list, description="Tables included in report")
    findings: list[ReportFinding] = Field(default_factory=list, description="Findings in report")
    citations: list[ReportCitation] = Field(default_factory=list, description="Evidence citations")
    metadata: ReportMetadata = Field(description="Report metadata")
    limitations: list[str] = Field(
        default_factory=list, description="Explicit boundaries and analytical limitations"
    )
    validation_summary: dict[str, Any] = Field(
        default_factory=dict, description="Pre-export validation metrics"
    )
