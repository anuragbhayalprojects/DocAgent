"""Export Manager Coordinating Report Deliverable Adapters (Phase 2D).

Provides unified entry point for report export with pre/post-export validation,
format routing, atomic writing, and workspace boundary enforcement.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.export.base import (
    BaseExportAdapter,
    ExportFormat,
    ExportOptions,
    ExportResult,
)
from docagent.export.csv_adapter import CSVExportAdapter
from docagent.export.docx_adapter import DOCXExportAdapter
from docagent.export.json_adapter import JSONExportAdapter
from docagent.export.markdown_adapter import MarkdownExportAdapter
from docagent.export.pdf_adapter import PDFExportAdapter
from docagent.export.xlsx_adapter import XLSXExportAdapter
from docagent.reporting.models import GeneratedReport

logger = logging.getLogger(__name__)


class ExportError(Exception):
    """Raised when an export operation fails or violates deliverable constraints."""


class ExportManager:
    """Coordinates format adapters and governs deliverable creation."""

    def __init__(self) -> None:
        self._adapters: dict[ExportFormat, BaseExportAdapter] = {}
        self._register_default_adapters()

    def register_adapter(self, adapter: BaseExportAdapter) -> None:
        """Register a format-specific export adapter."""
        self._adapters[adapter.format] = adapter

    def get_adapter(self, export_format: ExportFormat | str) -> BaseExportAdapter:
        """Retrieve adapter for specified format."""
        if isinstance(export_format, str):
            try:
                export_format = ExportFormat(export_format.lower())
            except ValueError:
                raise KeyError(
                    f"No export adapter registered for format '{export_format}'"
                ) from None

        if export_format not in self._adapters:
            raise KeyError(f"No export adapter registered for format '{export_format.value}'")
        return self._adapters[export_format]

    def export(
        self,
        report: GeneratedReport,
        format: ExportFormat | str,
        output_path: Path | str,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        """Export report deliverable with security, overwrite and integrity checks."""
        dest_path = Path(output_path).resolve()

        # Enforce workspace containment
        if not validate_workspace_path(str(dest_path), is_output=True):
            raise PermissionError(
                f"Export destination path '{dest_path}' violates workspace boundary containment"
            )

        # Enforce safe overwrite behavior
        overwrite = False
        if isinstance(options, ExportOptions):
            overwrite = options.overwrite
        elif isinstance(options, dict):
            overwrite = bool(options.get("overwrite", False))

        if not overwrite and (dest_path.exists() or dest_path.is_symlink()):
            raise FileExistsError(
                f"Export destination path '{dest_path}' already exists and overwrite is False"
            )

        adapter = self.get_adapter(format)
        result = adapter.export(report=report, output_path=dest_path, options=options)

        # Post-export verification
        if not dest_path.exists():
            raise ExportError(f"Post-export verification failed: file '{dest_path}' does not exist")
        if dest_path.stat().st_size == 0:
            raise ExportError(
                f"Post-export verification failed: exported file '{dest_path}' is empty"
            )

        return result

    def _register_default_adapters(self) -> None:
        """Register built-in Phase 2D adapters."""
        self.register_adapter(JSONExportAdapter())
        self.register_adapter(MarkdownExportAdapter())
        self.register_adapter(CSVExportAdapter())
        self.register_adapter(XLSXExportAdapter())
        self.register_adapter(DOCXExportAdapter())
        self.register_adapter(PDFExportAdapter())
