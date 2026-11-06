# DocAgent — Canonical Document Object (CDO v1.2) Schema Design

**Document Reference:** `docs/blueprint/CDO_SCHEMA_DESIGN.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Approved Schema Specification  
**Date:** 2026-11-06  
**Context:** Domain-Neutral 4-Layer Canonical Document Representation

---

## 1. Architectural Principles & Philosophy

The Canonical Document Object (CDO) is the authoritative, lossless internal representation of an ingested document in DocAgent. 

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture) and [ADR-0030](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding), the CDO v1.2 design adheres to four foundational axioms:

1. **Domain Neutrality:** The core CDO schema models universal document concepts (pages, bounding boxes, text fragments, paragraphs, tables, rows, columns, blank cells, reading order). It contains **no hardcoded legal, financial, or regulatory entities**. Domain-specific structures are attached through a typed annotation mechanism.
2. **Four-Layer Decoupling:**
   - **Layer A (Source Evidence):** Exact raw extracted strings, original case, coordinates, and processor provenance.
   - **Layer B (Reconstructed Document):** Original 2D and reading hierarchy required to faithfully reconstruct the page.
   - **Layer C (Derived Data):** Normalized, typed, or parsed facts (numbers, dates, currencies) referencing Layer A.
   - **Layer D (Interpretation):** Domain-specific findings, clause analyses, and observations referencing Layers A and B.
3. **Immutability by Default:** Source evidence (Layer A) and structural reconstruction (Layer B) are immutable once validated. Downstream reasoning or corrections never mutate raw text in place; they create versioned revisions or derived annotations.
4. **Zero-Normalization Loss:** Empty cells are explicitly preserved as `is_blank=True`. Raw string representations are never replaced with parsed floating-point numbers or ISO dates.

---

## 2. Four-Layer Domain-Neutral Architecture

```mermaid
classDiagram
    class CanonicalDocumentObject {
        +DocumentIdentity identity
        +DocumentMetadata metadata
        +CDOSourceEvidence evidence
        +CDOReconstructedDocument reconstruction
        +CDODerivedData derived_data
        +CDOInterpretation interpretation
        +ValidationReport validation_report
        +list~ProcessingHistoryEntry~ processing_history
    }

    class CDOSourceEvidence {
        +dict~str, EvidenceFragment~ fragments
        +str content_hash
        +int total_fragments
        +get_fragment(evidence_id) EvidenceFragment
    }

    class EvidenceFragment {
        +str evidence_id
        +int page_number
        +str raw_text
        +BoundingBox bbox
        +list~WordBox~ word_boxes
        +str extraction_method
        +str processor_name
        +str processor_version
        +float confidence
        +list~str~ uncertainty_flags
    }

    class CDOReconstructedDocument {
        +list~CDOPage~ pages
        +list~DocumentSection~ sections
        +list~CDOTable~ tables
        +list~CDOFigure~ figures
        +list~DocumentSequenceElement~ reading_sequence
    }

    class CDOTable {
        +str table_id
        +int page_number
        +BoundingBox bbox
        +int row_count
        +int col_count
        +list~CDOTableCell~ cells
        +list~str~ headers
        +str caption_evidence_ref
        +list~str~ footnote_evidence_refs
    }

    class CDOTableCell {
        +str cell_id
        +int row_index
        +int col_index
        +int row_span
        +int col_span
        +str raw_text
        +bool is_blank
        +bool is_header
        +bool is_merged
        +str merged_origin_cell_id
        +list~str~ evidence_refs
        +BoundingBox bbox
    }

    class CDODerivedData {
        +list~NormalizedValue~ values
        +list~ExtractedEntity~ entities
        +list~EntityRelationship~ relationships
    }

    class NormalizedValue {
        +str value_id
        +ValueType value_type
        +float normalized_number
        +str currency
        +str unit
        +str standardized_date
        +list~str~ evidence_refs
        +VerificationStatus status
    }

    class CDOInterpretation {
        +ClassificationProfile classification
        +list~DomainAnnotation~ annotations
        +list~AnalyticalFinding~ findings
        +list~InconsistencyReport~ inconsistencies
    }

    class DomainAnnotation {
        +str annotation_id
        +str domain
        +str annotation_type
        +list~str~ target_element_ids
        +list~str~ evidence_refs
        +float confidence
        +VerificationStatus status
        +dict payload
    }

    CanonicalDocumentObject *-- CDOSourceEvidence : Layer A
    CanonicalDocumentObject *-- CDOReconstructedDocument : Layer B
    CanonicalDocumentObject *-- CDODerivedData : Layer C
    CanonicalDocumentObject *-- CDOInterpretation : Layer D
    CDOSourceEvidence *-- EvidenceFragment
    CDOReconstructedDocument *-- CDOTable
    CDOTable *-- CDOTableCell
    CDODerivedData *-- NormalizedValue
    CDOInterpretation *-- DomainAnnotation
```

---

## 3. Detailed Layer Specifications & Pydantic Contracts

### 3.1 Layer A: Source Evidence Layer (`CDOSourceEvidence`)

The Source Evidence Layer is the bedrock of document truthfulness. It records every raw text segment extracted by underlying vector or raster engines with exact byte and geometric coordinates:

```python
from enum import StrEnum
from pydantic import BaseModel, ConfigDict, Field
from docagent.document_intelligence.extraction.models import BoundingBox


class WordBox(BaseModel):
    """Word-level or token-level bounding box with confidence."""
    model_config = ConfigDict(frozen=True)

    text: str
    bbox: BoundingBox
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class EvidenceFragment(BaseModel):
    """Authoritative source evidence atom preserving exact original text and layout."""
    model_config = ConfigDict(frozen=True)

    evidence_id: str = Field(description="Stable URI e.g. 'doc:0e13ec#p1_frag_0042'")
    page_number: int = Field(ge=1, description="1-based page number")
    raw_text: str = Field(description="Exact immutable extracted text with original casing, whitespace, and linebreaks")
    bbox: BoundingBox = Field(description="72 DPI PDF point coordinates [l, b, r, t]")
    word_boxes: list[WordBox] = Field(default_factory=list, description="Optional word-level bounding boxes")
    extraction_method: str = Field(description="native_pdf, tesseract_ocr, surya_layout, marker")
    processor_name: str = Field(description="Name of engine e.g. 'pdfium', 'tesseract'")
    processor_version: str = Field(default="1.0.0")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    uncertainty_flags: list[str] = Field(
        default_factory=list,
        description="Ambiguity indicators e.g. ['low_ocr_confidence', 'skewed_text', 'clipped_bbox']"
    )


class CDOSourceEvidence(BaseModel):
    """Container for all immutable source evidence fragments in the document."""
    model_config = ConfigDict(frozen=True)

    fragments: dict[str, EvidenceFragment] = Field(
        default_factory=dict, description="Map of evidence_id -> EvidenceFragment"
    )
    content_hash: str = Field(description="SHA-256 hash of raw document bytes")
    total_fragments: int = Field(default=0, ge=0)

    def get_fragment(self, evidence_id: str) -> EvidenceFragment | None:
        return self.fragments.get(evidence_id)
```

### 3.2 Layer B: Reconstructed Document Layer (`CDOReconstructedDocument`)

The Reconstructed Document Layer represents the physical and logical structure needed to render the faithful reconstructed page in the right-hand workspace pane:

```python
class SequenceElementType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"
    FIGURE = "figure"
    HEADER = "header"
    FOOTER = "footer"
    CAPTION = "caption"
    FOOTNOTE = "footnote"


class DocumentSequenceElement(BaseModel):
    """An element in the faithful reading order of a reconstructed page."""
    model_config = ConfigDict(frozen=True)

    element_id: str
    page_number: int = Field(ge=1)
    element_type: SequenceElementType
    reading_order: int = Field(ge=0, description="0-based sequence index within the page")
    raw_text: str = Field(default="", description="Source text for prose elements")
    heading_level: int | None = Field(default=None, ge=1, le=6)
    table_id: str | None = None
    figure_id: str | None = None
    evidence_refs: list[str] = Field(default_factory=list, description="References to Layer A evidence_ids")
    bbox: BoundingBox | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOTableCell(BaseModel):
    """Individual cell in a reconstructed 2D table grid, preserving blanks and spans."""
    model_config = ConfigDict(frozen=True)

    cell_id: str
    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    raw_text: str = Field(description="Exact raw text. Blank cells have empty string ''")
    is_blank: bool = Field(default=False, description="Explicit flag: True if cell has no text content")
    is_header: bool = Field(default=False, description="True if cell represents a header row or column")
    is_merged: bool = Field(default=False, description="True if cell is part of a multi-column/row merge")
    merged_origin_cell_id: str | None = Field(default=None, description="Anchor cell ID if merged")
    evidence_refs: list[str] = Field(default_factory=list, description="References to Layer A evidence_ids")
    bbox: BoundingBox | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOTable(BaseModel):
    """Reconstructed 2D tabular region with complete row/column geometry."""
    model_config = ConfigDict(frozen=True)

    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    row_count: int = Field(ge=0)
    col_count: int = Field(ge=0)
    cells: list[CDOTableCell] = Field(default_factory=list)
    headers: list[str] = Field(default_factory=list)
    caption_evidence_ref: str | None = None
    footnote_evidence_refs: list[str] = Field(default_factory=list)
    reading_order: int = Field(default=0, ge=0)
    extraction_status: str = "EXTRACTED"
    extraction_method: str = "enhanced_table_reconstructor"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOPage(BaseModel):
    """Reconstructed page structure with geometry, margins, and sequence elements."""
    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    rotation: int = 0
    modality: str = Field(default="digital", description="digital, scanned, mixed")
    header_margin_pts: float = Field(default=72.0)
    footer_margin_pts: float = Field(default=72.0)
    column_count: int = Field(default=1, ge=1)
    sequence_element_ids: list[str] = Field(default_factory=list)
    table_ids: list[str] = Field(default_factory=list)
    figure_ids: list[str] = Field(default_factory=list)
    provenance_strategy: str = Field(default="clean_digital")
    fidelity_score: float = Field(default=1.0, ge=0.0, le=1.0)
    quality_warnings: list[str] = Field(default_factory=list)


class CDOReconstructedDocument(BaseModel):
    """The complete logical and physical reconstruction of the original document."""
    model_config = ConfigDict(frozen=True)

    pages: list[CDOPage] = Field(default_factory=list)
    elements: dict[str, DocumentSequenceElement] = Field(default_factory=dict)
    tables: dict[str, CDOTable] = Field(default_factory=dict)
    total_pages: int = Field(default=0, ge=0)
    total_tables: int = Field(default=0, ge=0)
```

### 3.3 Layer C: Derived Data Layer (`CDODerivedData`)

The Derived Data Layer holds normalized, typed data extracted from the document. It allows mathematical and search operations without corrupting the source text in Layer A or Layer B:

```python
class ValueType(StrEnum):
    NUMERIC = "numeric"
    MONETARY = "monetary"
    PERCENTAGE = "percentage"
    DATE = "date"
    PERIOD = "period"
    RATIO = "ratio"


class VerificationStatus(StrEnum):
    EXTRACTED = "EXTRACTED"      # Directly parsed from evidence
    CALCULATED = "CALCULATED"    # Derived via mathematical formula
    INFERRED = "INFERRED"        # Synthesized or reasoned by AI
    CORRECTED = "CORRECTED"      # Corrected via human review or active QA
    UNVERIFIED = "UNVERIFIED"    # Extracted with high ambiguity; requires caution


class NormalizedValue(BaseModel):
    """Structured, normalized quantitative metric strictly linked to source evidence."""
    model_config = ConfigDict(frozen=True)

    value_id: str
    value_type: ValueType
    raw_text_snippet: str = Field(description="Exact snippet as seen in source")
    normalized_number: float | None = None
    currency: str | None = None
    unit: str | None = None
    standardized_date: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    evidence_refs: list[str] = Field(description="References to Layer A evidence_ids")
    status: VerificationStatus = VerificationStatus.EXTRACTED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDODerivedData(BaseModel):
    """Normalized facts, values, and entities derived from the reconstructed document."""
    model_config = ConfigDict(frozen=True)

    values: list[NormalizedValue] = Field(default_factory=list)
    metadata_facts: dict[str, Any] = Field(default_factory=dict)
```

### 3.4 Layer D: Domain Interpretation Layer (`CDOInterpretation`)

The Interpretation Layer hosts domain-specific annotations (legal, financial, regulatory, corporate) using a **domain-neutral typed annotation container**. No domain schemas are hardcoded into the top-level CDO:

```python
class DomainAnnotation(BaseModel):
    """Domain-neutral typed annotation representing domain findings and interpretations."""
    model_config = ConfigDict(frozen=True)

    annotation_id: str
    domain: str = Field(description="e.g. 'legal', 'financial', 'corporate', 'compliance'")
    annotation_type: str = Field(description="e.g. 'legal_clause', 'balance_sheet_item', 'risk_indicator'")
    title: str = Field(default="")
    target_element_ids: list[str] = Field(default_factory=list, description="IDs of Layer B elements annotated")
    evidence_refs: list[str] = Field(default_factory=list, description="IDs of Layer A evidence fragments")
    status: VerificationStatus = VerificationStatus.INFERRED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Domain-specific payload structured according to domain schemas"
    )


class InconsistencyReport(BaseModel):
    """Record of contradictory facts, numerical variances, or textual conflicts."""
    model_config = ConfigDict(frozen=True)

    inconsistency_id: str
    domain: str
    description: str
    severity: str = "WARNING"  # INFO, WARNING, CRITICAL
    source_element_ids: list[str] = Field(default_factory=list)
    conflicting_element_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class CDOInterpretation(BaseModel):
    """Domain-specific analytical findings, classifications, and annotations."""
    model_config = ConfigDict(frozen=True)

    primary_domain: str = Field(default="general")
    document_type: str = Field(default="document")
    subtype: str | None = None
    classification_confidence: float = 1.0
    annotations: list[DomainAnnotation] = Field(default_factory=list)
    inconsistencies: list[InconsistencyReport] = Field(default_factory=list)
    analytical_summary: str | None = None

    def get_annotations_by_domain(self, domain: str) -> list[DomainAnnotation]:
        return [a for a in self.annotations if a.domain == domain]

    def get_annotations_by_type(self, annotation_type: str) -> list[DomainAnnotation]:
        return [a for a in self.annotations if a.annotation_type == annotation_type]
```

### 3.5 Top-Level Aggregate: `CanonicalDocumentObject` (v1.2.0)

```python
class CanonicalDocumentObject(BaseModel):
    """Authoritative top-level Canonical Document Object (CDO v1.2.0)."""
    model_config = ConfigDict(frozen=True)

    identity: DocumentIdentity
    metadata: DocumentMetadata
    evidence: CDOSourceEvidence                # Layer A
    reconstruction: CDOReconstructedDocument    # Layer B
    derived_data: CDODerivedData                # Layer C
    interpretation: CDOInterpretation          # Layer D
    validation_report: Any | None = None
    processing_history: list[dict[str, Any]] = Field(default_factory=list)
    revision_number: int = Field(default=1, ge=1)
    schema_version: str = Field(default="1.2.0")

    @property
    def document_id(self) -> str:
        return self.identity.document_id

    @property
    def total_pages(self) -> int:
        return self.reconstruction.total_pages
```

---

## 4. Immutability, Provenance, and Versioning Specification

### 4.1 Immutability Contract
- All models configure Pydantic `model_config = ConfigDict(frozen=True)`.
- In-place mutation of fields (`cdo.evidence = ...`) raises `ValidationError`.
- Transformations that add interpretations or corrections produce a **new revision** using `model_copy(update={...})`.

### 4.2 Revision & Provenance Model
When a document is re-processed, escalated, or corrected:
1. `revision_number` increments monotonically (`rev_1` -> `rev_2`).
2. `parent_cdo_hash` records the SHA-256 hash of the preceding revision.
3. Revisions are persisted as immutable JSON files in content-addressed storage:
   `data/processed/{doc_id}/cdo_rev_{N}.json`
4. Relational database table `canonical_document_records` in SQLite tracks current active revision and historic revision timestamps.

### 4.3 Provenance Traceability
Every derived or interpreted finding maintains an unbroken provenance path:
```
Raw PDF Bytes (SHA-256)
  └── EvidenceFragment (evidence_id: "doc:abc#p1_frag_12", bbox: [54, 720, 310, 742])
        └── CDOTableCell (cell_id: "tbl1_r3_c2", raw_text: "28,871")
              └── NormalizedValue (value_id: "val_01", normalized_number: 28871.0, currency: "INR")
                    └── DomainAnnotation (annotation_id: "fin_rev_ops", type: "revenue_from_operations")
```

---

## 5. Minimum Viable Schema Justification

To prevent over-engineering, every field in CDO v1.2 is justified against product requirements:

| Proposed Field / Container | Justification & Product Requirement | Consequence if Omitted |
| :--- | :--- | :--- |
| `EvidenceFragment.raw_text` | Non-negotiable requirement for zero silent normalization and exact text auditability. | Silent normalization corrupts legal clauses and financial terms. |
| `EvidenceFragment.bbox` | Required for bidirectional left-right viewer highlight clicking. | UI cannot highlight source PDF when user clicks extracted elements. |
| `EvidenceFragment.uncertainty_flags` | Required to disclose unreadable/ambiguous text rather than inventing it. | Silent hallucination of degraded scan text. |
| `CDOTableCell.is_blank` | Required to preserve table column alignment when financial cells are empty. | Table rows collapse, shifting numerical values into wrong columns. |
| `CDOTableCell.col_span` / `row_span` | Required to faithfully represent subheaders and financial statement hierarchies. | Multi-column balance sheet headers misalign. |
| `DocumentSequenceElement.reading_order`| Required to guarantee correct logical sequence in multi-column layouts. | Text read across columns horizontally, producing nonsensical prose. |
| `DomainAnnotation.payload` | Enables legal and financial reasoning without hardcoding domain schemas into core CDO. | Core schema becomes coupled to legal or financial terminology. |

---

## 6. Schema Migration & Backward Compatibility Strategy

DocAgent contains existing CDO v1.1.0 JSON records generated during Phase 2 testing. CDO v1.2 guarantees 100% backward compatibility via an automatic up-converter:

### Up-Conversion Algorithm (`CDOMigrationAdapter`)
When an older CDO v1.1.0 record is loaded:
1. If `schema_version == "1.1.0"`:
   - Construct `Layer A` (`CDOSourceEvidence`) by iterating over existing `pages[*].blocks` and creating synthetic `EvidenceFragment` entries.
   - Construct `Layer B` (`CDOReconstructedDocument`) by mapping existing `cdo.tables` and `cdo.pages` into the new structural layout containers, setting `is_blank = (len(cell.text.strip()) == 0)`.
   - Populate `Layer C` (`CDODerivedData`) from existing `cdo.values`.
   - Populate `Layer D` (`CDOInterpretation`) from existing `cdo.classification`.
2. Output a valid, frozen CDO v1.2 instance.
3. Existing API endpoints (`GET /api/v1/documents/{id}/cdo`) continue to serve the top-level schema without breaking existing consumers.
