"""Canonical Document Object (CDO) v1 Domain Models for DocAgent (Phase 2C).

Defines the centralized, versioned, extensible Pydantic representation for
document understanding, structural layout, semantic classification, entities,
values, and evidence-grounded provenance.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionMethod,
    ExtractionStatus,
    FigureType,
    TableCell,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationReport,
    ValidationStatus,
)

CDO_SCHEMA_VERSION = "1.1.0"
CDO_PROCESSING_VERSION = "2.4.0"


class EntityType(StrEnum):
    """Semantic classification of named entities."""

    PERSON = "person"
    ORGANIZATION = "organization"
    COMPANY = "company"
    GOVERNMENT_BODY = "government_body"
    REGULATOR = "regulator"
    PRODUCT = "product"
    SERVICE = "service"
    FINANCIAL_INSTRUMENT = "financial_instrument"
    LOCATION = "location"
    OTHER = "other"


class RelationType(StrEnum):
    """Semantic typed relationships between extracted entities."""

    OWNS = "owns"
    CONTROLS = "controls"
    INVESTS_IN = "invests_in"
    SUBSIDIARY_OF = "subsidiary_of"
    DIRECTOR_OF = "director_of"
    PARTY_TO = "party_to"
    REPORTS_TO = "reports_to"
    ASSOCIATED_WITH = "associated_with"
    CUSTOM = "custom"


class ValueType(StrEnum):
    """Classification of quantitative and structured values."""

    NUMERIC = "numeric"
    MONETARY = "monetary"
    PERCENTAGE = "percentage"
    DATE = "date"
    PERIOD = "period"
    RATIO = "ratio"
    TEXT = "text"


# ============================================================================
# A. Document Identity
# ============================================================================


class DocumentIdentity(BaseModel):
    """Technical and tracking identity of the ingested document."""

    model_config = ConfigDict(frozen=True)

    document_id: str = Field(description="Unique stable document identifier")
    original_filename: str = Field(description="Original uploaded or ingested filename")
    content_hash: str = Field(description="SHA-256 hash of original file content")
    mime_type: str = Field(default="application/pdf", description="MIME type")
    detected_format: str = Field(default="pdf", description="Technical file format")
    file_size_bytes: int = Field(default=0, ge=0)
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    storage_ref: str = Field(default="", description="Path or storage URI for raw file")
    schema_version: str = Field(default=CDO_SCHEMA_VERSION)
    processing_version: str = Field(default=CDO_PROCESSING_VERSION)
    overall_status: ExtractionStatus = Field(default=ExtractionStatus.SUCCESS)


# ============================================================================
# B. Document Metadata
# ============================================================================


class ExtractedDate(BaseModel):
    """Relevant date extracted from the document header or text."""

    model_config = ConfigDict(frozen=True)

    date_type: str = Field(description="e.g. 'filing_date', 'effective_date', 'financial_year_end'")
    raw_text: str
    iso_date: str | None = None
    confidence: float | None = None
    evidence_ref: str | None = None


class PeriodInfo(BaseModel):
    """Financial, regulatory, or operational reporting period."""

    model_config = ConfigDict(frozen=True)

    period_type: str = Field(default="fiscal_year", description="'fiscal_year', 'quarter', 'month'")
    start_date: str | None = None
    end_date: str | None = None
    fiscal_year: str | None = None
    quarter: str | None = None
    raw_text: str | None = None


class DocumentMetadata(BaseModel):
    """Business, legal, and operational metadata of the document."""

    model_config = ConfigDict(frozen=True)

    title: str | None = None
    document_type: str = Field(default="general.other_unknown")
    subtype: str | None = None
    domain: str = Field(default="general")
    jurisdiction: str | None = None
    issuing_entity: str | None = None
    author: str | None = None
    relevant_dates: list[ExtractedDate] = Field(default_factory=list)
    reporting_period: PeriodInfo | None = None
    currency: str | None = None
    units: str | None = None
    language: str = Field(default="en")
    confidence: float | None = None
    evidence_ref: str | None = None


# ============================================================================
# C. Classification
# ============================================================================


class ClassificationLabel(BaseModel):
    """Taxonomic classification label with confidence and evidence grounding."""

    model_config = ConfigDict(frozen=True)

    taxonomy_id: str = Field(description="e.g. 'financial.annual_report'")
    domain: str = Field(description="e.g. 'financial'")
    document_type: str = Field(description="e.g. 'annual_report'")
    subtype: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_ref: str | None = None
    method: str = Field(default="deterministic_rule")


class SegmentClassification(BaseModel):
    """Classification for a bounded page or block range within a bundled document."""

    model_config = ConfigDict(frozen=True)

    segment_id: str
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    label: ClassificationLabel
    title: str | None = None
    block_ids: list[str] = Field(default_factory=list)


class DocumentClassification(BaseModel):
    """Comprehensive multi-label and segment-level classification profile."""

    model_config = ConfigDict(frozen=True)

    primary_label: ClassificationLabel
    secondary_labels: list[ClassificationLabel] = Field(default_factory=list)
    page_classifications: dict[int, list[ClassificationLabel]] = Field(default_factory=dict)
    segment_classifications: list[SegmentClassification] = Field(default_factory=list)
    is_mixed_document: bool = False
    classification_method: str = "deterministic_rule"
    taxonomy_version: str = "2.0.0"


# ============================================================================
# D. Page Representation
# ============================================================================


class CDOPage(BaseModel):
    """Canonical representation of an individual document page."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    rotation: int = 0
    modality: DocumentModality = DocumentModality.DIGITAL
    provenance: ExtractionMethod = ExtractionMethod.NATIVE_PDF
    status: str = "success"
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reading_order_blocks: list[str] = Field(default_factory=list)
    classification: list[ClassificationLabel] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    geometry: dict[str, Any] | None = None
    layout_regions: list[dict[str, Any]] = Field(default_factory=list)
    visual_hierarchy: dict[str, Any] | None = None
    processing_plan: dict[str, Any] | None = None
    quality_assessment: dict[str, Any] | None = None
    evidence_ref: str


# ============================================================================
# E. Structural Elements
# ============================================================================


class DocumentSection(BaseModel):
    """Hierarchical section within the document."""

    model_config = ConfigDict(frozen=True)

    section_id: str
    title: str
    level: int = Field(default=1, ge=1, le=6)
    page_range: tuple[int, int]
    block_ids: list[str] = Field(default_factory=list)
    parent_section_id: str | None = None
    subsections: list[str] = Field(default_factory=list)
    evidence_ref: str
    classification_label: str | None = None


class HeadingElement(BaseModel):
    """Heading element with level and text."""

    model_config = ConfigDict(frozen=True)

    heading_id: str
    page_number: int
    text: str
    level: int = Field(default=1, ge=1, le=6)
    bbox: BoundingBox
    evidence_ref: str


class ClauseElement(BaseModel):
    """Legal or corporate clause."""

    model_config = ConfigDict(frozen=True)

    clause_id: str
    section_id: str | None = None
    page_number: int
    clause_number: str | None = None  # e.g. "Section 4.2(a)"
    title: str | None = None
    text: str
    bbox: BoundingBox
    evidence_ref: str


class DocumentStructure(BaseModel):
    """Hierarchical layout and structural breakdown of the document."""

    model_config = ConfigDict(frozen=True)

    sections: list[DocumentSection] = Field(default_factory=list)
    headings: list[HeadingElement] = Field(default_factory=list)
    clauses: list[ClauseElement] = Field(default_factory=list)
    paragraphs_count: int = Field(default=0, ge=0)
    lists_count: int = Field(default=0, ge=0)
    captions_count: int = Field(default=0, ge=0)
    footnotes_count: int = Field(default=0, ge=0)


# ============================================================================
# F. Tables
# ============================================================================


class CDOTable(BaseModel):
    """Canonical representation of an extracted table with cell coordinates and metadata."""

    model_config = ConfigDict(frozen=True)

    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    row_count: int = Field(default=0, ge=0)
    col_count: int = Field(default=0, ge=0)
    headers: list[str] = Field(default_factory=list)
    cells: list[TableCell] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    footnotes: list[str] = Field(default_factory=list)
    continuation_of_table_id: str | None = None
    continued_in_table_id: str | None = None
    is_multi_page: bool = False
    is_borderless: bool = False
    ruling_lines: list[dict[str, Any]] = Field(default_factory=list)
    column_alignments: list[dict[str, Any]] = Field(default_factory=list)
    units: str | None = None
    period: str | None = None
    extraction_method: str = "rule_based"
    confidence: float | None = None
    evidence_ref: str
    csv_repr: str | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID


# ============================================================================
# G. Figures and Charts
# ============================================================================


class CDOFigure(BaseModel):
    """Canonical representation of an extracted figure or chart."""

    model_config = ConfigDict(frozen=True)

    figure_id: str
    page_number: int = Field(ge=1)
    figure_type: FigureType = FigureType.IMAGE
    bbox: BoundingBox
    artifact_path: str | None = None
    content_hash: str | None = None
    is_chart_candidate: bool = False
    extracted_data: dict[str, Any] | None = None
    caption: str | None = None
    confidence: float | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID


# ============================================================================
# H. Entities and Relationships
# ============================================================================


class EntityMention(BaseModel):
    """Specific occurrence of an entity grounded in source coordinates."""

    model_config = ConfigDict(frozen=True)

    mention_id: str
    page_number: int
    bbox: BoundingBox
    text: str
    evidence_ref: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOEntity(BaseModel):
    """Unique recognized entity with linked grounded mentions and aliases."""

    model_config = ConfigDict(frozen=True)

    entity_id: str
    name: str
    entity_type: EntityType = EntityType.ORGANIZATION
    mentions: list[EntityMention] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)
    result_classification: ResultClassification = ResultClassification.EXTRACTED


class CDORelationship(BaseModel):
    """Grounded semantic relationship between two entities."""

    model_config = ConfigDict(frozen=True)

    relationship_id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: RelationType = RelationType.ASSOCIATED_WITH
    evidence_ref: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    result_classification: ResultClassification = ResultClassification.EXTRACTED


# ============================================================================
# I. Extracted Values
# ============================================================================


class ExtractedValue(BaseModel):
    """Quantitative, monetary, or temporal fact extracted with provenance."""

    model_config = ConfigDict(frozen=True)

    value_id: str
    raw_text: str
    normalized_value: Any = None
    value_type: ValueType = ValueType.NUMERIC
    currency: str | None = None
    unit: str | None = None
    period: str | None = None
    label_context: str | None = None
    evidence_ref: str
    extraction_method: str = "deterministic"
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    result_classification: ResultClassification = ResultClassification.EXTRACTED
    validation_status: ValidationStatus = ValidationStatus.VALID


# ============================================================================
# J. Top-Level Canonical Document Object (CDO)
# ============================================================================


class CanonicalDocumentObject(BaseModel):
    """Top-level Canonical Document Object (CDO) representing lossless document understanding."""

    model_config = ConfigDict(frozen=True)

    identity: DocumentIdentity
    metadata: DocumentMetadata
    classification: DocumentClassification
    pages: list[CDOPage] = Field(default_factory=list)
    structure: DocumentStructure = Field(default_factory=DocumentStructure)
    tables: list[CDOTable] = Field(default_factory=list)
    figures: list[CDOFigure] = Field(default_factory=list)
    entities: list[CDOEntity] = Field(default_factory=list)
    relationships: list[CDORelationship] = Field(default_factory=list)
    values: list[ExtractedValue] = Field(default_factory=list)
    validation_report: ValidationReport | None = None
    processing_history: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def document_id(self) -> str:
        """Convenience property for document ID."""
        return self.identity.document_id

    @property
    def total_pages(self) -> int:
        """Convenience property for total page count."""
        return len(self.pages)
