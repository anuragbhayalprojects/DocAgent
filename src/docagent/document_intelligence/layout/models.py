"""Domain models for visual layout understanding and spatial analysis (Stage 2).

Represents page geometry, coordinate margins, column boundaries, whitespace regions,
visual hierarchy, and detected structural layout regions.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import BoundingBox


class LayoutRegionType(StrEnum):
    """Categorization of visual structural regions on a page."""

    HEADER = "header"
    FOOTER = "footer"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE = "table"
    FIGURE = "figure"
    CHART = "chart"
    LIST = "list"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    FORM = "form"
    SIGNATURE = "signature"
    SIDEBAR = "sidebar"
    UNKNOWN = "unknown"


class ColumnDefinition(BaseModel):
    """Specification of a detected vertical column on a page."""

    model_config = ConfigDict(frozen=True)

    column_index: int = Field(ge=0, description="0-based column index from left to right")
    left_pt: float = Field(description="Left boundary in points")
    right_pt: float = Field(description="Right boundary in points")
    width_pt: float = Field(description="Column width in points")
    block_count: int = Field(default=0, ge=0)


class PageGeometry(BaseModel):
    """Geometric and spatial characteristics of a document page."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    width_pts: float = Field(gt=0.0)
    height_pts: float = Field(gt=0.0)
    orientation: str = Field(default="portrait", description="'portrait' or 'landscape'")
    rotation: int = Field(default=0, description="0, 90, 180, or 270 degrees")
    margins: dict[str, float] = Field(
        default_factory=lambda: {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0},
        description="Page margins in points",
    )
    content_bbox: BoundingBox = Field(description="Effective bounding box of content inside margins")
    header_region: BoundingBox | None = None
    footer_region: BoundingBox | None = None
    column_count: int = Field(default=1, ge=1)
    columns: list[ColumnDefinition] = Field(default_factory=list)
    vertical_gaps: list[float] = Field(
        default_factory=list, description="Vertical distances between consecutive blocks"
    )
    horizontal_gutters: list[float] = Field(
        default_factory=list, description="Gutter widths between detected columns"
    )


class LayoutRegion(BaseModel):
    """A detected structural region on a page with genuine coordinates and spatial properties."""

    model_config = ConfigDict(frozen=True)

    region_id: str = Field(description="Stable unique region identifier e.g. 'reg_p12_1'")
    page_number: int = Field(ge=1)
    region_type: LayoutRegionType
    bbox: BoundingBox = Field(description="Genuine bounding box in PDF points")
    reading_order: int = Field(ge=0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    indentation_pts: float = Field(default=0.0, ge=0.0)
    alignment: str = Field(default="left", description="'left', 'right', 'center', or 'justified'")
    child_block_ids: list[str] = Field(default_factory=list)
    associated_caption_id: str | None = None
    associated_footnote_ids: list[str] = Field(default_factory=list)
    text_preview: str = Field(default="")
    provenance: str = Field(default="visual_layout_engine")
    metadata: dict[str, Any] = Field(default_factory=dict)


class VisualHierarchy(BaseModel):
    """Spatial and structural hierarchy relationships across page elements."""

    model_config = ConfigDict(frozen=True)

    heading_levels: dict[str, int] = Field(
        default_factory=dict, description="Mapping of region_id to heading level 1..6"
    )
    parent_child_relations: list[dict[str, str]] = Field(
        default_factory=list, description="Pairs of {'parent_id': ..., 'child_id': ...}"
    )
    table_caption_associations: list[dict[str, str]] = Field(
        default_factory=list, description="Pairs of {'table_id': ..., 'caption_id': ...}"
    )
    footnote_associations: list[dict[str, str]] = Field(
        default_factory=list, description="Pairs of {'target_id': ..., 'footnote_id': ...}"
    )


class RulingLine(BaseModel):
    """Vector path line detected on a page."""

    model_config = ConfigDict(frozen=True)

    line_id: str
    page_number: int
    orientation: str = Field(description="'horizontal' or 'vertical'")
    x1: float
    y1: float
    x2: float
    y2: float
    length_pts: float
    thickness_pts: float
    bbox: BoundingBox


class VisualLayoutAnalysisResult(BaseModel):
    """Complete output of visual layout analysis for an individual page."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    geometry: PageGeometry
    regions: list[LayoutRegion] = Field(default_factory=list)
    visual_hierarchy: VisualHierarchy = Field(default_factory=VisualHierarchy)
    ruling_lines: list[RulingLine] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
