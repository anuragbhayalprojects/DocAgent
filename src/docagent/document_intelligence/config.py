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
