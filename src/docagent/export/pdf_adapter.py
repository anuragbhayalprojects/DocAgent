"""PDF Export Adapter Contract for DocAgent (Phase 2D).

Defines the contract for PDF report export. Direct high-fidelity PDF typesetting
is scheduled as a follow-on adapter (ADR-0025); callers are directed to DOCX or Markdown.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from docagent.export.base import (
    BaseExportAdapter,
    ExportFormat,
    ExportOptions,
    ExportResult,
)
from docagent.reporting.models import GeneratedReport

logger = logging.getLogger(__name__)


class PDFExportAdapter(BaseExportAdapter):
    """PDF export adapter contract (follow-on implementation per ADR-0025)."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.PDF

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        raise NotImplementedError(
            "Direct PDF export adapter is scheduled for follow-on implementation (ADR-0025). "
            "Please export to DOCX, Markdown, or XLSX, or convert exported DOCX to PDF using "
            "external headless tooling."
        )
