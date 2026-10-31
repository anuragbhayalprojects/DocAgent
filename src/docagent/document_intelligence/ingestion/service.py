"""Document Ingestion Service with Content-Addressed Storage and Duplicate Detection."""

import hashlib
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from docagent.document_intelligence.config import IngestionConfig, load_ingestion_config
from docagent.document_intelligence.identification.detector import FileFormatDetector
from docagent.document_intelligence.ingestion.models import (
    DocumentRecord,
    DocumentStatus,
    IngestionResult,
)
from docagent.persistence.repository import TaskRepository

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    """Raised when document ingestion fails validation or storage rules."""


class DocumentIngestionService:
    """Orchestrates document registration, hashing, integrity validation, and content storage."""

    def __init__(
        self,
        repository: TaskRepository | None = None,
        config: IngestionConfig | None = None,
    ) -> None:
        self.repository = repository
        self.config = config or load_ingestion_config()

    def ingest_file(
        self,
        source_path: Path | str,
        original_filename: str | None = None,
        custom_metadata: dict[str, Any] | None = None,
    ) -> IngestionResult:
        """Register, validate, hash, and store a document in content-addressed storage."""
        start_time = time.perf_counter()
        src = Path(source_path)

        if not src.exists():
            raise IngestionError(f"Source file does not exist: {src}")

        if not src.is_file():
            raise IngestionError(f"Source path is not a regular file: {src}")

        # Check file size against config
        file_size = src.stat().st_size
        if file_size == 0:
            raise IngestionError(f"Cannot ingest empty file (0 bytes): {src}")
        if file_size > self.config.max_file_size_bytes:
            raise IngestionError(
                f"File size ({file_size} bytes) exceeds maximum allowable limit of "
                f"{self.config.max_file_size_bytes} bytes"
            )

        # Compute SHA-256 hash
        hasher = hashlib.sha256()
        with src.open("rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        file_hash = hasher.hexdigest()

        # Duplicate check against repository
        if self.repository is not None and hasattr(self.repository, "get_document_by_hash"):
            existing = self.repository.get_document_by_hash(file_hash)
            if existing:
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return IngestionResult(
                    document=existing,
                    is_duplicate=True,
                    storage_duration_ms=duration_ms,
                )

        # File signature & format detection
        detected_format, mime_type, is_valid, format_error = FileFormatDetector.detect(src)
        if not is_valid:
            raise IngestionError(
                f"File format integrity validation failed for '{src.name}': {format_error}"
            )

        if mime_type not in self.config.allowed_mime_types:
            raise IngestionError(
                f"MIME type '{mime_type}' is not in allowed types: {self.config.allowed_mime_types}"
            )

        # Preserve original filename
        fname = original_filename or src.name
        ext = detected_format.lower()
        if ext == "jpeg":
            ext = "jpg"

        # Content-addressed destination: storage_root / hash[:2] / hash.ext
        bucket_dir = self.config.storage_root.resolve() / file_hash[:2]
        bucket_dir.mkdir(parents=True, exist_ok=True)
        dest_path = bucket_dir / f"{file_hash}.{ext}"

        # Safe copy without modifying source file
        if not dest_path.exists():
            shutil.copy2(src, dest_path)

        doc_id = f"doc_{file_hash[:16]}"
        metadata = custom_metadata or {}
        metadata.update(
            {
                "original_path": str(src.resolve()),
                "source_extension": src.suffix.lower(),
                "file_hash_sha256": file_hash,
            }
        )

        doc_record = DocumentRecord(
            document_id=doc_id,
            file_hash=file_hash,
            original_filename=fname,
            file_size_bytes=file_size,
            mime_type=mime_type,
            detected_format=detected_format,
            storage_path=dest_path,
            status=DocumentStatus.INGESTED,
            metadata=metadata,
        )

        # Persist to repository if available
        if self.repository is not None and hasattr(self.repository, "save_document"):
            self.repository.save_document(doc_record)

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        return IngestionResult(
            document=doc_record,
            is_duplicate=False,
            storage_duration_ms=duration_ms,
        )
