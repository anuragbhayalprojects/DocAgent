"""Markdown Export Adapter for DocAgent (Phase 2D).

Renders GeneratedReport instances into structured GitHub-Flavored Markdown deliverables.
"""

from __future__ import annotations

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


class MarkdownExportAdapter(BaseExportAdapter):
    """Exports GeneratedReport as comprehensive GitHub-Flavored Markdown."""

    @property
    def format(self) -> ExportFormat:
        return ExportFormat.MARKDOWN

    def export(
        self,
        report: GeneratedReport,
        output_path: Path,
        options: dict[str, Any] | ExportOptions | None = None,
    ) -> ExportResult:
        overwrite = False
        include_toc = True
        if isinstance(options, ExportOptions):
            overwrite = options.overwrite
            include_toc = bool(options.extra.get("include_toc", True))
        elif isinstance(options, dict):
            overwrite = bool(options.get("overwrite", False))
            include_toc = options.get("include_toc", True)

        lines: list[str] = []

        # 1. Header
        lines.append(f"# {report.title}")
        lines.append("")
        lines.append(f"> **Report ID:** `{report.report_id}`  ")
        lines.append(
            f"> **Type:** `{report.report_type.value}` | "
            f"**Template:** `{report.template_name}` (v{report.template_version})  "
        )
        lines.append(f"> **Generated:** {report.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}  ")
        if report.metadata.organization:
            lines.append(f"> **Organization:** {report.metadata.organization}  ")
        if report.metadata.reporting_period:
            lines.append(f"> **Reporting Period:** {report.metadata.reporting_period}  ")
        if report.source_hashes:
            digests_str = ", ".join(f"{h[:12]}..." for h in report.source_hashes)
            lines.append(f"> **Source Digests:** `{digests_str}`  ")
        lines.append("")

        # 2. Table of Contents
        if include_toc and report.sections:
            lines.append("## Table of Contents")
            lines.append("")
            for sec in report.sections:
                slug = sec.title.lower().replace(" ", "-").replace("&", "").replace("/", "")
                lines.append(f"- [{sec.title}](#{slug})")
            if report.tables:
                lines.append("- [Tabular Deliverables](#tabular-deliverables)")
            if report.findings:
                lines.append("- [Consolidated Findings](#consolidated-findings)")
            if report.citations:
                lines.append("- [Evidence Citations](#evidence-citations)")
            if report.limitations:
                lines.append("- [Limitations & Boundaries](#limitations--boundaries)")
            lines.append("")

        # 3. Sections
        for sec in report.sections:
            lines.append(f"## {sec.title}")
            lines.append("")
            lines.append(sec.content.strip())
            lines.append("")

        # 4. Tabular Deliverables
        if report.tables:
            lines.append("## Tabular Deliverables")
            lines.append("")
            for tbl in report.tables:
                lines.append(f"### {tbl.title}")
                lines.append(f"*Page {tbl.page_number} | Source Evidence: `{tbl.evidence_ref}`*")
                lines.append("")
                if tbl.headers:
                    lines.append("| " + " | ".join(tbl.headers) + " |")
                    lines.append("| " + " | ".join(["---"] * len(tbl.headers)) + " |")
                    for row in tbl.rows:
                        padded = row + [""] * (len(tbl.headers) - len(row))
                        clean_row = [
                            c.replace("|", "\\|").replace("\n", " ")
                            for c in padded[: len(tbl.headers)]
                        ]
                        lines.append("| " + " | ".join(clean_row) + " |")
                    lines.append("")
                if tbl.footers:
                    for f in tbl.footers:
                        lines.append(f"> *Note:* {f}")
                    lines.append("")

        # 5. Consolidated Findings
        if report.findings:
            lines.append("## Consolidated Findings")
            lines.append("")
            lines.append("| ID | Category | Title | Normalized Value | Unit | Evidence |")
            lines.append("| :--- | :--- | :--- | :--- | :---: | :--- |")
            for fnd in report.findings:
                ev_str = ", ".join(fnd.evidence_refs[:2]) if fnd.evidence_refs else "—"
                lines.append(
                    f"| `{fnd.finding_id}` | {fnd.category} | {fnd.title} | "
                    f"`{fnd.normalized_value}` | {fnd.unit or '—'} | `{ev_str}` |"
                )
            lines.append("")

        # 6. Evidence Citations
        if report.citations:
            lines.append("## Evidence Citations")
            lines.append("")
            lines.append("| Citation ID | Element ID | Page | Evidence Reference | Snippet |")
            lines.append("| :--- | :--- | :---: | :--- | :--- |")
            for c in report.citations:
                snip = f'"{c.snippet[:60]}..."' if c.snippet else "—"
                lines.append(
                    f"| `{c.citation_id}` | `{c.source_element_id}` | "
                    f"{c.page_number} | `{c.evidence_ref}` | {snip} |"
                )
            lines.append("")

        # 7. Limitations & Boundaries
        if report.limitations:
            lines.append("## Limitations & Boundaries")
            lines.append("")
            for lim in report.limitations:
                lines.append(f"- {lim}")
            lines.append("")

        md_content = "\n".join(lines)

        def write_file(dest: Path) -> None:
            dest.write_text(md_content, encoding="utf-8")

        file_size, content_hash = atomic_export_write(output_path, write_file, overwrite=overwrite)

        return ExportResult(
            export_id=self._generate_export_id(),
            format=self.format,
            output_path=str(output_path),
            file_size_bytes=file_size,
            content_hash=content_hash,
            report_id=report.report_id,
            metadata={"markdown_line_count": len(lines)},
        )
