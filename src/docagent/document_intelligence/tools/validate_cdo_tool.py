"""Governed Tool for Validating Canonical Document Objects (CDO)."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
)
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.document_intelligence.validation.validator import LayeredDocumentValidator
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class ValidateCDOInput(BaseModel):
    document_id: str | None = Field(
        default=None, description="Document identifier of the CDO to validate"
    )
    cdo_path: str | None = Field(default=None, description="Path to CDO JSON file")


class ValidateCDOTool(BaseTool):
    """Executes multi-layered validation (grounding, extraction, types, math) on a CDO."""

    def __init__(
        self,
        service: DocumentUnderstandingService | None = None,
        validator: LayeredDocumentValidator | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="validate_canonical_document",
                name="validate_canonical_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Executes layered deterministic verification on a Canonical Document "
                    "Object: source grounding, coordinates, semantic types, table math, "
                    "and relational links."
                ),
                timeout_seconds=20.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ValidateCDOInput,
            )
        )
        self.service = service or DocumentUnderstandingService()
        self.validator = validator or LayeredDocumentValidator()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        cdo_path = parameters.get("cdo_path")
        cdo: CanonicalDocumentObject | None = None

        if cdo_path:
            p = Path(cdo_path)
            if p.exists():
                cdo = CanonicalDocumentObject.model_validate_json(p.read_text(encoding="utf-8"))

        doc_id = parameters.get("document_id", "")
        if cdo is None:
            if not doc_id:
                raise ValueError("Parameter 'document_id' or 'cdo_path' is required")

            cdo = self.service.get_canonical_document(doc_id)
            if not cdo:
                potential_p = Path("data/processed") / f"{doc_id}_cdo.json"
                if potential_p.exists():
                    cdo = CanonicalDocumentObject.model_validate_json(
                        potential_p.read_text(encoding="utf-8")
                    )

        if not cdo:
            raise FileNotFoundError(
                f"Canonical Document Object not found for document_id '{doc_id}'"
            )

        resolved_doc_id = cdo.identity.document_id if hasattr(cdo, "identity") else doc_id
        report = self.validator.validate(cdo)

        return {
            "document_id": resolved_doc_id,
            "overall_status": report.overall_status.value,
            "total_checks": report.total_checks,
            "passed_checks": report.passed_checks,
            "failed_checks": report.failed_checks,
            "warning_checks": report.warning_checks,
            "issues": [issue.model_dump() for issue in report.issues],
        }
