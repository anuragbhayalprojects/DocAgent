"""Domain Models for PDF Page Rendering."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class RenderedPage(BaseModel):
    """Metadata and storage information for a rasterized PDF page image."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    page_number: int = Field(..., ge=1, description="1-indexed page number")
    width_px: int = Field(..., gt=0, description="Rasterized image width in pixels")
    height_px: int = Field(..., gt=0, description="Rasterized image height in pixels")
    dpi: int = Field(..., gt=0, description="DPI resolution used during rendering")
    image_format: str = Field(default="png", description="Image format (png, ppm, jpeg)")
    image_path: Path = Field(..., description="File path to rendered image on disk")
    file_size_bytes: int = Field(default=0, ge=0, description="Size of generated image in bytes")
    render_duration_ms: float = Field(default=0.0, description="Rendering duration in milliseconds")
