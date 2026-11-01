"""CSV Export Adapter for DocAgent (Phase 2D).

Renders tabular data and structured findings into CSV deliverables with
mandatory spreadsheet formula injection defense (ADR-0025).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from docagent.export.base import (
    BaseExportAdapter,
    ExportFormat,
    ExportOptions,
    ExportResult,
    atomic_export_write,
    sanitize_for_spreadsheet,
)
from docagent.reporting.models import GeneratedReport


class CSVExportAdapter(BaseExportAdapter):
    """Exports Report findings and tables to CSV with formula injection defense."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.CSV

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        overwrite = False
        target_table_id = None
        export_target = "tables_or_findings"
        if isinstance(options, ExportOptions):
            overwrite = options.overwrite
            target_table_id = options.table_id
            export_target = str(options.extra.get("target", "tables_or_findings"))
        elif isinstance(options, dict):
            overwrite = bool(options.get("overwrite", False))
            target_table_id = options.get("table_id")
            export_target = options.get("target", "tables_or_findings")

        def write_file(dest: Path) -> None:
            with open(dest, "w", newline="", encoding="utf-8") as csvfile:
                writer = csv.writer(csvfile, quoting=csv.QUOTE_MINIMAL)

                if export_target == "findings" or (
                    export_target == "tables_or_findings" and not report.tables
                ):
                    # Export consolidated findings
                    writer.writerow(
                        [
                            "Finding ID",
                            "Category",
                            "Title",
                            "Description",
                            "Raw Value",
                            "Normalized Value",
                            "Unit",
                            "Period",
                            "Pages",
                            "Evidence References",
                            "Classification",
                            "Validation Status",
                        ]
                    )
                    for f in report.findings:
                        writer.writerow(
                            [
                                sanitize_for_spreadsheet(f.finding_id),
                                sanitize_for_spreadsheet(f.category),
                                sanitize_for_spreadsheet(f.title),
                                sanitize_for_spreadsheet(f.description),
                                sanitize_for_spreadsheet(f.raw_value),
                                sanitize_for_spreadsheet(f.normalized_value),
                                sanitize_for_spreadsheet(f.unit),
                                sanitize_for_spreadsheet(f.period),
                                sanitize_for_spreadsheet(", ".join(map(str, f.pages))),
                                sanitize_for_spreadsheet("; ".join(f.evidence_refs)),
                                sanitize_for_spreadsheet(f.classification.value),
                                sanitize_for_spreadsheet(f.validation_status.value),
                            ]
                        )
                else:
                    # Export tables
                    selected_tables = (
                        [t for t in report.tables if t.table_id == target_table_id]
                        if target_table_id
                        else report.tables
                    )

                    for idx, tbl in enumerate(selected_tables):
                        if idx > 0:
                            writer.writerow([])  # Blank line separator between tables
                        writer.writerow(
                            [sanitize_for_spreadsheet(f"# {tbl.title} (Page {tbl.page_number})")]
                        )
                        if tbl.headers:
                            writer.writerow([sanitize_for_spreadsheet(h) for h in tbl.headers])
                        for row in tbl.rows:
                            writer.writerow([sanitize_for_spreadsheet(c) for c in row])

        file_size, content_hash = atomic_export_write(output_path, write_file, overwrite=overwrite)

        return ExportResult(
            export_id=self._generate_export_id(),
            format=self.format,
            output_path=str(output_path),
            file_size_bytes=file_size,
            content_hash=content_hash,
            report_id=report.report_id,
            metadata={"tables_count": len(report.tables), "findings_count": len(report.findings)},
        )
