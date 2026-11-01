"""Governed Tool for Validating Report Deliverables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.export.base import compute_file_sha256
from docagent.reporting.models import GeneratedReport
from docagent.reporting.templates import TemplateRegistry
from docagent.reporting.validator import ReportValidator
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class ValidateDeliverableInput(BaseModel):
    report_path: str | None = Field(default=None, description="Path to GeneratedReport JSON")
    report_data: dict[str, Any] | None = Field(default=None, description="Direct report data")
    deliverable_path: str | None = Field(
        default=None, description="Path to exported deliverable file"
    )
    template_name: str | None = Field(default=None, description="Optional template name")


class ValidateDeliverableTool(BaseTool):
    """Validates pre-export report structure and post-export deliverable integrity."""

    def __init__(
        self,
        validator: ReportValidator | None = None,
        registry: TemplateRegistry | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="validate_report_deliverable",
                name="validate_report_deliverable",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Validates pre-export report structure and post-export deliverable integrity, "
                    "citation grounding, and workspace containment."
                ),
                timeout_seconds=20.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ValidateDeliverableInput,
            )
        )
        self.validator = validator or ReportValidator()
        self.registry = registry or TemplateRegistry()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        report_path = parameters.get("report_path")
        report_data = parameters.get("report_data")
        deliverable_path = parameters.get("deliverable_path")
        template_name = parameters.get("template_name")

        template = self.registry.get_template(template_name) if template_name else None

        if report_path or report_data:
            report: GeneratedReport
            if report_path:
                p = Path(report_path)
                if not p.exists():
                    raise FileNotFoundError(f"Report file '{p}' not found")
                report = GeneratedReport.model_validate_json(p.read_text(encoding="utf-8"))
            else:
                report = GeneratedReport.model_validate(report_data)

            val_res = self.validator.validate(report, template=template, raise_on_error=False)
            return {
                "report_id": report.report_id,
                "valid": val_res["valid"],
                "errors": val_res["errors"],
                "warnings": val_res["warnings"],
                "checks_passed": val_res["checks_passed"],
                "checks_failed": val_res["checks_failed"],
                "deliverable_hash": None,
            }

        if deliverable_path:
            p = Path(deliverable_path)
            if not p.exists():
                return {
                    "valid": False,
                    "errors": [f"Deliverable file '{p}' does not exist"],
                    "warnings": [],
                    "checks_passed": 0,
                    "checks_failed": 1,
                    "deliverable_hash": None,
                }
            size = p.stat().st_size
            if size == 0:
                return {
                    "valid": False,
                    "errors": [f"Deliverable file '{p}' is empty (0 bytes)"],
                    "warnings": [],
                    "checks_passed": 1,
                    "checks_failed": 1,
                    "deliverable_hash": None,
                }
            f_hash = compute_file_sha256(p)
            return {
                "valid": True,
                "errors": [],
                "warnings": [],
                "checks_passed": 2,
                "checks_failed": 0,
                "deliverable_hash": f_hash,
                "file_size_bytes": size,
            }

        raise ValueError("Must provide 'report_path', 'report_data', or 'deliverable_path'")
