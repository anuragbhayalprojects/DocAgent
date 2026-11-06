# DocAgent — Canonical Document Object (CDO v1.2) Schema Design

**Document Reference:** `docs/blueprint/CDO_SCHEMA_DESIGN.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Approved Schema Specification  
**Date:** 2026-11-06  
**Context:** Domain-Neutral 4-Layer Canonical Document Representation & Phase 1A Implementation Gate

---

## 1. Architectural Principles & Philosophy

The Canonical Document Object (CDO) is the authoritative, lossless internal representation of an ingested document in DocAgent. 

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture--deep-immutability), [ADR-0030](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding), [ADR-0032](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0032-comprehensive-table-cell-state-semantics-and-grid-integrity), and [ADR-0033](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0033-lossless-cdo-migration-and-strict-asymmetric-downgrade-governance), the CDO v1.2 design adheres to four foundational axioms:

1. **Domain Neutrality:** The core CDO schema models universal document concepts (pages, bounding boxes, text fragments, paragraphs, tables, rows, columns, explicit cell states, reading order). It contains **no hardcoded legal, financial, or regulatory entities**. Domain-specific structures are attached through a typed annotation mechanism.
2. **Four-Layer Decoupling:**
   - **Layer A (Source Evidence):** Exact raw extracted strings, original casing, coordinates, and processor provenance.
   - **Layer B (Reconstructed Document):** 2D visual layout and reading hierarchy required to faithfully reconstruct the page.
   - **Layer C (Derived Data):** Normalized, typed, or parsed facts (numbers, dates, currencies) referencing Layer A evidence IDs.
   - **Layer D (Interpretation):** Domain-specific findings, clause analyses, and observations referencing Layers A and B.
3. **Deep Immutability by Default:** 
   Top-level `ConfigDict(frozen=True)` is not enough. All nested collections use immutable sequences (`tuple[T, ...]`), models forbid extra fields (`extra="forbid"`), and references cannot be mutated in place. Re-processing or corrections create versioned revisions.
4. **Zero-Normalization Loss & Explicit Cell States:** 
   Raw strings are never overwritten with normalized numbers. Empty cells are explicitly classified into verified states (`BLANK_CONFIRMED`, `UNMAPPED`, `EXTRACTION_FAILED`, `POPULATED`, `UNKNOWN`) ensuring that unmapped or failed cells never silently masquerade as blank.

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
        +tuple~dict, ...~ processing_history
        +int revision_number
        +str schema_version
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
        +tuple~WordBox, ...~ word_boxes
        +str extraction_method
        +str processor_name
        +str processor_version
        +float confidence
        +tuple~str, ...~ uncertainty_flags
    }

    class CDOReconstructedDocument {
        +tuple~CDOPage, ...~ pages
        +dict~str, DocumentSequenceElement~ elements
        +dict~str, CDOTable~ tables
        +int total_pages
        +int total_tables
    }

    class CDOTable {
        +str table_id
        +int page_number
        +BoundingBox bbox
        +int row_count
        +int col_count
        +tuple~CDOTableCell, ...~ cells
        +tuple~str, ...~ headers
        +str caption_evidence_ref
        +tuple~str, ...~ footnote_evidence_refs
        +validate_grid_geometry()
    }

    class CellState {
        <<enumeration>>
        POPULATED
        BLANK_CONFIRMED
        UNKNOWN
        UNMAPPED
        EXTRACTION_FAILED
    }

    class CDOTableCell {
        +str cell_id
        +int row_index
        +int col_index
        +int row_span
        +int col_span
        +CellState state
        +str raw_text
        +bool is_header
        +bool is_merged
        +str merged_origin_cell_id
        +tuple~str, ...~ evidence_refs
        +BoundingBox bbox
        +float confidence
        +bool is_blank
    }

    class CDODerivedData {
        +tuple~NormalizedValue, ...~ values
        +dict~str, Any~ metadata_facts
    }

    class NormalizedValue {
        +str value_id
        +ValueType value_type
        +str raw_text_snippet
        +float normalized_number
        +str currency
        +str unit
        +str standardized_date
        +tuple~str, ...~ evidence_refs
        +VerificationStatus status
    }

    class CDOInterpretation {
        +str primary_domain
        +str document_type
        +tuple~DomainAnnotation, ...~ annotations
        +tuple~InconsistencyReport, ...~ inconsistencies
    }

    class DomainAnnotation {
        +str annotation_id
        +str domain
        +str annotation_type
        +tuple~str, ...~ target_element_ids
        +tuple~str, ...~ evidence_refs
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
    CDOTableCell o-- CellState
    CDODerivedData *-- NormalizedValue
    CDOInterpretation *-- DomainAnnotation
```

---

## 3. Detailed Layer Specifications & Deep Immutability Contracts

### 3.1 Layer A: Source Evidence Layer (`CDOSourceEvidence`)

The Source Evidence Layer is the bedrock of document truthfulness. It records every raw text segment extracted by underlying vector or raster engines with exact byte and geometric coordinates:

```python
from enum import StrEnum
from typing import Any, Mapping
from pydantic import BaseModel, ConfigDict, Field
from docagent.document_intelligence.extraction.models import BoundingBox


class WordBox(BaseModel):
    """Word-level or token-level bounding box with confidence."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    bbox: BoundingBox
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class EvidenceFragment(BaseModel):
    """Authoritative source evidence atom preserving exact original text and layout."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: str = Field(description="Stable URI e.g. 'doc:0e13ec#p1_frag_0042'")
    page_number: int = Field(ge=1, description="1-based page number")
    raw_text: str = Field(description="Exact immutable extracted text with original casing, whitespace, and linebreaks")
    bbox: BoundingBox = Field(description="72 DPI PDF point coordinates [l, b, r, t]")
    word_boxes: tuple[WordBox, ...] = Field(default_factory=tuple, description="Immutable word-level bounding boxes")
    extraction_method: str = Field(description="native_pdf, tesseract_ocr, surya_layout, marker")
    processor_name: str = Field(description="Name of engine e.g. 'pdfium', 'tesseract'")
    processor_version: str = Field(default="1.0.0")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    uncertainty_flags: tuple[str, ...] = Field(
        default_factory=tuple,
        description="Ambiguity indicators e.g. ('low_ocr_confidence', 'skewed_text', 'clipped_bbox')"
    )


class CDOSourceEvidence(BaseModel):
    """Container for all immutable source evidence fragments in the document."""
    model_config = ConfigDict(frozen=True, extra="forbid")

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


class CellState(StrEnum):
    """Explicit state of a table cell in the reconstructed grid."""
    POPULATED = "POPULATED"                  # Extracted content present and backed by evidence
    BLANK_CONFIRMED = "BLANK_CONFIRMED"      # Confirmed empty cell via whitespace / cell boundary evidence
    UNKNOWN = "UNKNOWN"                      # Extraction did not evaluate or could not determine content
    UNMAPPED = "UNMAPPED"                    # Grid position exists in matrix but no token was aligned to it
    EXTRACTION_FAILED = "EXTRACTION_FAILED"  # Extraction attempted but failed (OCR error, parse timeout)


class DocumentSequenceElement(BaseModel):
    """An element in the faithful reading order of a reconstructed page."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    element_id: str
    page_number: int = Field(ge=1)
    element_type: SequenceElementType
    reading_order: int = Field(ge=0, description="0-based sequence index within the page")
    raw_text: str = Field(default="", description="Source text for prose elements")
    heading_level: int | None = Field(default=None, ge=1, le=6)
    table_id: str | None = None
    figure_id: str | None = None
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple, description="References to Layer A evidence_ids")
    bbox: BoundingBox | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOTableCell(BaseModel):
    """Individual cell in a reconstructed 2D table grid, preserving states and spans."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    cell_id: str
    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    state: CellState = Field(default=CellState.POPULATED, description="Explicit cell extraction state")
    raw_text: str = Field(default="", description="Exact raw text. Empty string for blank/unmapped cells")
    is_header: bool = Field(default=False, description="True if cell represents a header row or column")
    is_merged: bool = Field(default=False, description="True if cell is part of a multi-column/row merge")
    merged_origin_cell_id: str | None = Field(default=None, description="Anchor cell ID if merged")
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple, description="References to Layer A evidence_ids")
    bbox: BoundingBox | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @property
    def is_blank(self) -> bool:
        """Backward-compatible property: True if and only if confirmed blank."""
        return self.state == CellState.BLANK_CONFIRMED


class CDOTable(BaseModel):
    """Reconstructed 2D tabular region with complete row/column geometry and validation."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    row_count: int = Field(ge=0)
    col_count: int = Field(ge=0)
    cells: tuple[CDOTableCell, ...] = Field(default_factory=tuple)
    headers: tuple[str, ...] = Field(default_factory=tuple)
    caption_evidence_ref: str | None = None
    footnote_evidence_refs: tuple[str, ...] = Field(default_factory=tuple)
    reading_order: int = Field(default=0, ge=0)
    extraction_status: str = "EXTRACTED"
    extraction_method: str = "enhanced_table_reconstructor"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    def validate_grid_geometry(self) -> list[str]:
        """
        Validates the table grid against the 5 geometric integrity rules (ADR-0032).
        Returns a list of error descriptions (empty if valid).
        """
        errors: list[str] = []
        occupied: dict[tuple[int, int], str] = {}

        for cell in self.cells:
            # Rule 1: Coordinate bounds
            if not (0 <= cell.row_index < self.row_count):
                errors.append(f"Cell {cell.cell_id} row_index {cell.row_index} out of bounds [0, {self.row_count})")
            if not (0 <= cell.col_index < self.col_count):
                errors.append(f"Cell {cell.cell_id} col_index {cell.col_index} out of bounds [0, {self.col_count})")

            # Rule 2: Positive spans
            if cell.row_span < 1 or cell.col_span < 1:
                errors.append(f"Cell {cell.cell_id} has non-positive span: ({cell.row_span}, {cell.col_span})")

            # Rule 3: Boundary containment
            if cell.row_index + cell.row_span > self.row_count:
                errors.append(f"Cell {cell.cell_id} span exceeds row count: {cell.row_index}+{cell.row_span} > {self.row_count}")
            if cell.col_index + cell.col_span > self.col_count:
                errors.append(f"Cell {cell.cell_id} span exceeds col count: {cell.col_index}+{cell.col_span} > {self.col_count}")

            # Rule 4: Collision & Overlap Rejection
            if not cell.is_merged or cell.merged_origin_cell_id is None:
                for r in range(cell.row_index, cell.row_index + cell.row_span):
                    for c in range(cell.col_index, cell.col_index + cell.col_span):
                        if (r, c) in occupied:
                            errors.append(f"Cell overlap at ({r}, {c}) between {occupied[(r, c)]} and {cell.cell_id}")
                        else:
                            occupied[(r, c)] = cell.cell_id

        # Rule 5: Full Grid Coverage Accounting
        for r in range(self.row_count):
            for c in range(self.col_count):
                if (r, c) not in occupied:
                    errors.append(f"Unaccounted grid position at ({r}, {c}) in table {self.table_id}")

        return errors


class CDOPage(BaseModel):
    """Reconstructed page structure with geometry, margins, and sequence elements."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    rotation: int = 0
    modality: str = Field(default="digital", description="digital, scanned, mixed")
    header_margin_pts: float = Field(default=72.0)
    footer_margin_pts: float = Field(default=72.0)
    column_count: int = Field(default=1, ge=1)
    sequence_element_ids: tuple[str, ...] = Field(default_factory=tuple)
    table_ids: tuple[str, ...] = Field(default_factory=tuple)
    figure_ids: tuple[str, ...] = Field(default_factory=tuple)
    provenance_strategy: str = Field(default="clean_digital")
    fidelity_score: float = Field(default=1.0, ge=0.0, le=1.0)
    quality_warnings: tuple[str, ...] = Field(default_factory=tuple)


class CDOReconstructedDocument(BaseModel):
    """The complete logical and physical reconstruction of the original document."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    pages: tuple[CDOPage, ...] = Field(default_factory=tuple)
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
    model_config = ConfigDict(frozen=True, extra="forbid")

    value_id: str
    value_type: ValueType
    raw_text_snippet: str = Field(description="Exact snippet as seen in source")
    normalized_number: float | None = None
    currency: str | None = None
    unit: str | None = None
    standardized_date: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    evidence_refs: tuple[str, ...] = Field(description="References to Layer A evidence_ids")
    status: VerificationStatus = VerificationStatus.EXTRACTED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDODerivedData(BaseModel):
    """Normalized facts, values, and entities derived from the reconstructed document."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    values: tuple[NormalizedValue, ...] = Field(default_factory=tuple)
    metadata_facts: dict[str, Any] = Field(default_factory=dict)
```

### 3.4 Layer D: Domain Interpretation Layer (`CDOInterpretation`)

The Interpretation Layer hosts domain-specific annotations (legal, financial, regulatory, corporate) using a **domain-neutral typed annotation container**. No domain schemas are hardcoded into the top-level CDO:

```python
class DomainAnnotation(BaseModel):
    """Domain-neutral typed annotation representing domain findings and interpretations."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    annotation_id: str
    domain: str = Field(description="e.g. 'legal', 'financial', 'corporate', 'compliance'")
    annotation_type: str = Field(description="e.g. 'legal_clause', 'balance_sheet_item', 'risk_indicator'")
    title: str = Field(default="")
    target_element_ids: tuple[str, ...] = Field(default_factory=tuple, description="IDs of Layer B elements annotated")
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple, description="IDs of Layer A evidence fragments")
    status: VerificationStatus = VerificationStatus.INFERRED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Domain-specific payload structured according to domain schemas"
    )


class InconsistencyReport(BaseModel):
    """Record of contradictory facts, numerical variances, or textual conflicts."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    inconsistency_id: str
    domain: str
    description: str
    severity: str = "WARNING"  # INFO, WARNING, CRITICAL
    source_element_ids: tuple[str, ...] = Field(default_factory=tuple)
    conflicting_element_ids: tuple[str, ...] = Field(default_factory=tuple)
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple)


class CDOInterpretation(BaseModel):
    """Domain-specific analytical findings, classifications, and annotations."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    primary_domain: str = Field(default="general")
    document_type: str = Field(default="document")
    subtype: str | None = None
    classification_confidence: float = 1.0
    annotations: tuple[DomainAnnotation, ...] = Field(default_factory=tuple)
    inconsistencies: tuple[InconsistencyReport, ...] = Field(default_factory=tuple)
    analytical_summary: str | None = None

    def get_annotations_by_domain(self, domain: str) -> tuple[DomainAnnotation, ...]:
        return tuple(a for a in self.annotations if a.domain == domain)

    def get_annotations_by_type(self, annotation_type: str) -> tuple[DomainAnnotation, ...]:
        return tuple(a for a in self.annotations if a.annotation_type == annotation_type)
```

### 3.5 Top-Level Aggregate: `CanonicalDocumentObject` (v1.2.0)

```python
class CanonicalDocumentObject(BaseModel):
    """Authoritative top-level Canonical Document Object (CDO v1.2.0)."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    identity: Any
    metadata: Any
    evidence: CDOSourceEvidence                # Layer A
    reconstruction: CDOReconstructedDocument    # Layer B
    derived_data: CDODerivedData                # Layer C
    interpretation: CDOInterpretation          # Layer D
    validation_report: Any | None = None
    processing_history: tuple[dict[str, Any], ...] = Field(default_factory=tuple)
    revision_number: int = Field(default=1, ge=1)
    parent_cdo_hash: str | None = None
    schema_version: str = Field(default="1.2.0")

    # Backward-compatibility accessors for existing Python consumers
    @property
    def document_id(self) -> str:
        return getattr(self.identity, "document_id", "")

    @property
    def total_pages(self) -> int:
        return self.reconstruction.total_pages

    @property
    def pages(self) -> tuple[CDOPage, ...]:
        return self.reconstruction.pages

    @property
    def tables(self) -> tuple[CDOTable, ...]:
        return tuple(self.reconstruction.tables.values())

    @property
    def values(self) -> tuple[NormalizedValue, ...]:
        return self.derived_data.values

    @property
    def blocks(self) -> tuple[DocumentSequenceElement, ...]:
        return tuple(self.reconstruction.elements.values())
```

---

## 4. Deep Immutability, Provenance, and Versioning Specification

### 4.1 Why Top-Level `frozen=True` Is Insufficient
Setting `model_config = ConfigDict(frozen=True)` on a Pydantic model prevents direct attribute reassignment (e.g. `cdo.revision_number = 2` raises an error). However, if an internal field is a standard Python `list` or `dict`, the container remains mutable:
```python
# With list[T], this silent in-place mutation succeeds even on a frozen model!
cdo.reconstruction.pages[0].table_ids.append("injected_table")
# With tuple[T, ...], this raises TypeError: 'tuple' object has no attribute 'append'
```

### 4.2 Deep Immutability Requirements:
1. **Universal Tuple Typing:** All model sequences use `tuple[T, ...]`.
2. **Extra Fields Forbidden:** All models set `extra="forbid"` to prevent unauthorized dynamic monkey-patching.
3. **Defensive Exposure:** Accessors and methods return immutable tuples or frozen views.
4. **Append-Only Evidence:** Source fragments in Layer A cannot be modified or deleted. When corrections occur, a new `EvidenceFragment` is appended under a new `evidence_id`, and a new CDO revision is created.
5. **Versioned Corrections:** Updates produce a brand-new frozen instance via `model_copy(update={...})`, incrementing `revision_number` and linking `parent_cdo_hash`.
6. **Explicit Unit Tests:** Tests must explicitly attempt nested mutations (`append`, `pop`, `__setitem__`) and assert that `TypeError` or `ValidationError` is raised.

---

## 5. Table Cell State Semantics & Grid Integrity

### 5.1 Cell State Matrix

| `CellState` | Source Condition | Evidence Backing | Is Blank? | Downstream Handling |
| :--- | :--- | :--- | :--- | :--- |
| **`POPULATED`** | Cell contains extracted alphanumeric characters | References valid Layer A `evidence_id`s | `False` | Rendered with text; available for entity extraction. |
| **`BLANK_CONFIRMED`** | Source document physically displays an empty cell area | Supported by whitespace bounding box or grid lines | `True` | Rendered as empty cell; column alignments preserved; verified in audit. |
| **`UNKNOWN`** | Cell extraction could not be evaluated (e.g. cropped image) | None or partial bounding box | `False` | Disclosed with uncertainty warning; triggers Active QA inspection. |
| **`UNMAPPED`** | Grid position exists in $R \times C$ matrix but no token was aligned | No evidence; structural gap in extractor | `False` | **Never silently assumed blank.** Triggers Active QA Gate 4 warning. |
| **`EXTRACTION_FAILED`**| OCR engine or table parser crashed/failed on this cell | Exception log or timeout reference | `False` | Triggers Active QA Gate 4 escalation to secondary processor. |

### 5.2 Geometric Validation Rules
As defined in [ADR-0032](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0032-comprehensive-table-cell-state-semantics-and-grid-integrity), table reconstructors must execute `CDOTable.validate_grid_geometry()`. Any overlapping cells, negative spans, or unaccounted grid positions reject the table reconstruction and trigger processor escalation.

---

## 6. Migration & Multi-Boundary Compatibility Specification

### 6.1 CDO v1.1 $\to$ v1.2 Up-Conversion Specification
- **Supported Migration:** `CDOMigrationAdapter.migrate_v1_1_to_v1_2(legacy_dict) -> MigrationResult`.
- **Default Value Mappings:**
  - `pages[*].blocks` are wrapped into synthesized Layer A `EvidenceFragment` records with `extraction_method="legacy_synthetic"`, `confidence=1.0`, and `uncertainty_flags=("missing_legacy_provenance",)`.
  - Legacy table cells with `is_blank=True` are mapped to `state=CellState.BLANK_CONFIRMED`.
  - Legacy table cells with empty text `""` and `is_blank=False` are mapped to `state=CellState.UNKNOWN` (never assumed blank).
  - Legacy table cells with text are mapped to `state=CellState.POPULATED`.
  - Spans default to `row_span=1`, `col_span=1` if absent.
- **Audit Preservation:** The complete original v1.1 payload is retained verbatim in `metadata.legacy_payload_archive`.
- **Metadata Tagging:** Sets `schema_version="1.2.0"`, `migrated_from="1.1.0"`, and `migration_timestamp=ISO8601`.
- **Result Reporting:** Returns `MigrationResult(cdo=..., warnings=tuple[str, ...], errors=tuple[str, ...])`.

### 6.2 CDO v1.2 $\to$ v1.1 Downgrade Specification
- **Strict Lossless Policy:** Downgrade is permitted **if and only if it is 100% lossless**:
  1. Layer C contains zero normalized entities or relationships not expressible in v1.1.
  2. Layer D contains zero domain annotations or inconsistency reports.
  3. All table cells are strictly `POPULATED` or `BLANK_CONFIRMED` (no `UNMAPPED`, `EXTRACTION_FAILED`, or `UNKNOWN` states).
- **Fast Failure on Lossy Downgrade:** If any of the above conditions fail, `downgrade_v1_2_to_v1_1()` raises `IncompatibleSchemaDowngradeError` detailing the exact data that would be lost. **Silent dropping of information is strictly forbidden.**

### 6.3 Multi-Boundary Compatibility Contracts

```
+---------------------------------------------------------------------------------------------------+
| Boundary 1: Python Property Accessors                                                             |
| - doc.pages, doc.tables, doc.blocks, doc.document_id, doc.values work seamlessly.                 |
+---------------------------------------------------------------------------------------------------+
| Boundary 2: Pydantic Model Validation                                                             |
| - CanonicalDocumentObject validates v1.2 strictly. Legacy payloads processed via adapter.         |
+---------------------------------------------------------------------------------------------------+
| Boundary 3: SQLite Database Persistence                                                           |
| - CanonicalDocumentRecord tracks cdo_version. SQLite repository up-converts v1.1 on read.         |
+---------------------------------------------------------------------------------------------------+
| Boundary 4: JSON Serialization                                                                    |
| - model_dump_json() outputs valid JSON arrays for tuples. Fully round-trip stable.                |
+---------------------------------------------------------------------------------------------------+
| Boundary 5: REST API Responses                                                                    |
| - GET /api/v1/documents/{id}/cdo emits v1.2 with backward-compatible aliases for UI clients.      |
+---------------------------------------------------------------------------------------------------+
| Boundary 6: Frontend Workspace UI                                                                |
| - ExtractedContent.tsx renders pages and tables without requiring TypeScript changes.             |
+---------------------------------------------------------------------------------------------------+
```
