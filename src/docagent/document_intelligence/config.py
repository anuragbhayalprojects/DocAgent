"""Validated Configuration Models for Document Intelligence Ingestion."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class IngestionConfig(BaseModel):
    """Configuration constraints and limits for document ingestion."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    max_file_size_bytes: int = Field(
        default=52428800, gt=0, description="Maximum allowable file size in bytes (default: 50MB)"
    )
    max_pages: int = Field(default=500, gt=0, description="Maximum allowable page count per PDF")
    max_decompressed_stream_bytes: int = Field(
        default=5242880, gt=0, description="Maximum decompressed stream bytes (default: 5MB)"
    )
    max_cumulative_decompressed_bytes: int = Field(
        default=26214400,
        gt=0,
        description="Maximum cumulative decompressed stream bytes (default: 25MB)",
    )
    max_inspected_streams: int = Field(
        default=1000, gt=0, description="Maximum number of streams inspected across document"
    )
    max_inspection_time_seconds: float = Field(
        default=30.0, gt=0.0, description="Maximum inspection runtime ceiling in seconds"
    )
    allowed_mime_types: list[str] = Field(
        default_factory=lambda: ["application/pdf", "image/png", "image/jpeg"]
    )
    default_rendering_dpi: int = Field(default=150, gt=0, le=600)
    max_rendering_dpi: int = Field(default=300, gt=0, le=600)
    max_dimension_pixels: int = Field(default=10000, gt=0)
    storage_root: Path = Field(default=Path("data/processed"))
    staging_root: Path = Field(default=Path("data/temporary"))
    duplicate_strategy: str = Field(default="return_existing")
    timeout_seconds: float = Field(default=30.0, gt=0.0)


class ExtractionConfig(BaseModel):
    """Configuration options and bounds for Phase 2B document extraction."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    max_file_size_bytes: int = Field(
        default=52428800, gt=0, description="Maximum allowable file size in bytes (default: 50MB)"
    )
    ocr_engine: str = Field(
        default="tesseract", description="OCR engine adapter: 'tesseract' or 'mock'"
    )
    ocr_language: str = Field(default="eng", description="OCR target language")
    ocr_confidence_threshold: float = Field(
        default=0.0, ge=0.0, le=100.0, description="Minimum OCR word confidence threshold"
    )
    extract_tables: bool = Field(default=True, description="Enable tabular region extraction")
    extract_figures: bool = Field(default=True, description="Enable image and figure extraction")
    rendering_dpi: int = Field(
        default=150, gt=0, le=600, description="DPI for raster rendering during OCR"
    )
    output_artifacts_dir: Path = Field(default=Path("data/artifacts/extractions"))
    figures_artifacts_dir: Path = Field(default=Path("data/artifacts/figures"))
    max_figure_dimension_pixels: int = Field(
        default=10000, gt=0, description="Maximum image width or height in pixels"
    )
    max_figure_bytes: int = Field(
        default=26214400, gt=0, description="Maximum extracted figure file size in bytes (25MB)"
    )
    tesseract_cmd: str | None = Field(default=None, description="Optional custom tesseract path")
    timeout_seconds: float = Field(default=60.0, gt=0.0)

    @property
    def extractions_dir(self) -> Path:
        """Alias for output_artifacts_dir."""
        return self.output_artifacts_dir

    @property
    def figures_dir(self) -> Path:
        """Alias for figures_artifacts_dir."""
        return self.figures_artifacts_dir

    @property
    def render_dpi(self) -> int:
        """Alias for rendering_dpi."""
        return self.rendering_dpi


def load_ingestion_config(config_path: Path | str | None = None) -> IngestionConfig:
    """Load and validate ingestion configuration from YAML."""
    path = Path(config_path) if config_path else Path("config/document_intelligence/ingestion.yaml")
    if not path.exists():
        return IngestionConfig()

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
        if isinstance(data, dict) and "ingestion" in data:
            return IngestionConfig.model_validate(data["ingestion"])
    except Exception:
        pass
    return IngestionConfig()


def load_extraction_config(config_path: Path | str | None = None) -> ExtractionConfig:
    """Load and validate extraction configuration from YAML."""
    path = (
        Path(config_path) if config_path else Path("config/document_intelligence/extraction.yaml")
    )
    if not path.exists():
        return ExtractionConfig()

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
        if isinstance(data, dict) and "extraction" in data:
            return ExtractionConfig.model_validate(data["extraction"])
    except Exception:
        pass
    return ExtractionConfig()
