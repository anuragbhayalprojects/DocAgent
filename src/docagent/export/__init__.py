"""Export Engine for DocAgent (Phase 2D).

Provides format adapters, atomic deliverable writing, formula injection defense,
and unified ExportManager for generating JSON, Markdown, CSV, XLSX, and DOCX reports.
"""

from docagent.export.base import (
    BaseExportAdapter,
    ExportFormat,
    ExportResult,
    atomic_export_write,
    sanitize_for_spreadsheet,
)
from docagent.export.csv_adapter import CSVExportAdapter
from docagent.export.docx_adapter import DOCXExportAdapter
from docagent.export.json_adapter import JSONExportAdapter
from docagent.export.manager import ExportError, ExportManager
from docagent.export.markdown_adapter import MarkdownExportAdapter
from docagent.export.pdf_adapter import PDFExportAdapter
from docagent.export.xlsx_adapter import XLSXExportAdapter

__all__ = [
    "BaseExportAdapter",
    "CSVExportAdapter",
    "DOCXExportAdapter",
    "ExportError",
    "ExportFormat",
    "ExportManager",
    "ExportResult",
    "JSONExportAdapter",
    "MarkdownExportAdapter",
    "PDFExportAdapter",
    "XLSXExportAdapter",
    "atomic_export_write",
    "sanitize_for_spreadsheet",
]
