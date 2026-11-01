"""Governed Tool for Exporting Reports into Multiple Formats."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.export.base import ExportFormat, ExportResult
from docagent.export.manager import ExportManager
from docagent.reporting.models import GeneratedReport
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class ExportReportInput(BaseModel):
    report_path: str | None = Field(default=None, description="Path to GeneratedReport JSON file")
    report_data: dict[str, Any] | None = Field(
        default=None, description="Direct report JSON payload"
    )
    format: str = Field(
        ..., description="Target deliverable format: json, markdown, csv, xlsx, docx"
    )
    output_path: str = Field(..., description="Destination file path within workspace")
    overwrite: bool = Field(
        default=False, description="Whether to overwrite destination file if it already exists"
    )
    options: dict[str, Any] | None = Field(
        default=None, description="Format-specific export options"
    )


class ExportReportTool(BaseTool):
    """Exports generated reports to JSON, Markdown, CSV, XLSX, or DOCX formats."""

    def __init__(self, manager: ExportManager | None = None) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="export_report",
                name="export_report",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Exports generated reports to JSON, Markdown, CSV, XLSX, or DOCX "
                    "formats with formula injection defense and atomic writing."
                ),
                timeout_seconds=60.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ExportReportInput,
            )
        )
        self.manager = manager or ExportManager()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        report = self._resolve_report(parameters)
        fmt_str = parameters.get("format", "")
        if not fmt_str:
            raise ValueError("Parameter 'format' is required")
        export_fmt = ExportFormat(fmt_str.lower())

        output_path_str = parameters.get("output_path", "")
        if not output_path_str:
            raise ValueError("Parameter 'output_path' is required")

        dest_path = Path(output_path_str)
        options = dict(parameters.get("options") or {})
        if "overwrite" not in options:
            options["overwrite"] = bool(parameters.get("overwrite", False))

        result: ExportResult = self.manager.export(
            report=report,
            format=export_fmt,
            output_path=dest_path,
            options=options,
        )

        return {
            "export_id": result.export_id,
            "format": result.format.value,
            "output_path": result.output_path,
            "file_size_bytes": result.file_size_bytes,
            "content_hash": result.content_hash,
            "report_id": result.report_id,
        }

    def _resolve_report(self, parameters: dict[str, Any]) -> GeneratedReport:
        report_path = parameters.get("report_path")
        if report_path:
            p = Path(report_path)
            if not p.exists():
                raise FileNotFoundError(f"Report file '{p}' not found")
            return GeneratedReport.model_validate_json(p.read_text(encoding="utf-8"))

        report_data = parameters.get("report_data")
        if report_data:
            return GeneratedReport.model_validate(report_data)

        raise ValueError("Must provide either 'report_path' or 'report_data'")
