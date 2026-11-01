"""Base Models, Constants, and Abstract Adapter for Export Engine (Phase 2D).

Provides common contracts for format-specific export adapters, atomic file
writing, workspace containment verification, and spreadsheet formula sanitization.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.reporting.models import GeneratedReport


class ExportFormat(StrEnum):
    """Supported export deliverable formats."""

    JSON = "json"
    MARKDOWN = "markdown"
    CSV = "csv"
    XLSX = "xlsx"
    DOCX = "docx"
    PDF = "pdf"


class ExportResult(BaseModel):
    """Result artifact metadata returned after successful export."""

    model_config = ConfigDict(frozen=True)

    export_id: str = Field(description="Unique export execution ID")
    format: ExportFormat = Field(description="Output format generated")
    output_path: str = Field(description="Normalized path to generated deliverable file")
    file_size_bytes: int = Field(ge=0, description="Size of exported file on disk")
    content_hash: str = Field(description="SHA-256 hash of the generated deliverable")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    report_id: str = Field(description="ID of source GeneratedReport")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional export details")


def sanitize_for_spreadsheet(val: Any) -> Any:
    """Sanitize strings against CSV/XLSX formula injection (CSV Injection / DDE).

    Prepends an apostrophe (') to any text value that begins with characters
    that trigger formula interpretation in Excel, LibreOffice, or Google Sheets
    (=, +, -, @, \\t, \\r).
    """
    if val is None:
        return ""
    if isinstance(val, (int, float, bool)):
        return val

    s = str(val)
    if not s:
        return ""

    # Formula trigger characters
    if s[0] in ("=", "+", "-", "@", "\t", "\r"):
        # Prepend single quote escape
        return f"'{s}"

    return s


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hash of a file."""
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def atomic_export_write(
    target_path: Path,
    write_fn: Callable[[Path], None],
) -> tuple[int, str]:
    """Execute write operation atomically using a temporary file and atomic rename.

    Returns:
        tuple[file_size_bytes, content_hash_sha256]
    """
    # Enforce workspace path containment
    if not validate_workspace_path(str(target_path), is_output=True):
        raise PermissionError(
            f"Export target path '{target_path}' violates workspace boundary constraints"
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path_str = tempfile.mkstemp(prefix="export_atomic_", dir=str(target_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_path_str)

    try:
        write_fn(tmp_path)
        # Flush and sync
        file_size = tmp_path.stat().st_size
        content_hash = compute_file_sha256(tmp_path)

        # Atomic rename/replace
        shutil.move(str(tmp_path), str(target_path))
        return file_size, content_hash
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


class BaseExportAdapter(ABC):
    """Abstract base class for format-specific report export adapters."""

    @property
    @abstractmethod
    def format(self) -> ExportFormat:
        """The export format supported by this adapter."""
        ...

    @abstractmethod
    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | None = None,
    ) -> ExportResult:
        """Export the generated report to the designated output path."""
        ...

    def _generate_export_id(self) -> str:
        return f"exp_{self.format.value}_{uuid.uuid4().hex[:8]}"
