"""Domain Models for Technical File Identification and PDF Modality Detection."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DocumentModality(StrEnum):
    """Technical modality classification of document content."""

    DIGITAL = "DIGITAL"  # Native digital text streams and fonts present across pages
    SCANNED = "SCANNED"  # Image-only page content without native text streams
    MIXED = "MIXED"  # Composite document containing both digital text and scanned pages
    IMAGE = "IMAGE"  # Standalone raster image format (PNG, JPEG)
    UNKNOWN = "UNKNOWN"


class PageIdentificationResult(BaseModel):
    """Detailed technical inspection result for a single document page."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    page_number: int = Field(..., ge=1, description="1-indexed page number")
    width_pts: float = Field(..., ge=0.0, description="Page width in points (1/72 inch)")
    height_pts: float = Field(..., ge=0.0, description="Page height in points (1/72 inch)")
    rotation: int = Field(default=0, description="Page rotation in degrees (0, 90, 180, 270)")
    has_text: bool = Field(default=False, description="Whether native text streams exist on page")
    has_images: bool = Field(
        default=False, description="Whether raster image XObjects exist on page"
    )
    has_unsupported_filters: bool = Field(
        default=False, description="Whether page contents use unsupported stream filters"
    )
    modality: DocumentModality = Field(
        default=DocumentModality.UNKNOWN, description="Page-level modality"
    )
    inspection_notes: list[str] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentIdentificationResult(BaseModel):
    """Authoritative, versioned technical identification output for an ingested file."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    version: str = Field(default="1.0", description="Schema specification version")
    detected_format: str = Field(..., description="Format family: pdf, png, jpeg, unknown")
    mime_type: str = Field(..., description="Verified MIME type via magic bytes")
    is_valid_format: bool = Field(..., description="Whether file conforms to format signature")
    is_encrypted: bool = Field(default=False, description="Whether file is password-protected")
    is_readable: bool = Field(default=True, description="Whether content is readable/decryptable")
    page_count: int = Field(default=1, ge=0, description="Total number of pages")
    modality: DocumentModality = Field(
        default=DocumentModality.UNKNOWN, description="Document-level modality"
    )
    pages: list[PageIdentificationResult] = Field(
        default_factory=list, description="Per-page inspection records"
    )
    error_message: str | None = Field(default=None)
