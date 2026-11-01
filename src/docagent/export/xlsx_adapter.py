"""Excel (XLSX) Export Adapter for DocAgent (Phase 2D).

Renders multi-sheet workbooks with Summary, Sections, Findings, Tables, and
Citations sheets using openpyxl, enforcing spreadsheet formula injection defense.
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
    atomic_export_write,
    sanitize_for_spreadsheet,
)
from docagent.reporting.models import GeneratedReport

logger = logging.getLogger(__name__)


def _format_cell_value(val: Any) -> Any:
    """Format cell value for XLSX, preserving typed numbers and converting clean numeric strings."""
    sanitized = sanitize_for_spreadsheet(val)
    if isinstance(sanitized, str) and not sanitized.startswith("'"):
        clean = sanitized.strip().replace(",", "")
        try:
            if "." in clean:
                return float(clean)
            return int(clean)
        except ValueError:
            pass
    return sanitized


class XLSXExportAdapter(BaseExportAdapter):
    """Exports GeneratedReport as multi-sheet styled XLSX workbook."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.XLSX

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        try:
            import openpyxl
            from openpyxl.styles import Border, Font, PatternFill, Side
            from openpyxl.utils import get_column_letter
        except ImportError as e:
            raise ImportError(
                "openpyxl is required for XLSX export. Install with 'uv pip install openpyxl'."
            ) from e

        def write_file(dest: Path) -> None:
            wb = openpyxl.Workbook()
            # Remove default active sheet later or use it as Summary
            summary_ws = wb.active
            summary_ws.title = "Summary"

            header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
            header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            bold_font = Font(name="Calibri", size=11, bold=True)
            normal_font = Font(name="Calibri", size=10)
            thin_border = Border(
                left=Side(style="thin", color="D9D9D9"),
                right=Side(style="thin", color="D9D9D9"),
                top=Side(style="thin", color="D9D9D9"),
                bottom=Side(style="thin", color="D9D9D9"),
            )

            # -------------------------------------------------------------
            # Sheet 1: Summary
            # -------------------------------------------------------------
            summary_ws.append(["DocAgent Report Deliverable", ""])
            summary_ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="1F497D")

            summary_rows = [
                ("Report ID", report.report_id),
                ("Report Title", report.title),
                ("Report Type", report.report_type.value),
                ("Template", f"{report.template_name} (v{report.template_version})"),
                ("Generated At", report.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC")),
                ("Organization", report.metadata.organization or "—"),
                ("Reporting Period", report.metadata.reporting_period or "—"),
                ("Source Document IDs", ", ".join(report.document_ids)),
                ("Source SHA-256 Hashes", ", ".join(report.source_hashes)),
                ("Validation Status", report.validation_summary.get("valid", True)),
                ("Total Sections", len(report.sections)),
                ("Total Tables", len(report.tables)),
                ("Total Findings", len(report.findings)),
                ("Total Citations", len(report.citations)),
            ]
            for label, val in summary_rows:
                summary_ws.append([label, sanitize_for_spreadsheet(val)])

            for r in range(2, len(summary_rows) + 2):
                cell_a = summary_ws.cell(row=r, column=1)
                cell_b = summary_ws.cell(row=r, column=2)
                cell_a.font = bold_font
                cell_b.font = normal_font
                cell_a.border = thin_border
                cell_b.border = thin_border

            # Limitations
            if report.limitations:
                summary_ws.append([])
                summary_ws.append(["Limitations & Analytical Boundaries", ""])
                row_idx = summary_ws.max_row
                summary_ws.cell(row=row_idx, column=1).font = bold_font
                for lim in report.limitations:
                    summary_ws.append(["•", sanitize_for_spreadsheet(lim)])
                    summary_ws.cell(row=summary_ws.max_row, column=2).font = normal_font

            # -------------------------------------------------------------
            # Sheet 2: Sections
            # -------------------------------------------------------------
            sec_ws = wb.create_sheet(title="Sections")
            sec_headers = ["Order", "Section ID", "Title", "Required", "Content", "Citations"]
            sec_ws.append(sec_headers)
            for col_idx in range(1, len(sec_headers) + 1):
                cell = sec_ws.cell(row=1, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font

            for sec in report.sections:
                sec_ws.append(
                    [
                        sec.order,
                        sec.section_id,
                        sec.title,
                        "Yes" if sec.required else "No",
                        sanitize_for_spreadsheet(sec.content),
                        sanitize_for_spreadsheet(", ".join(sec.citations)),
                    ]
                )
                for col_idx in range(1, len(sec_headers) + 1):
                    sec_ws.cell(row=sec_ws.max_row, column=col_idx).font = normal_font
                    sec_ws.cell(row=sec_ws.max_row, column=col_idx).border = thin_border

            sec_ws.freeze_panes = "A2"

            # -------------------------------------------------------------
            # Sheet 3: Findings
            # -------------------------------------------------------------
            find_ws = wb.create_sheet(title="Findings")
            find_headers = [
                "Finding ID",
                "Category",
                "Title",
                "Description",
                "Raw Value",
                "Normalized Value",
                "Unit",
                "Period",
                "Pages",
                "Evidence Refs",
                "Classification",
                "Validation Status",
            ]
            find_ws.append(find_headers)
            for col_idx in range(1, len(find_headers) + 1):
                cell = find_ws.cell(row=1, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font

            for f in report.findings:
                find_ws.append(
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
                for col_idx in range(1, len(find_headers) + 1):
                    find_ws.cell(row=find_ws.max_row, column=col_idx).font = normal_font
                    find_ws.cell(row=find_ws.max_row, column=col_idx).border = thin_border

            find_ws.freeze_panes = "A2"

            # -------------------------------------------------------------
            # Sheet 4: Tables
            # -------------------------------------------------------------
            tbl_ws = wb.create_sheet(title="Tables")
            for tbl in report.tables:
                tbl_ws.append([f"{tbl.title} (Page {tbl.page_number})"])
                tbl_ws.cell(row=tbl_ws.max_row, column=1).font = Font(
                    name="Calibri", size=12, bold=True, color="1F497D"
                )

                if tbl.headers:
                    tbl_ws.append([sanitize_for_spreadsheet(h) for h in tbl.headers])
                    h_row = tbl_ws.max_row
                    for c_idx in range(1, len(tbl.headers) + 1):
                        cell = tbl_ws.cell(row=h_row, column=c_idx)
                        cell.fill = PatternFill(
                            start_color="4F81BD", end_color="4F81BD", fill_type="solid"
                        )
                        cell.font = header_font
                        cell.border = thin_border

                for row in tbl.rows:
                    tbl_ws.append([_format_cell_value(c) for c in row])
                    r_row = tbl_ws.max_row
                    for c_idx in range(1, len(row) + 1):
                        cell = tbl_ws.cell(row=r_row, column=c_idx)
                        cell.font = normal_font
                        cell.border = thin_border

                tbl_ws.append([])  # Spacer

            # -------------------------------------------------------------
            # Sheet 5: Citations
            # -------------------------------------------------------------
            cit_ws = wb.create_sheet(title="Citations")
            cit_headers = [
                "Citation ID",
                "Source Element ID",
                "Page",
                "Evidence Reference",
                "Snippet",
            ]
            cit_ws.append(cit_headers)
            for col_idx in range(1, len(cit_headers) + 1):
                cell = cit_ws.cell(row=1, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font

            for c in report.citations:
                cit_ws.append(
                    [
                        sanitize_for_spreadsheet(c.citation_id),
                        sanitize_for_spreadsheet(c.source_element_id),
                        c.page_number,
                        sanitize_for_spreadsheet(c.evidence_ref),
                        sanitize_for_spreadsheet(c.snippet),
                    ]
                )
                for col_idx in range(1, len(cit_headers) + 1):
                    cit_ws.cell(row=cit_ws.max_row, column=col_idx).font = normal_font
                    cit_ws.cell(row=cit_ws.max_row, column=col_idx).border = thin_border

            cit_ws.freeze_panes = "A2"

            # Auto-adjust column widths across all worksheets
            for ws in wb.worksheets:
                for col in ws.columns:
                    max_len = 0
                    col_letter = get_column_letter(col[0].column)
                    for cell in col:
                        val_str = str(cell.value or "")
                        # Truncate for multiline text or long blocks
                        first_line = val_str.split("\n")[0]
                        max_len = max(max_len, len(first_line))
                    ws.column_dimensions[col_letter].width = min(max(max_len + 3, 10), 60)

            wb.save(dest)

        overwrite = False
        if isinstance(options, ExportOptions):
            overwrite = options.overwrite
        elif isinstance(options, dict):
            overwrite = bool(options.get("overwrite", False))

        file_size, content_hash = atomic_export_write(output_path, write_file, overwrite=overwrite)

        return ExportResult(
            export_id=self._generate_export_id(),
            format=self.format,
            output_path=str(output_path),
            file_size_bytes=file_size,
            content_hash=content_hash,
            report_id=report.report_id,
            metadata={"worksheets": ["Summary", "Sections", "Findings", "Tables", "Citations"]},
        )
