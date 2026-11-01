"""Base OCR Adapter Interface and Domain Models for DocAgent."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.extraction.models import BoundingBox


class OCRWord(BaseModel):
    """Word-level OCR result with coordinates and confidence."""

    model_config = ConfigDict(frozen=True)

    word_id: str
    text: str
    bbox: BoundingBox
    confidence: float = Field(ge=0.0, le=100.0)


class OCRLine(BaseModel):
    """Line-level OCR aggregation."""

    model_config = ConfigDict(frozen=True)

    line_id: str
    text: str
    bbox: BoundingBox
    words: list[OCRWord] = Field(default_factory=list)


class OCRBlock(BaseModel):
    """Block-level OCR aggregation (e.g. paragraph or text area)."""

    model_config = ConfigDict(frozen=True)

    block_id: str
    text: str
    bbox: BoundingBox
    lines: list[OCRLine] = Field(default_factory=list)
    confidence: float | None = None


class OCROutput(BaseModel):
    """Complete output returned by an OCR engine adapter."""

    text: str
    blocks: list[OCRBlock] = Field(default_factory=list)
    engine_name: str
    engine_version: str
    language: str
    confidence: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class BaseOCRAdapter(ABC):
    """Abstract interface for local and pluggable OCR engines."""

    @abstractmethod
    def ocr_image(
        self,
        image_path: Path | str,
        language: str = "eng",
        page_width_pts: float | None = None,
        page_height_pts: float | None = None,
        image_dpi: int = 150,
        **kwargs: object,
    ) -> OCROutput:
        """Process an image file through the OCR engine and return structured tokens."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the underlying OCR engine and dependencies are installed and ready."""
