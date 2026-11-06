"""Canonical Document Object (CDO) v1.2 Domain Models for DocAgent.

Defines the centralized, versioned, deeply immutable Pydantic representation for
document understanding:
- Layer A: Source Evidence (tokens, bboxes, processor provenance)
- Layer B: Reconstructed Document (visual layout, 2D table grid, cell states, reading order)
- Layer C: Normalized and Derived Data (parsed quantities, entities, relationships)
- Layer D: Domain Interpretation (domain-neutral annotations, inconsistency reports)

Adheres strictly to ADR-0027 through ADR-0033.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, GetCoreSchemaHandler, field_validator, model_validator
from pydantic_core import core_schema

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

CDO_SCHEMA_VERSION = "1.2.0"
CDO_LEGACY_SCHEMA_VERSION = "1.1.0"
CDO_PROCESSING_VERSION = "2.4.0"


# ============================================================================
# Deep Immutability Support: FrozenDict
# ============================================================================


def _deep_freeze(value: Any) -> Any:
    """Recursively convert nested dicts to FrozenDict and lists to tuples."""
    if isinstance(value, FrozenDict):
        return value
    if isinstance(value, Mapping):
        return FrozenDict(value)
    if isinstance(value, (list, tuple)):
        return tuple(_deep_freeze(x) for x in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_deep_freeze(x) for x in value)
    return value


class FrozenDict(Mapping[str, Any]):
    """An immutable, deeply frozen, hashable mapping compatible with Pydantic v2."""

    __slots__ = ("_data", "_hash")

    def __init__(
        self,
        data: Mapping[str, Any] | Iterable[tuple[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        raw: dict[str, Any] = {}
        if data is not None:
            if isinstance(data, Mapping):
                raw.update({str(k): v for k, v in data.items()})
            else:
                raw.update({str(k): v for k, v in dict(data).items()})
        raw.update({str(k): v for k, v in kwargs.items()})
        self._data: dict[str, Any] = {k: _deep_freeze(v) for k, v in raw.items()}
        self._hash: int | None = None

    def __getitem__(self, key: Any) -> Any:
        return self._data[str(key)]

    def __contains__(self, key: object) -> bool:
        return str(key) in self._data

    def get(self, key: Any, default: Any = None) -> Any:
        return self._data.get(str(key), default)

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __setitem__(self, key: Any, value: Any) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def __delitem__(self, key: Any) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def clear(self) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def pop(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def popitem(self) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def setdefault(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def update(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("FrozenDict is immutable and cannot be modified")

    def __hash__(self) -> int:
        if self._hash is None:
            items_hashes = []
            for k in sorted(self._data.keys()):
                v = self._data[k]
                try:
                    items_hashes.append((k, hash(v)))
                except TypeError:
                    items_hashes.append((k, hash(str(v))))
            self._hash = hash(tuple(items_hashes))
        return self._hash

    def __repr__(self) -> str:
        return f"FrozenDict({self._data!r})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Mapping):
            return dict(self._data) == dict(other)
        return False

    def to_dict(self) -> dict[str, Any]:
        """Convert deeply to mutable dict for standard JSON serialization."""
        result: dict[str, Any] = {}
        for k, v in self._data.items():
            if isinstance(v, FrozenDict):
                result[k] = v.to_dict()
            elif isinstance(v, (list, tuple)):
                result[k] = [x.to_dict() if isinstance(x, FrozenDict) else x for x in v]
            else:
                result[k] = v
        return result

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        def validate_from_dict(v: Any) -> FrozenDict:
            if isinstance(v, FrozenDict):
                return v
            if isinstance(v, Mapping):
                return FrozenDict(v)
            if isinstance(v, (list, tuple)):
                return FrozenDict(dict(v))
            raise TypeError(f"Cannot convert {type(v)} to FrozenDict")

        return core_schema.no_info_after_validator_function(
            validate_from_dict,
            core_schema.dict_schema(
                keys_schema=core_schema.chain_schema([
                    core_schema.any_schema(),
                    core_schema.no_info_plain_validator_function(str),
                ]),
                values_schema=core_schema.any_schema(),
            ),
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda v: v.to_dict() if isinstance(v, FrozenDict) else dict(v),
                return_schema=core_schema.dict_schema(),
            ),
        )


class ImmutableSequence(tuple):
    """
    Deeply immutable sequence inheriting from tuple, with backward-compatibility
    for comparison with lists (self == []), list concatenation (self + [...]),
    and preventing item mutation.
    """

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, (list, tuple)):
            return tuple(self) == tuple(other)
        return super().__eq__(other)

    def __ne__(self, other: Any) -> bool:
        return not self.__eq__(other)

    def __add__(self, other: Any) -> ImmutableSequence:
        if isinstance(other, (list, tuple)):
            return ImmutableSequence(tuple(self) + tuple(other))
        return super().__add__(other)

    def __radd__(self, other: Any) -> ImmutableSequence:
        if isinstance(other, (list, tuple)):
            return ImmutableSequence(tuple(other) + tuple(self))
        return super().__radd__(other)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_after_validator_function(
            lambda v: cls(v) if not isinstance(v, cls) else v,
            core_schema.tuple_variable_schema(core_schema.any_schema()),
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda v: list(v) if isinstance(v, tuple) else v,
                return_schema=core_schema.list_schema(),
            ),
        )


# ============================================================================
# Enums
# ============================================================================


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


class VerificationStatus(StrEnum):
    """Verification provenance for extracted or derived document content."""

    EXTRACTED = "EXTRACTED"
    CALCULATED = "CALCULATED"
    INFERRED = "INFERRED"
    CORRECTED = "CORRECTED"
    UNVERIFIED = "UNVERIFIED"


class CellState(StrEnum):
    """Explicit state of a table cell in the reconstructed 2D grid."""

    POPULATED = "POPULATED"                  # Content extracted with evidence
    BLANK_CONFIRMED = "BLANK_CONFIRMED"      # Empty cell verified by source geometry
    UNKNOWN = "UNKNOWN"                      # Extraction did not evaluate or inconclusive
    UNMAPPED = "UNMAPPED"                    # Grid slot unmapped; NEVER silently blank
    EXTRACTION_FAILED = "EXTRACTION_FAILED"  # Extractor error or timeout


class SequenceElementType(StrEnum):
    """Types of logical reading sequence elements."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"
    FIGURE = "figure"
    HEADER = "header"
    FOOTER = "footer"
    CAPTION = "caption"
    FOOTNOTE = "footnote"


# ============================================================================
# Layer A: Source Evidence Layer
# ============================================================================


class WordBox(BaseModel):
    """Word-level or token-level bounding box with confidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    bbox: BoundingBox
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class EvidenceFragment(BaseModel):
    """Authoritative source evidence atom preserving exact original text and coordinates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: str = Field(description="Stable URI e.g. 'doc:0e13ec#p1_frag_0042'")
    page_number: int = Field(ge=1, description="1-based page number")
    raw_text: str = Field(description="Exact immutable extracted text with original casing and whitespace")
    bbox: BoundingBox = Field(description="72 DPI PDF point coordinates [l, b, r, t]")
    word_boxes: tuple[WordBox, ...] = Field(default_factory=tuple, description="Word-level boxes")
    extraction_method: str = Field(default="native_pdf", description="Extraction method")
    processor_name: str = Field(default="pdfium", description="Name of extraction engine")
    processor_version: str = Field(default="1.0.0", description="Version of processor")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    uncertainty_flags: tuple[str, ...] = Field(
        default_factory=tuple,
        description="Ambiguity indicators e.g. ('low_ocr_confidence', 'missing_legacy_provenance')",
    )


class CDOSourceEvidence(BaseModel):
    """Container for all immutable source evidence fragments in the document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fragments: tuple[EvidenceFragment, ...] = Field(default_factory=tuple)
    content_hash: str = Field(default="", description="SHA-256 hash of raw document bytes")
    total_fragments: int = Field(default=0, ge=0)

    @model_validator(mode="before")
    @classmethod
    def _coerce_fragments(cls, data: Any) -> Any:
        if isinstance(data, dict):
            d = dict(data)
            frags = d.get("fragments")
            if isinstance(frags, Mapping):
                d["fragments"] = tuple(frags.values())
            elif isinstance(frags, (list, tuple)):
                d["fragments"] = tuple(frags)
            d["total_fragments"] = len(d.get("fragments", ()))
            return d
        return data

    def get_fragment(self, evidence_id: str) -> EvidenceFragment | None:
        """Retrieve evidence fragment by stable evidence_id."""
        for f in self.fragments:
            if f.evidence_id == evidence_id:
                return f
        return None

    @property
    def fragments_map(self) -> FrozenDict:
        """Mapping view of fragments by evidence_id."""
        return FrozenDict({f.evidence_id: f for f in self.fragments})


# ============================================================================
# Layer B: Reconstructed Document Layer
# ============================================================================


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

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_cell_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            d = dict(data)
            if "text" in d and "raw_text" not in d:
                d["raw_text"] = d.pop("text")
            if "is_blank" in d and "state" not in d:
                d["state"] = CellState.BLANK_CONFIRMED if d.pop("is_blank") else CellState.POPULATED
            return d
        return data

    @property
    def is_blank(self) -> bool:
        """Backward-compatible property: True if and only if cell state is BLANK_CONFIRMED."""
        return self.state == CellState.BLANK_CONFIRMED

    @property
    def text(self) -> str:
        """Backward-compatible accessor for cell text."""
        return self.raw_text


class CDOTable(BaseModel):
    """Reconstructed 2D tabular region with complete row/column geometry and validation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    row_count: int = Field(default=0, ge=0)
    col_count: int = Field(default=0, ge=0)
    cells: tuple[CDOTableCell, ...] = Field(default_factory=tuple)
    headers: tuple[str, ...] = Field(default_factory=tuple)
    caption_evidence_ref: str | None = None
    footnote_evidence_refs: tuple[str, ...] = Field(default_factory=tuple)
    reading_order: int = Field(default=0, ge=0)
    extraction_status: str = "EXTRACTED"
    extraction_method: str = "enhanced_table_reconstructor"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    captions: tuple[str, ...] = Field(default_factory=tuple)
    footnotes: tuple[str, ...] = Field(default_factory=tuple)
    ruling_lines: tuple[Any, ...] = Field(default_factory=tuple)
    column_alignments: tuple[Any, ...] = Field(default_factory=tuple)
    evidence_ref: str = ""
    validation_status: ValidationStatus = ValidationStatus.VALID
    csv_repr: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _convert_cells(cls, data: Any) -> Any:
        if isinstance(data, dict):
            raw_cells = data.get("cells")
            if raw_cells:
                converted = []
                for c in raw_cells:
                    if isinstance(c, CDOTableCell):
                        converted.append(c)
                    elif hasattr(c, "cell_id") and hasattr(c, "text"):
                        # Convert legacy TableCell instance
                        is_blk = getattr(c, "is_blank", False)
                        txt = c.text or ""
                        if is_blk:
                            state = CellState.BLANK_CONFIRMED
                        elif txt.strip():
                            state = CellState.POPULATED
                        elif txt == "" and not is_blk:
                            state = CellState.UNKNOWN
                        else:
                            state = CellState.POPULATED
                        converted.append(
                            CDOTableCell(
                                cell_id=c.cell_id,
                                row_index=c.row_index,
                                col_index=c.col_index,
                                row_span=getattr(c, "row_span", 1) or 1,
                                col_span=getattr(c, "col_span", 1) or 1,
                                state=state,
                                raw_text=txt,
                                is_header=getattr(c, "is_header", False),
                                bbox=c.bbox,
                                confidence=getattr(c, "confidence", 1.0) or 1.0,
                            )
                        )
                    elif isinstance(c, dict):
                        c_dict = dict(c)
                        if "text" in c_dict and "raw_text" not in c_dict:
                            c_dict["raw_text"] = c_dict.pop("text")
                        if "is_blank" in c_dict and "state" not in c_dict:
                            c_dict["state"] = CellState.BLANK_CONFIRMED if c_dict.pop("is_blank") else CellState.POPULATED
                        converted.append(c_dict)
                    else:
                        converted.append(c)
                data = dict(data)
                data["cells"] = tuple(converted)
        return data

    def validate_grid_geometry(self) -> list[str]:
        """
        Validate table grid geometry against the 5 integrity rules (ADR-0032).
        Returns a list of error descriptions (empty list if fully valid).
        """
        errors: list[str] = []
        if self.row_count < 0 or self.col_count < 0:
            errors.append(f"Table dimensions cannot be negative: ({self.row_count}, {self.col_count})")
            return errors

        occupied: dict[tuple[int, int], str] = {}

        for cell in self.cells:
            # Rule 1: Coordinate bounds
            if not (0 <= cell.row_index < self.row_count):
                errors.append(f"Cell {cell.cell_id} row_index {cell.row_index} out of bounds [0, {self.row_count})")
            if not (0 <= cell.col_index < self.col_count):
                errors.append(f"Cell {cell.cell_id} col_index {cell.col_index} out of bounds [0, {self.col_count})")

            # Rule 2: Positive spans
            if cell.row_span < 1 or cell.col_span < 1:
                errors.append(f"Cell {cell.cell_id} non-positive span: ({cell.row_span}, {cell.col_span})")

            # Rule 3: Boundary containment
            if cell.row_index + cell.row_span > self.row_count:
                errors.append(
                    f"Cell {cell.cell_id} row span extends beyond grid: "
                    f"{cell.row_index}+{cell.row_span} > {self.row_count}"
                )
            if cell.col_index + cell.col_span > self.col_count:
                errors.append(
                    f"Cell {cell.cell_id} col span extends beyond grid: "
                    f"{cell.col_index}+{cell.col_span} > {self.col_count}"
                )

            # State consistency
            if cell.state == CellState.BLANK_CONFIRMED and cell.raw_text.strip():
                errors.append(
                    f"Cell {cell.cell_id} marked BLANK_CONFIRMED but contains non-empty text '{cell.raw_text}'"
                )
            elif cell.state == CellState.POPULATED and not cell.raw_text.strip():
                errors.append(
                    f"Cell {cell.cell_id} marked POPULATED but contains empty text"
                )

            # Rule 4: Collision & Overlap check
            r_end = min(cell.row_index + cell.row_span, self.row_count)
            c_end = min(cell.col_index + cell.col_span, self.col_count)
            for r in range(cell.row_index, r_end):
                for c in range(cell.col_index, c_end):
                    coord = (r, c)
                    if coord in occupied:
                        # Allow explicit continuation cells matching the origin
                        if not (cell.is_merged and cell.merged_origin_cell_id == occupied[coord]):
                            errors.append(
                                f"Cell collision at ({r}, {c}): claimed by both {occupied[coord]} and {cell.cell_id}"
                            )
                    else:
                        occupied[coord] = (
                            cell.merged_origin_cell_id
                            if cell.is_merged and cell.merged_origin_cell_id
                            else cell.cell_id
                        )

        # Rule 5: Full Grid Coverage Accounting
        for r in range(self.row_count):
            for c in range(self.col_count):
                if (r, c) not in occupied:
                    errors.append(f"Unaccounted grid position at ({r}, {c}) in table {self.table_id}")

        return errors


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


class CDOFigure(BaseModel):
    """Canonical representation of an extracted figure or chart."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    figure_id: str
    page_number: int = Field(ge=1)
    figure_type: FigureType = FigureType.IMAGE
    bbox: BoundingBox
    artifact_path: str | None = None
    content_hash: str | None = None
    is_chart_candidate: bool = False
    extracted_data: FrozenDict = Field(default_factory=FrozenDict)
    caption: str | None = None
    confidence: float | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID

    @field_validator("extracted_data", mode="before")
    @classmethod
    def _coerce_extracted_data(cls, v: Any) -> Any:
        if v is None:
            return FrozenDict()
        return v


class DocumentSection(BaseModel):
    """Hierarchical section within the document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    section_id: str
    title: str
    level: int = Field(default=1, ge=1, le=6)
    page_range: tuple[int, int]
    block_ids: tuple[str, ...] = Field(default_factory=tuple)
    parent_section_id: str | None = None
    subsections: tuple[str, ...] = Field(default_factory=tuple)
    evidence_ref: str = ""
    classification_label: str | None = None

    # Backward compatibility fields for legacy callers/tests
    page_number: int | None = None
    bbox: BoundingBox | None = None
    confidence: float | None = None


class HeadingElement(BaseModel):
    """Heading element with level and text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    heading_id: str
    page_number: int
    text: str
    level: int = Field(default=1, ge=1, le=6)
    bbox: BoundingBox
    evidence_ref: str = ""


class ClauseElement(BaseModel):
    """Legal or corporate clause element."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clause_id: str
    section_id: str | None = None
    page_number: int
    clause_number: str | None = None
    title: str | None = None
    text: str
    bbox: BoundingBox
    evidence_ref: str = ""


class DocumentStructure(BaseModel):
    """Hierarchical layout and structural breakdown of the document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sections: tuple[DocumentSection, ...] = Field(default_factory=tuple)
    headings: tuple[HeadingElement, ...] = Field(default_factory=tuple)
    clauses: tuple[ClauseElement, ...] = Field(default_factory=tuple)
    paragraphs_count: int = Field(default=0, ge=0)
    lists_count: int = Field(default=0, ge=0)
    captions_count: int = Field(default=0, ge=0)
    footnotes_count: int = Field(default=0, ge=0)


class CDOPage(BaseModel):
    """Reconstructed page structure with geometry, margins, and sequence elements."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    rotation: int = 0
    modality: DocumentModality = DocumentModality.DIGITAL
    header_margin_pts: float = Field(default=72.0)
    footer_margin_pts: float = Field(default=72.0)
    column_count: int = Field(default=1, ge=1)
    sequence_element_ids: tuple[str, ...] = Field(default_factory=tuple)
    table_ids: tuple[str, ...] = Field(default_factory=tuple)
    figure_ids: tuple[str, ...] = Field(default_factory=tuple)
    provenance_strategy: str = Field(default="clean_digital")
    fidelity_score: float = Field(default=1.0, ge=0.0, le=1.0)
    quality_warnings: tuple[str, ...] = Field(default_factory=tuple)

    # Legacy compatibility fields
    provenance: ExtractionMethod = ExtractionMethod.NATIVE_PDF
    status: str = "success"
    errors: tuple[str, ...] = Field(default_factory=tuple)
    warnings: tuple[str, ...] = Field(default_factory=tuple)
    reading_order_blocks: tuple[str, ...] = Field(default_factory=tuple)
    classification: tuple[ClassificationLabel, ...] = Field(default_factory=tuple)
    sections: tuple[str, ...] = Field(default_factory=tuple)
    geometry: FrozenDict = Field(default_factory=FrozenDict)
    layout_regions: tuple[FrozenDict, ...] = Field(default_factory=tuple)
    visual_hierarchy: FrozenDict | None = None
    processing_plan: FrozenDict | None = None
    quality_assessment: FrozenDict | None = None
    evidence_ref: str = ""


class CDOReconstructedDocument(BaseModel):
    """The complete logical and physical reconstruction of the original document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pages: tuple[CDOPage, ...] = Field(default_factory=tuple)
    elements: tuple[DocumentSequenceElement, ...] = Field(default_factory=tuple)
    tables: tuple[CDOTable, ...] = Field(default_factory=tuple)
    figures: tuple[CDOFigure, ...] = Field(default_factory=tuple)
    sections: tuple[DocumentSection, ...] = Field(default_factory=tuple)
    headings: tuple[HeadingElement, ...] = Field(default_factory=tuple)
    clauses: tuple[ClauseElement, ...] = Field(default_factory=tuple)
    total_pages: int = Field(default=0, ge=0)
    total_tables: int = Field(default=0, ge=0)

    @model_validator(mode="before")
    @classmethod
    def _coerce_reconstruction(cls, data: Any) -> Any:
        if isinstance(data, dict):
            d = dict(data)
            raw_tables = d.get("tables")
            if isinstance(raw_tables, Mapping):
                d["tables"] = tuple(raw_tables.values())
            elif isinstance(raw_tables, (list, tuple)):
                d["tables"] = tuple(raw_tables)
            d["total_tables"] = len(d.get("tables", ()))

            raw_elems = d.get("elements")
            if isinstance(raw_elems, Mapping):
                d["elements"] = tuple(raw_elems.values())
            elif isinstance(raw_elems, (list, tuple)):
                d["elements"] = tuple(raw_elems)

            if "pages" in d and isinstance(d["pages"], (list, tuple)):
                d["total_pages"] = len(d["pages"])
            return d
        return data

    def get_table(self, table_id: str) -> CDOTable | None:
        """Find a table by table_id."""
        for t in self.tables:
            if t.table_id == table_id:
                return t
        return None

    def get_element(self, element_id: str) -> DocumentSequenceElement | None:
        """Find a sequence element by element_id."""
        for e in self.elements:
            if e.element_id == element_id:
                return e
        return None


# ============================================================================
# Layer C: Normalized and Derived Data Layer
# ============================================================================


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
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple, description="References to Layer A evidence_ids")
    status: VerificationStatus = VerificationStatus.EXTRACTED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @field_validator("status", mode="before")
    @classmethod
    def _coerce_status(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.upper()
        if hasattr(v, "value"):
            return str(v.value).upper()
        return v

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            d = dict(data)
            if "raw_text" in d and "raw_text_snippet" not in d:
                d["raw_text_snippet"] = d.pop("raw_text")
            if "normalized_value" in d and "normalized_number" not in d:
                norm_val = d.pop("normalized_value")
                if isinstance(norm_val, (int, float)):
                    d["normalized_number"] = float(norm_val)
                elif norm_val is None:
                    d["normalized_number"] = None
            if "evidence_ref" in d and "evidence_refs" not in d:
                ev = d.pop("evidence_ref")
                d["evidence_refs"] = (ev,) if ev else ()
            if "period" in d and "period_start" not in d:
                d["period_start"] = d.pop("period")
            if "status" in d and isinstance(d["status"], str):
                d["status"] = d["status"].upper()
            elif "status" in d and hasattr(d["status"], "value"):
                d["status"] = str(d["status"].value).upper()
            d.pop("label_context", None)
            d.pop("extraction_method", None)
            d.pop("result_classification", None)
            d.pop("validation_status", None)
            return d
        return data

    @property
    def normalized_value(self) -> Any:
        """Backward-compatible alias for normalized number."""
        return self.normalized_number

    @property
    def period(self) -> str | None:
        """Backward-compatible period."""
        return self.period_start or self.period_end

    @property
    def label_context(self) -> str | None:
        """Backward-compatible context label."""
        return None

    @property
    def extraction_method(self) -> str:
        """Backward-compatible extraction method."""
        return "normalized_extractor"

    @property
    def result_classification(self) -> ResultClassification:
        """Backward-compatible mapping of status to ResultClassification."""
        val = self.status.value.lower()
        try:
            return ResultClassification(val)
        except ValueError:
            return ResultClassification.EXTRACTED

    @property
    def validation_status(self) -> ValidationStatus:
        """Backward-compatible validation status."""
        return ValidationStatus.VALID

    @property
    def raw_text(self) -> str:
        """Backward-compatible alias for raw text snippet."""
        return self.raw_text_snippet

    @property
    def evidence_ref(self) -> str:
        """Backward-compatible primary evidence reference."""
        return self.evidence_refs[0] if self.evidence_refs else ""


class EntityMention(BaseModel):
    """Specific occurrence of an entity grounded in source coordinates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mention_id: str
    page_number: int
    bbox: BoundingBox
    text: str
    evidence_ref: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CDOEntity(BaseModel):
    """Unique recognized entity with linked grounded mentions and aliases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_id: str
    name: str
    entity_type: EntityType = EntityType.ORGANIZATION
    mentions: tuple[EntityMention, ...] = Field(default_factory=tuple)
    aliases: tuple[str, ...] = Field(default_factory=tuple)
    attributes: FrozenDict = Field(default_factory=FrozenDict)
    result_classification: ResultClassification = ResultClassification.EXTRACTED

    # Backward compatibility fields for legacy callers/tests
    category: str | None = None
    page_number: int | None = None
    bbox: BoundingBox | None = None
    confidence: float | None = None
    evidence_ref: str | None = None


class CDORelationship(BaseModel):
    """Grounded semantic relationship between two entities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    relationship_id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: RelationType = RelationType.ASSOCIATED_WITH
    evidence_ref: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    result_classification: ResultClassification = ResultClassification.EXTRACTED


class ExtractedValue(BaseModel):
    """Quantitative, monetary, or temporal fact extracted with provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value_id: str
    raw_text: str
    normalized_value: Any = None
    value_type: ValueType = ValueType.NUMERIC
    currency: str | None = None
    unit: str | None = None
    period: str | None = None
    label_context: str | None = None
    evidence_ref: str = ""
    extraction_method: str = "deterministic"
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    result_classification: ResultClassification = ResultClassification.EXTRACTED
    validation_status: ValidationStatus = ValidationStatus.VALID

    # Backward compatibility fields for legacy callers/tests
    field_name: str | None = None
    page_number: int | None = None
    bbox: BoundingBox | None = None


class CDODerivedData(BaseModel):
    """Normalized facts, values, and entities derived from the reconstructed document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    values: tuple[NormalizedValue | ExtractedValue, ...] = Field(default_factory=tuple)
    entities: tuple[CDOEntity, ...] = Field(default_factory=tuple)
    relationships: tuple[CDORelationship, ...] = Field(default_factory=tuple)
    metadata_facts: FrozenDict = Field(default_factory=FrozenDict)


# ============================================================================
# Layer D: Domain Interpretation Layer
# ============================================================================


class DomainAnnotation(BaseModel):
    """Domain-neutral typed annotation representing domain findings and interpretations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    annotation_id: str
    domain: str = Field(description="e.g. 'legal', 'financial', 'corporate', 'compliance'")
    annotation_type: str = Field(description="e.g. 'legal_clause', 'balance_sheet_item', 'risk_indicator'")
    title: str = Field(default="")
    target_element_ids: tuple[str, ...] = Field(default_factory=tuple, description="IDs of Layer B elements")
    evidence_refs: tuple[str, ...] = Field(default_factory=tuple, description="IDs of Layer A fragments")
    status: VerificationStatus = VerificationStatus.INFERRED
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    payload: FrozenDict = Field(default_factory=FrozenDict)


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
    classification: DocumentClassification | None = None

    def get_annotations_by_domain(self, domain: str) -> tuple[DomainAnnotation, ...]:
        """Filter annotations by domain."""
        return tuple(a for a in self.annotations if a.domain == domain)

    def get_annotations_by_type(self, annotation_type: str) -> tuple[DomainAnnotation, ...]:
        """Filter annotations by type."""
        return tuple(a for a in self.annotations if a.annotation_type == annotation_type)


# ============================================================================
# Metadata and Identity Models
# ============================================================================


class DocumentIdentity(BaseModel):
    """Technical and tracking identity of the ingested document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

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

    # Backward compatibility fields for legacy callers/tests
    source_path: str | None = None
    created_at: str | datetime | None = None


class ExtractedDate(BaseModel):
    """Relevant date extracted from the document header or text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    date_type: str
    raw_text: str
    iso_date: str | None = None
    confidence: float | None = None
    evidence_ref: str | None = None


class PeriodInfo(BaseModel):
    """Financial, regulatory, or operational reporting period."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    period_type: str = Field(default="fiscal_year")
    start_date: str | None = None
    end_date: str | None = None
    fiscal_year: str | None = None
    quarter: str | None = None
    raw_text: str | None = None


class DocumentMetadata(BaseModel):
    """Business, legal, and operational metadata of the document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str | None = None
    document_type: str = Field(default="general.other_unknown")
    subtype: str | None = None
    domain: str = Field(default="general")
    jurisdiction: str | None = None
    issuing_entity: str | None = None
    author: str | None = None
    relevant_dates: tuple[ExtractedDate, ...] = Field(default_factory=tuple)
    reporting_period: PeriodInfo | None = None
    currency: str | None = None
    units: str | None = None
    language: str = Field(default="en")
    confidence: float | None = None
    evidence_ref: str | None = None
    legacy_payload_archive: FrozenDict | None = None

    # Backward compatibility fields for legacy callers/tests
    filename: str | None = None
    page_count: int | None = None
    modality: str | None = None
    mime_type: str | None = None


class ClassificationLabel(BaseModel):
    """Taxonomic classification label with confidence and evidence grounding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    taxonomy_id: str
    domain: str
    document_type: str
    subtype: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_ref: str | None = None
    method: str = Field(default="deterministic_rule")

    # Backward compatibility fields for legacy callers/tests
    evidence: Any = None


class SegmentClassification(BaseModel):
    """Classification for a bounded page or block range within a bundled document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_id: str
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    label: ClassificationLabel
    title: str | None = None
    block_ids: tuple[str, ...] = Field(default_factory=tuple)


class DocumentClassification(BaseModel):
    """Comprehensive multi-label and segment-level classification profile."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    primary_label: ClassificationLabel
    secondary_labels: tuple[ClassificationLabel, ...] = Field(default_factory=tuple)
    page_classifications: FrozenDict = Field(default_factory=FrozenDict)  # int/str page -> tuple[ClassificationLabel]
    segment_classifications: ImmutableSequence = Field(default_factory=ImmutableSequence)
    is_mixed_document: bool = False
    classification_method: str = "deterministic_rule"
    taxonomy_version: str = "2.0.0"

    @field_validator("segment_classifications", mode="before")
    @classmethod
    def _coerce_segment_classifications(cls, v: Any) -> Any:
        if isinstance(v, (list, tuple)):
            return ImmutableSequence(v)
        return v


# ============================================================================
# Top-Level Canonical Document Object (CDO v1.2.0)
# ============================================================================


class CanonicalDocumentObject(BaseModel):
    """Authoritative top-level Canonical Document Object (CDO v1.2.0)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    identity: DocumentIdentity
    metadata: DocumentMetadata
    evidence: CDOSourceEvidence                # Layer A
    reconstruction: CDOReconstructedDocument    # Layer B
    derived_data: CDODerivedData                # Layer C
    interpretation: CDOInterpretation          # Layer D
    validation_report: ValidationReport | None = None
    processing_history: tuple[FrozenDict, ...] = Field(default_factory=tuple)
    revision_number: int = Field(default=1, ge=1)
    parent_cdo_hash: str | None = None
    schema_version: str = Field(default=CDO_SCHEMA_VERSION)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_input(cls, data: Any) -> Any:
        """
        Intercept legacy v1.1.0 input dictionaries and migrate them losslessly
        into the four-layer v1.2.0 schema structure.
        """
        if isinstance(data, dict):
            # If legacy keys are present and Layer B / Layer A keys are absent:
            has_legacy = "pages" in data or "classification" in data or "structure" in data
            has_v12 = "reconstruction" in data and "evidence" in data
            if has_legacy and not has_v12:
                import importlib

                adapter = importlib.import_module(
                    "docagent.document_intelligence.canonical_document.migration"
                ).CDOMigrationAdapter
                return adapter.migrate_dict_to_v1_2(data)
        return data

    def compute_content_hash(self) -> str:
        """
        Compute a deterministic SHA-256 hash of the canonical CDO content.
        Excludes parent_cdo_hash and processing_history to form a stable hash.
        """
        dump = self.model_dump(mode="json")
        dump.pop("parent_cdo_hash", None)
        dump.pop("processing_history", None)
        canonical_bytes = json.dumps(dump, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical_bytes).hexdigest()

    def create_snapshot(
        self,
        *,
        metadata: DocumentMetadata | None = None,
        metadata_updates: dict[str, Any] | None = None,
        evidence: CDOSourceEvidence | None = None,
        reconstruction: CDOReconstructedDocument | None = None,
        derived_data: CDODerivedData | None = None,
        interpretation: CDOInterpretation | None = None,
        validation_report: ValidationReport | None = None,
        processing_history_entry: dict[str, Any] | FrozenDict | None = None,
    ) -> CanonicalDocumentObject:
        """
        Create a new validated snapshot (revision) from this CDO.

        Validates all fields via Pydantic model_validate, increments revision_number,
        computes parent_cdo_hash from self, and preserves the original instance.
        """
        new_rev = self.revision_number + 1
        p_hash = self.compute_content_hash()

        history = list(self.processing_history)
        if processing_history_entry is not None:
            history.append(_deep_freeze(processing_history_entry))
        else:
            history.append(
                FrozenDict(
                    {
                        "step": f"snapshot_revision_{new_rev}",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "parent_hash": p_hash,
                    }
                )
            )

        active_meta = metadata if metadata is not None else self.metadata
        if metadata_updates:
            active_meta = active_meta.model_copy(update=metadata_updates)

        data = {
            "identity": self.identity,
            "metadata": active_meta,
            "evidence": evidence if evidence is not None else self.evidence,
            "reconstruction": reconstruction if reconstruction is not None else self.reconstruction,
            "derived_data": derived_data if derived_data is not None else self.derived_data,
            "interpretation": interpretation if interpretation is not None else self.interpretation,
            "validation_report": validation_report if validation_report is not None else self.validation_report,
            "processing_history": tuple(history),
            "revision_number": new_rev,
            "parent_cdo_hash": p_hash,
            "schema_version": self.schema_version,
        }

        return CanonicalDocumentObject.model_validate(data)

    snapshot = create_snapshot

    def model_copy(
        self,
        *,
        update: dict[str, Any] | None = None,
        deep: bool = False,
    ) -> CanonicalDocumentObject:
        """
        Custom model_copy supporting backward-compatible updates of legacy
        v1.1.0 field names (e.g. entities, tables, relationships, pages, etc.).
        """
        if not update:
            return super().model_copy(deep=deep)

        up = dict(update)
        reconstruction_updates: dict[str, Any] = {}
        derived_updates: dict[str, Any] = {}
        interpretation_updates: dict[str, Any] = {}

        if "document_id" in up:
            current_ident = up.get("identity", self.identity)
            up["identity"] = current_ident.model_copy(update={"document_id": up.pop("document_id")})

        if "pages" in up:
            reconstruction_updates["pages"] = tuple(up.pop("pages"))
            reconstruction_updates["total_pages"] = len(reconstruction_updates["pages"])
        if "tables" in up:
            reconstruction_updates["tables"] = tuple(up.pop("tables"))
            reconstruction_updates["total_tables"] = len(reconstruction_updates["tables"])
        if "figures" in up:
            reconstruction_updates["figures"] = tuple(up.pop("figures"))
        if "blocks" in up:
            reconstruction_updates["elements"] = tuple(up.pop("blocks"))
        if "structure" in up:
            struct = up.pop("structure")
            if isinstance(struct, DocumentStructure):
                reconstruction_updates["sections"] = struct.sections
                reconstruction_updates["headings"] = struct.headings
                reconstruction_updates["clauses"] = struct.clauses
            elif isinstance(struct, dict):
                reconstruction_updates["sections"] = tuple(struct.get("sections", ()))
                reconstruction_updates["headings"] = tuple(struct.get("headings", ()))
                reconstruction_updates["clauses"] = tuple(struct.get("clauses", ()))

        if "entities" in up:
            derived_updates["entities"] = tuple(up.pop("entities"))
        if "relationships" in up:
            derived_updates["relationships"] = tuple(up.pop("relationships"))
        if "values" in up:
            derived_updates["values"] = tuple(up.pop("values"))

        if "classification" in up:
            clf = up.pop("classification")
            interpretation_updates["classification"] = clf

        if reconstruction_updates:
            current_recon = up.get("reconstruction", self.reconstruction)
            up["reconstruction"] = current_recon.model_copy(update=reconstruction_updates)

        if derived_updates:
            current_derived = up.get("derived_data", self.derived_data)
            up["derived_data"] = current_derived.model_copy(update=derived_updates)

        if interpretation_updates:
            current_interp = up.get("interpretation", self.interpretation)
            up["interpretation"] = current_interp.model_copy(update=interpretation_updates)

        return super().model_copy(update=up, deep=deep)

    # ------------------------------------------------------------------------
    # Backward Compatibility Property Accessors for v1.1.0 Consumers
    # ------------------------------------------------------------------------

    @property
    def document_id(self) -> str:
        """Convenience property for document ID."""
        return self.identity.document_id

    @property
    def total_pages(self) -> int:
        """Convenience property for total page count."""
        return self.reconstruction.total_pages

    @property
    def pages(self) -> ImmutableSequence:
        """Backward-compatible accessor for page list."""
        return ImmutableSequence(self.reconstruction.pages)

    @property
    def tables(self) -> ImmutableSequence:
        """Backward-compatible accessor for tables."""
        if isinstance(self.reconstruction.tables, Mapping):
            return ImmutableSequence(self.reconstruction.tables.values())
        return ImmutableSequence(self.reconstruction.tables)

    @property
    def figures(self) -> ImmutableSequence:
        """Backward-compatible accessor for figures."""
        return ImmutableSequence(self.reconstruction.figures)

    @property
    def entities(self) -> ImmutableSequence:
        """Backward-compatible accessor for recognized entities."""
        return ImmutableSequence(self.derived_data.entities)

    @property
    def relationships(self) -> ImmutableSequence:
        """Backward-compatible accessor for recognized entity relationships."""
        return ImmutableSequence(self.derived_data.relationships)

    @property
    def values(self) -> ImmutableSequence:
        """Backward-compatible accessor for extracted values."""
        return ImmutableSequence(self.derived_data.values)

    @property
    def structure(self) -> DocumentStructure:
        """Backward-compatible accessor for document structure."""
        return DocumentStructure(
            sections=self.reconstruction.sections,
            headings=self.reconstruction.headings,
            clauses=self.reconstruction.clauses,
        )

    @property
    def classification(self) -> DocumentClassification:
        """Backward-compatible accessor for document classification."""
        if self.interpretation.classification is not None:
            return self.interpretation.classification
        primary = ClassificationLabel(
            taxonomy_id=self.metadata.document_type,
            domain=self.interpretation.primary_domain,
            document_type=self.interpretation.document_type,
            subtype=self.interpretation.subtype,
            confidence=self.interpretation.classification_confidence,
        )
        return DocumentClassification(primary_label=primary)

    @property
    def blocks(self) -> ImmutableSequence:
        """Backward-compatible accessor for reading order sequence elements."""
        if isinstance(self.reconstruction.elements, Mapping):
            return ImmutableSequence(self.reconstruction.elements.values())
        return ImmutableSequence(self.reconstruction.elements)
