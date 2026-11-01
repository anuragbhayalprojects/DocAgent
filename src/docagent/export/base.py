"""Base Models, Constants, and Abstract Adapter for Export Engine (Phase 2D).

Provides common contracts for format-specific export adapters, atomic file
writing, workspace containment verification, and spreadsheet formula sanitization.
"""

from __future__ import annotations

import hashlib
import os
import re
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


class ExportOptions(BaseModel):
    """Configuration options for report deliverable export."""

    model_config = ConfigDict(frozen=True)

    overwrite: bool = Field(
        default=False, description="Whether to overwrite existing destination file"
    )
    include_tables: bool = Field(default=True, description="Whether to include tabular data")
    include_findings: bool = Field(default=True, description="Whether to include findings")
    include_citations: bool = Field(default=True, description="Whether to include citations")
    table_id: str | None = Field(default=None, description="Optional single table ID to filter")
    extra: dict[str, Any] = Field(
        default_factory=dict, description="Format-specific adapter options"
    )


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


_STRICT_NUMERIC_RE = re.compile(
    r"""
    ^
    # Optional leading accounting opening parenthesis
    (?P<open_paren>\()?
    \s*
    # Optional sign 1
    (?P<sign1>[+-])?
    \s*
    # Optional currency prefix (symbol or 3-letter ISO code / abbreviation)
    (?P<curr_pre>(?:[\$€£¥₹]|(?:Rs\.?|INR|USD|EUR|GBP)\b))?
    \s*
    # Optional sign 2 (e.g. $ -100 or - $100)
    (?P<sign2>[+-])?
    \s*
    # Numeric portion
    (?P<number>
        \d+(?:\.\d+)?                            # Plain integer/decimal
        |
        \d{1,3}(?:,\d{3})+(?:\.\d+)?             # Western 3-digit comma grouping
        |
        \d{1,3}(?:,\d{2})*(?:,\d{3})+(?:\.\d+)?  # South Asian / Indian 2-digit comma grouping
    )
    \s*
    # Optional currency suffix
    (?P<curr_suf>(?:[\$€£¥₹]|(?:Rs\.?|INR|USD|EUR|GBP)\b))?
    \s*
    # Optional percentage sign
    (?P<percent>%)?
    \s*
    # Matching accounting closing parenthesis if open paren present
    (?(open_paren)\))
    $
    """,
    re.VERBOSE | re.IGNORECASE,
)


def is_strictly_numeric_string(val: str) -> bool:
    """Validate whether an input string is strictly a recognized numeric or financial figure.

    Distinguishes legitimate numbers (including negative numbers and accounting parentheses)
    from untrusted text or executable formula triggers.
    """
    s = val.strip()
    if not s:
        return False
    m = _STRICT_NUMERIC_RE.match(s)
    if not m:
        return False
    # Prohibit conflicting dual signs (e.g. "+-100" or "--100")
    if m.group("sign1") and m.group("sign2"):
        return False
    # Prohibit dual prefix and suffix currencies
    return not (m.group("curr_pre") and m.group("curr_suf"))


def sanitize_for_spreadsheet(val: Any) -> Any:
    """Sanitize values against CSV/XLSX formula injection (CSV Injection / CWE-1236 / DDE).

    Neutralizes untrusted strings that begin with formula execution triggers
    (=, +, -, @, \\t, \\r, \\n) even when preceded by leading whitespace.
    Distinguishes strictly recognized legitimate numbers, negative values,
    percentages, and currency strings, preserving their numeric representation
    without prepending escaping single quotes.
    """
    if val is None:
        return ""
    if isinstance(val, (int, float, bool)):
        return val

    s = str(val)
    if not s:
        return ""

    # Control characters at the beginning of cell are unsafe formula/layout triggers
    if s[0] in ("\t", "\r", "\n"):
        return f"'{s}"

    # Inspect the first non-space character to prevent leading-whitespace formula bypasses
    s_lstrip = s.lstrip(" ")
    if not s_lstrip:
        return s

    # Formula trigger characters in Excel, LibreOffice, and Google Sheets
    if s_lstrip[0] in ("=", "+", "-", "@", "\t", "\r"):
        # For negative numbers, distinguish strictly legitimate numeric/financial representations
        if s_lstrip[0] == "-" and is_strictly_numeric_string(s_lstrip):
            return s
        # Prepend single quote escape to untrusted formula triggers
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
    *,
    overwrite: bool = False,
) -> tuple[int, str]:
    """Execute write operation atomically using a temporary file and safe promotion.

    Implements a strict, cross-platform no-clobber guarantee when overwrite=False,
    preventing concurrent exports or pre-existing files from being silently replaced.

    Parameters:
        target_path: Intended final destination path within the workspace.
        write_fn: Callback taking temporary Path and performing write operations.
        overwrite: When False, raises FileExistsError if target_path already exists.
            When True, atomically replaces target_path.

    Returns:
        tuple[file_size_bytes, content_hash_sha256]
    """
    # Enforce workspace path containment
    if not validate_workspace_path(str(target_path), is_output=True):
        raise PermissionError(
            f"Export target path '{target_path}' violates workspace boundary constraints"
        )

    # 1. Pre-write existence check (and symlink check)
    if not overwrite and (target_path.exists() or target_path.is_symlink()):
        raise FileExistsError(
            f"Export target path '{target_path}' already exists and overwrite is False"
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path_str = tempfile.mkstemp(prefix="export_atomic_", dir=str(target_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_path_str)

    try:
        write_fn(tmp_path)
        file_size = tmp_path.stat().st_size
        content_hash = compute_file_sha256(tmp_path)

        if not overwrite:
            # Atomic no-clobber promotion to avoid TOCTOU race condition
            try:
                os.link(str(tmp_path), str(target_path))
                tmp_path.unlink()
            except FileExistsError:
                raise FileExistsError(
                    f"Export target path '{target_path}' already exists and overwrite is False"
                ) from None
            except OSError:
                # Fallback for filesystems that do not support hardlinks
                if target_path.exists() or target_path.is_symlink():
                    raise FileExistsError(
                        f"Export target path '{target_path}' already exists and overwrite is False"
                    ) from None
                os.replace(str(tmp_path), str(target_path))
        else:
            # Atomic replace
            os.replace(str(tmp_path), str(target_path))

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
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        """Export the generated report to the designated output path."""
        ...

    def _generate_export_id(self) -> str:
        return f"exp_{self.format.value}_{uuid.uuid4().hex[:8]}"
