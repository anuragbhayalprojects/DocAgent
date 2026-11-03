"""Versioned Extraction Domain Models and Schemas for DocAgent (Phase 2B).

Defines structured Pydantic models for bounding boxes, text spans, blocks,
tables, figures, page extraction results, and document-level extraction artifacts.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.identification.models import DocumentModality


class BoundingBox(BaseModel):
    """Bounding box in PDF points (72 DPI) with bottom-left coordinate origin."""

    model_config = ConfigDict(frozen=True)

    l: float = Field(description="Left x-coordinate")  # noqa: E741
    b: float = Field(description="Bottom y-coordinate")
    r: float = Field(description="Right x-coordinate")
    t: float = Field(description="Top y-coordinate")
    page_width: float | None = Field(
        default=None, description="Optional page width for normalization"
    )
    page_height: float | None = Field(
        default=None, description="Optional page height for normalization"
    )

    @property
    def width(self) -> float:
        """Width of bounding box."""
        return max(0.0, self.r - self.l)

    @property
    def height(self) -> float:
        """Height of bounding box."""
        return max(0.0, self.t - self.b)

    @property
    def area(self) -> float:
        """Area in square points."""
        return self.width * self.height

    def overlaps(self, other: "BoundingBox", iou_threshold: float = 0.05) -> bool:
        """Determine if two bounding boxes overlap with intersection over union threshold."""
        x_left = max(self.l, other.l)
        y_bottom = max(self.b, other.b)
        x_right = min(self.r, other.r)
        y_top = min(self.t, other.t)

        if x_right < x_left or y_top < y_bottom:
            return False

        intersection_area = (x_right - x_left) * (y_top - y_bottom)
        union_area = self.area + other.area - intersection_area
        if union_area <= 0:
            return False
        return (intersection_area / union_area) >= iou_threshold

    def to_top_left_dict(self, page_height: float) -> dict[str, float]:
        """Convert bottom-left origin coordinates to top-left origin format."""
        return {
            "x": self.l,
            "y": page_height - self.t,
            "width": self.width,
            "height": self.height,
        }


class BlockType(StrEnum):
    """Semantic block classification for extracted text regions."""

    PARAGRAPH = "paragraph"
    HEADING = "heading"
    HEADER = "header"
    FOOTER = "footer"
    CAPTION = "caption"
    LIST_ITEM = "list_item"
    CODE = "code"
    TABLE_REGION = "table_region"
    FIGURE_REGION = "figure_region"
    OTHER = "other"


class FigureType(StrEnum):
    """Classification for visual and graphical elements."""

    IMAGE = "image"
    CHART = "chart"
    DIAGRAM = "diagram"
    DRAWING = "drawing"


class ExtractionMethod(StrEnum):
    """Method used to extract content from the document."""

    NATIVE_PDF = "native_pdf"
    OCR = "ocr"
    FALLBACK = "fallback"
    HYBRID = "hybrid"


class ExtractionStatus(StrEnum):
    """Operational status of the extraction process."""

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class ExtractedSpan(BaseModel):
    """Fine-grained text span with optional font metadata and coordinates."""

    model_config = ConfigDict(frozen=True)

    span_id: str
    text: str
    bbox: BoundingBox | None = None
    font_name: str | None = None
    font_size: float | None = None
    is_bold: bool = False
    is_italic: bool = False


class ExtractedBlock(BaseModel):
    """Structural text block with bounding box, reading order, and evidence reference."""

    model_config = ConfigDict(frozen=True)

    block_id: str
    page_number: int = Field(ge=1)
    block_type: BlockType = BlockType.PARAGRAPH
    text: str
    bbox: BoundingBox
    reading_order: int = Field(default=0, ge=0)
    extraction_method: ExtractionMethod = Field(default=ExtractionMethod.NATIVE_PDF)
    confidence: float | None = None
    spans: list[ExtractedSpan] = Field(default_factory=list)
    evidence_ref: str = Field(default="")


class TableCell(BaseModel):
    """Single cell within an extracted table."""

    model_config = ConfigDict(frozen=True)

    cell_id: str
    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    text: str
    bbox: BoundingBox | None = None
    confidence: float | None = None
    is_header: bool = False


class ExtractedTable(BaseModel):
    """Extracted tabular region with row/column structure or region boundaries."""

    model_config = ConfigDict(frozen=True)

    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    row_count: int = Field(default=0, ge=0)
    col_count: int = Field(default=0, ge=0)
    cells: list[TableCell] = Field(default_factory=list)
    headers: list[str] = Field(default_factory=list)
    caption: str | None = None
    footnotes: list[str] = Field(default_factory=list)
    extraction_status: str = "EXTRACTED"  # "EXTRACTED", "REGION_ONLY", "FAILED"
    extraction_method: str = "rule_based"
    confidence: float | None = None
    csv_repr: str | None = None


class ExtractedFigure(BaseModel):
    """Extracted image, chart, or graphical region with separate artifact reference."""

    model_config = ConfigDict(frozen=True)

    figure_id: str
    page_number: int = Field(ge=1)
    figure_type: FigureType = FigureType.IMAGE
    bbox: BoundingBox
    caption: str | None = None
    artifact_path: str | None = None
    content_hash: str | None = None
    image_format: str | None = None
    width_px: int | None = None
    height_px: int | None = None
    is_embedded_image: bool = True
    extraction_method: str = "native"
    confidence: float | None = None


class ExtractedPage(BaseModel):
    """Complete extraction artifact for a single document page."""

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    rotation: int = 0
    modality: DocumentModality = Field(default=DocumentModality.DIGITAL)
    extraction_method: ExtractionMethod = Field(default=ExtractionMethod.NATIVE_PDF)
    engine_name: str = Field(default="pdfium")
    engine_version: str = Field(default="1.0.0")
    blocks: list[ExtractedBlock] = Field(default_factory=list)
    tables: list[ExtractedTable] = Field(default_factory=list)
    figures: list[ExtractedFigure] = Field(default_factory=list)
    header_candidates: list[str] = Field(default_factory=list)
    footer_candidates: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class DocumentExtractionResult(BaseModel):
    """Top-level versioned extraction result representing full document content."""

    document_id: str
    sha256: str
    original_filename: str
    file_format: str
    page_count: int = Field(ge=0)
    schema_version: str = "1.0.0"
    status: ExtractionStatus = ExtractionStatus.SUCCESS
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    pages: list[ExtractedPage] = Field(default_factory=list)
    total_blocks: int = 0
    total_tables: int = 0
    total_figures: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
