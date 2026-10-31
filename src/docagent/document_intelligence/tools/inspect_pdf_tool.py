"""Governed Tool for Deep Structural PDF Inspection."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class InspectPDFInput(BaseModel):
    pdf_path: str = Field(..., description="Path to PDF file to inspect")


class InspectPDFTool(BaseTool):
    """Inspects PDF metadata, page count, geometry, encryption status, and streams."""

    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="inspect_pdf",
                name="inspect_pdf",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Inspects PDF metadata, page count, geometry, encryption status, and "
                    "font/image streams."
                ),
                timeout_seconds=30.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=InspectPDFInput,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        pdf_path_str = parameters.get("pdf_path", "")
        if not pdf_path_str:
            raise ValueError("Parameter 'pdf_path' is required")

        path = Path(pdf_path_str)
        result = PDFModalityDetector.inspect_pdf(path)
        return result.model_dump(mode="json")
