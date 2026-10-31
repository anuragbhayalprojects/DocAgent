"""Document Ingestion Service with Content-Addressed Storage and Duplicate Detection."""

import hashlib
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

from docagent.agent_governance.autonomy import validate_workspace_path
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


def _atomic_store_file(src: Path, dest_path: Path, expected_hash: str, expected_size: int) -> None:
    """Store file atomically in content-addressed storage (2A-M02).

    Verifies existing file integrity if present. If missing or corrupted,
    copies to an ephemeral temporary file in the same directory, flushes,
    verifies SHA-256 and size, and atomically promotes via os.replace.
    """
    # 1. If destination already exists, verify its integrity
    if dest_path.exists():
        try:
            if dest_path.stat().st_size == expected_size:
                hasher = hashlib.sha256()
                with dest_path.open("rb") as f:
                    while chunk := f.read(65536):
                        hasher.update(chunk)
                if hasher.hexdigest() == expected_hash:
                    return
        except OSError:
            pass
        # Corrupted or incomplete file detected; unlink it before re-promoting
        dest_path.unlink(missing_ok=True)

    bucket_dir = dest_path.parent
    bucket_dir.mkdir(parents=True, exist_ok=True)
    temp_dest = bucket_dir / f".tmp_{expected_hash[:8]}_{uuid.uuid4().hex[:8]}"

    try:
        copy_hasher = hashlib.sha256()
        copied_bytes = 0
        with src.open("rb") as f_in, temp_dest.open("wb") as f_out:
            while chunk := f_in.read(65536):
                f_out.write(chunk)
                copy_hasher.update(chunk)
                copied_bytes += len(chunk)
            f_out.flush()
            os.fsync(f_out.fileno())

        if copied_bytes != expected_size:
            raise IngestionError(
                f"Atomic copy size mismatch: expected {expected_size} bytes, "
                f"wrote {copied_bytes} bytes"
            )
        copied_hash = copy_hasher.hexdigest()
        if copied_hash != expected_hash:
            raise IngestionError(
                f"Atomic copy hash mismatch: expected {expected_hash}, computed {copied_hash}"
            )

        os.replace(temp_dest, dest_path)
    except Exception:
        temp_dest.unlink(missing_ok=True)
        raise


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

        # Validate workspace path containment (2A-M01)
        if not validate_workspace_path(src, is_output=False):
            raise IngestionError(
                f"Source path '{src}' violates designated workspace containment boundaries"
            )
        if not validate_workspace_path(self.config.storage_root, is_output=True):
            raise IngestionError(
                f"Storage root '{self.config.storage_root}' "
                "violates workspace containment boundaries"
            )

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

        # Atomic content-addressed storage promotion with integrity verification (2A-M02)
        _atomic_store_file(src, dest_path, file_hash, file_size)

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
