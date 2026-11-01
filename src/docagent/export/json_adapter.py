"""JSON Export Adapter for DocAgent (Phase 2D).

Serializes GeneratedReport instances into structured, validated JSON deliverables.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from docagent.export.base import (
    BaseExportAdapter,
    ExportFormat,
    ExportOptions,
    ExportResult,
    atomic_export_write,
)
from docagent.reporting.models import GeneratedReport


class JSONExportAdapter(BaseExportAdapter):
    """Exports GeneratedReport as formatted JSON."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.JSON

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        overwrite = False
        indent = 2
        ensure_ascii = False
        if isinstance(options, ExportOptions):
            overwrite = options.overwrite
            indent = int(options.extra.get("indent", 2))
            ensure_ascii = bool(options.extra.get("ensure_ascii", False))
        elif isinstance(options, dict):
            overwrite = bool(options.get("overwrite", False))
            indent = options.get("indent", 2)
            ensure_ascii = options.get("ensure_ascii", False)

        def write_file(dest: Path) -> None:
            data = report.model_dump(mode="json")
            dest.write_text(
                json.dumps(data, indent=indent, ensure_ascii=ensure_ascii),
                encoding="utf-8",
            )

        file_size, content_hash = atomic_export_write(output_path, write_file, overwrite=overwrite)

        return ExportResult(
            export_id=self._generate_export_id(),
            format=self.format,
            output_path=str(output_path),
            file_size_bytes=file_size,
            content_hash=content_hash,
            report_id=report.report_id,
            metadata={"sections_count": len(report.sections), "tables_count": len(report.tables)},
        )
