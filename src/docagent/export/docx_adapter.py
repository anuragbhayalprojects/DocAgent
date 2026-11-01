"""Word (DOCX) Export Adapter for DocAgent (Phase 2D).

Renders comprehensive, styled Microsoft Word (.docx) deliverables using python-docx.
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
)
from docagent.reporting.models import GeneratedReport

logger = logging.getLogger(__name__)


class DOCXExportAdapter(BaseExportAdapter):
    """Exports GeneratedReport as formatted Microsoft Word (.docx) deliverable."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.DOCX

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        try:
            import docx
            from docx.enum.table import WD_TABLE_ALIGNMENT
            from docx.shared import Pt, RGBColor
        except ImportError as e:
            raise ImportError(
                "python-docx is required for DOCX export. "
                "Install with 'uv pip install python-docx'."
            ) from e

        def write_file(dest: Path) -> None:
            doc = docx.Document()

            # 1. Document Title
            title_p = doc.add_paragraph()
            title_run = title_p.add_run(report.title)
            title_run.font.size = Pt(22)
            title_run.font.bold = True
            title_run.font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)
            title_p.paragraph_format.space_after = Pt(6)

            # 2. Metadata Callout
            meta_p = doc.add_paragraph()
            meta_p.paragraph_format.space_after = Pt(14)
            r1 = meta_p.add_run(
                f"Report ID: {report.report_id}  |  Type: {report.report_type.value}  |  "
                f"Generated: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
            )
            r1.font.size = Pt(9.5)
            r1.font.italic = True
            r1.font.color.rgb = RGBColor(0x59, 0x59, 0x59)

            if report.metadata.organization:
                r2 = meta_p.add_run(f"Organization: {report.metadata.organization}  ")
                r2.font.size = Pt(9.5)
                r2.font.bold = True
            if report.metadata.reporting_period:
                r3 = meta_p.add_run(f"Period: {report.metadata.reporting_period}  ")
                r3.font.size = Pt(9.5)

            doc.add_heading("Executive Summary & Sections", level=1)

            # 3. Sections
            for sec in report.sections:
                doc.add_heading(sec.title, level=2)
                # Split content into paragraphs
                for line in sec.content.split("\n"):
                    trimmed = line.strip()
                    if trimmed:
                        if trimmed.startswith("#"):
                            continue  # Skip embedded markdown headings
                        if trimmed.startswith("- ") or trimmed.startswith("* "):
                            p = doc.add_paragraph(trimmed[2:], style="List Bullet")
                            p.paragraph_format.space_after = Pt(3)
                        else:
                            p = doc.add_paragraph(trimmed)
                            p.paragraph_format.space_after = Pt(6)

            # 4. Tables Deliverables
            if report.tables:
                doc.add_heading("Tabular Data Deliverables", level=1)
                for tbl in report.tables:
                    doc.add_heading(f"{tbl.title} (Page {tbl.page_number})", level=2)
                    p_ev = doc.add_paragraph(f"Evidence Reference: {tbl.evidence_ref}")
                    p_ev.runs[0].font.size = Pt(8.5)
                    p_ev.runs[0].font.italic = True

                    col_count = (
                        len(tbl.headers) if tbl.headers else (len(tbl.rows[0]) if tbl.rows else 0)
                    )
                    if col_count > 0:
                        total_rows = len(tbl.rows) + (1 if tbl.headers else 0)
                        doc_tbl = doc.add_table(rows=total_rows, cols=col_count)
                        doc_tbl.style = "Table Grid"
                        doc_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

                        curr_row = 0
                        if tbl.headers:
                            for c_idx, h in enumerate(tbl.headers):
                                cell = doc_tbl.cell(curr_row, c_idx)
                                cell.text = h
                                for p in cell.paragraphs:
                                    p.runs[0].font.bold = True
                                    p.runs[0].font.size = Pt(9)
                            curr_row += 1

                        for r_data in tbl.rows:
                            for c_idx, c_val in enumerate(r_data[:col_count]):
                                cell = doc_tbl.cell(curr_row, c_idx)
                                cell.text = str(c_val)
                                for p in cell.paragraphs:
                                    p.runs[0].font.size = Pt(8.5)
                            curr_row += 1

                    doc.add_paragraph().paragraph_format.space_after = Pt(10)

            # 5. Consolidated Findings
            if report.findings:
                doc.add_heading("Consolidated Findings", level=1)
                f_table = doc.add_table(rows=len(report.findings) + 1, cols=5)
                f_table.style = "Table Grid"
                f_headers = ["ID", "Category", "Finding / Title", "Normalized Value", "Evidence"]
                for c_idx, h in enumerate(f_headers):
                    cell = f_table.cell(0, c_idx)
                    cell.text = h
                    for p in cell.paragraphs:
                        p.runs[0].font.bold = True
                        p.runs[0].font.size = Pt(9)

                for idx, f in enumerate(report.findings, start=1):
                    f_table.cell(idx, 0).text = f.finding_id
                    f_table.cell(idx, 1).text = f.category
                    f_table.cell(idx, 2).text = f.title
                    f_table.cell(idx, 3).text = str(f.normalized_value or f.raw_value or "—")
                    f_table.cell(idx, 4).text = ", ".join(f.evidence_refs[:2])
                    for c_idx in range(5):
                        for p in f_table.cell(idx, c_idx).paragraphs:
                            p.runs[0].font.size = Pt(8.5)

                doc.add_paragraph().paragraph_format.space_after = Pt(12)

            # 6. Citations
            if report.citations:
                doc.add_heading("Evidence Citations", level=1)
                c_table = doc.add_table(rows=min(len(report.citations), 30) + 1, cols=4)
                c_table.style = "Table Grid"
                c_headers = ["Citation ID", "Page", "Evidence Reference", "Snippet"]
                for c_idx, h in enumerate(c_headers):
                    cell = c_table.cell(0, c_idx)
                    cell.text = h
                    for p in cell.paragraphs:
                        p.runs[0].font.bold = True
                        p.runs[0].font.size = Pt(9)

                for idx, c in enumerate(report.citations[:30], start=1):
                    c_table.cell(idx, 0).text = c.citation_id
                    c_table.cell(idx, 1).text = str(c.page_number)
                    c_table.cell(idx, 2).text = c.evidence_ref
                    c_table.cell(idx, 3).text = (c.snippet[:60] + "...") if c.snippet else "—"
                    for c_idx in range(4):
                        for p in c_table.cell(idx, c_idx).paragraphs:
                            p.runs[0].font.size = Pt(8)

                doc.add_paragraph().paragraph_format.space_after = Pt(12)

            # 7. Limitations & Disclaimers
            if report.limitations:
                doc.add_heading("Limitations & Boundaries", level=1)
                for lim in report.limitations:
                    p = doc.add_paragraph(f"• {lim}")
                    p.paragraph_format.space_after = Pt(4)
                    p.runs[0].font.italic = True
                    p.runs[0].font.size = Pt(9.5)

            doc.save(str(dest))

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
            metadata={
                "sections_count": len(report.sections),
                "docx_tables_count": len(report.tables),
            },
        )
