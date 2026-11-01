"""Governed Tool for Generating Grounded Document Reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.export.base import atomic_export_write
from docagent.reporting.builder import ReportBuilder
from docagent.reporting.models import GeneratedReport, ReportType
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class GenerateReportInput(BaseModel):
    cdo_path: str | None = Field(default=None, description="Path to single CDO JSON file")
    cdo_paths: list[str] | None = Field(
        default=None, description="Paths to multiple CDO JSON files (for comparison/multi-doc)"
    )
    document_id: str | None = Field(default=None, description="Document ID in persistence store")
    document_ids: list[str] | None = Field(default=None, description="List of document IDs")
    report_type: str = Field(
        default="general_summary",
        description=(
            "Type: general_summary, extraction_report, findings_report, "
            "analytical_report, comparison_report"
        ),
    )
    template_name: str | None = Field(default=None, description="Optional custom template name")
    title: str | None = Field(default=None, description="Optional custom report title")
    output_path: str | None = Field(
        default=None, description="Optional path to write generated report JSON"
    )
    overwrite: bool = Field(
        default=False, description="Whether to overwrite existing output_path if it exists"
    )


class GenerateReportTool(BaseTool):
    """Generates grounded, template-driven reports from Canonical Document Objects."""

    def __init__(
        self,
        builder: ReportBuilder | None = None,
        service: DocumentUnderstandingService | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="generate_report",
                name="generate_report",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Generates grounded, template-driven reports (general summary, extraction, "
                    "findings, analytical, comparison) from CDOs."
                ),
                timeout_seconds=45.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=GenerateReportInput,
            )
        )
        self.builder = builder or ReportBuilder()
        self.service = service or DocumentUnderstandingService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        cdos = self._resolve_cdos(parameters)
        rep_type_str = parameters.get("report_type", "general_summary")
        rep_type = ReportType(rep_type_str)
        template_name = parameters.get("template_name")
        title = parameters.get("title")

        report: GeneratedReport = self.builder.build_report(
            cdos=cdos,
            report_type=rep_type,
            template_name=template_name,
            title=title,
        )

        output_path_str = parameters.get("output_path")
        written_path: str | None = None
        if output_path_str:
            out_p = Path(output_path_str)

            def write_rep(dest: Path) -> None:
                dest.write_text(
                    json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )

            atomic_export_write(
                out_p, write_rep, overwrite=bool(parameters.get("overwrite", False))
            )
            written_path = str(out_p)

        val_summary = report.validation_summary or {}
        return {
            "report_id": report.report_id,
            "report_type": report.report_type.value,
            "title": report.title,
            "template_name": report.template_name,
            "sections_count": len(report.sections),
            "tables_count": len(report.tables),
            "findings_count": len(report.findings),
            "citations_count": len(report.citations),
            "valid": val_summary.get("valid", True),
            "output_path": written_path,
        }

    def _resolve_cdos(self, parameters: dict[str, Any]) -> list[CanonicalDocumentObject]:
        cdos: list[CanonicalDocumentObject] = []

        cdo_paths = parameters.get("cdo_paths")
        if cdo_paths:
            for p_str in cdo_paths:
                p = Path(p_str)
                if not p.exists():
                    raise FileNotFoundError(f"CDO file '{p}' not found")
                cdos.append(
                    CanonicalDocumentObject.model_validate_json(p.read_text(encoding="utf-8"))
                )
            return cdos

        cdo_path = parameters.get("cdo_path")
        if cdo_path:
            p = Path(cdo_path)
            if not p.exists():
                raise FileNotFoundError(f"CDO file '{p}' not found")
            return [CanonicalDocumentObject.model_validate_json(p.read_text(encoding="utf-8"))]

        doc_ids = parameters.get("document_ids")
        if doc_ids:
            for did in doc_ids:
                c = self.service.get_canonical_document(did)
                if not c:
                    raise FileNotFoundError(f"CDO for document_id '{did}' not found")
                cdos.append(c)
            return cdos

        doc_id = parameters.get("document_id")
        if doc_id:
            c = self.service.get_canonical_document(doc_id)
            if not c:
                potential_p = Path("data/processed") / f"{doc_id}_cdo.json"
                if potential_p.exists():
                    c = CanonicalDocumentObject.model_validate_json(
                        potential_p.read_text(encoding="utf-8")
                    )
            if c:
                return [c]
            raise FileNotFoundError(f"CDO for document_id '{doc_id}' not found")

        raise ValueError("Must provide 'cdo_path', 'cdo_paths', 'document_id', or 'document_ids'")
