"""Governed Tool for Native Digital PDF Parsing."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class ParseDigitalPDFInput(BaseModel):
    pdf_path: str = Field(..., description="Path to PDF file to parse")
    page_number: int | None = Field(default=None, description="Optional 1-based page number")


class ParseDigitalPDFTool(BaseTool):
    """Extracts digital text, layout blocks, font spans, coordinates, and reading order."""

    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="parse_digital_pdf",
                name="parse_digital_pdf",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Extracts digital text, layout blocks, font spans, coordinates, and "
                    "reading order from born-digital PDF pages."
                ),
                timeout_seconds=30.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ParseDigitalPDFInput,
            )
        )
        self.parser = NativePDFParser()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        pdf_path_str = parameters.get("pdf_path", "")
        if not pdf_path_str:
            raise ValueError("Parameter 'pdf_path' is required")

        path = Path(pdf_path_str)
        page_num = parameters.get("page_number")

        if page_num is not None:
            page = self.parser.parse_page(path, int(page_num))
            return page.model_dump(mode="json")

        pages = self.parser.parse_document(path)
        return {
            "page_count": len(pages),
            "pages": [p.model_dump(mode="json") for p in pages],
        }
