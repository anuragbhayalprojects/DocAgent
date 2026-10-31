"""Domain Models for Document Ingestion and Content-Addressed Storage."""

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DocumentStatus(StrEnum):
    """Processing status lifecycle of a registered document."""

    PENDING = "PENDING"
    INGESTED = "INGESTED"
    IDENTIFIED = "IDENTIFIED"
    FAILED = "FAILED"


class DocumentRecord(BaseModel):
    """Authoritative metadata and provenance record for an ingested document."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_id: str = Field(..., description="Unique document identifier e.g. doc_<hash[:16]>")
    file_hash: str = Field(..., description="SHA-256 checksum of original file content")
    original_filename: str = Field(..., description="Original filename provided at upload")
    file_size_bytes: int = Field(..., ge=0, description="Exact file size in bytes")
    mime_type: str = Field(..., description="Detected MIME type (via magic bytes)")
    detected_format: str = Field(..., description="Detected file format (pdf, png, jpeg)")
    storage_path: Path = Field(..., description="Content-addressed path in local storage")
    status: DocumentStatus = Field(default=DocumentStatus.PENDING)
    created_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(),
        description="Ingestion timestamp in UTC ISO-8601",
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(),
        description="Last update timestamp in UTC ISO-8601",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Custom provenance metadata")


class IngestionResult(BaseModel):
    """Structured result returned by the document ingestion service."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    document: DocumentRecord
    is_duplicate: bool = Field(default=False, description="Whether file hash already existed")
    storage_duration_ms: float = Field(default=0.0)
    error: str | None = Field(default=None)
