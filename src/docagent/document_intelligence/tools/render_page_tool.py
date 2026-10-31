"""Governed Tool for PDF Page Rasterization and Image Rendering."""

from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.rendering.renderer import PDFRenderer
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class RenderPageInput(BaseModel):
    pdf_path: str = Field(..., description="Path to PDF file to render")
    page_number: int = Field(default=1, ge=1, description="1-indexed page number")
    dpi: int | None = Field(default=150, description="Target DPI resolution")
    output_dir: str | None = Field(default=None, description="Optional target directory")


class RenderPDFPageTool(BaseTool):
    """Renders single or range of PDF pages to raster image representation."""

    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="render_pdf_page",
                name="render_pdf_page",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description="Renders single or range of PDF pages to raster image representation.",
                timeout_seconds=30.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=RenderPageInput,
            )
        )
        self.renderer = PDFRenderer()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        pdf_path = parameters.get("pdf_path", "")
        if not pdf_path:
            raise ValueError("Parameter 'pdf_path' is required")

        page_number = int(parameters.get("page_number", 1))
        dpi = int(parameters["dpi"]) if parameters.get("dpi") else None
        output_dir = parameters.get("output_dir")

        rendered = self.renderer.render_page(
            pdf_path=pdf_path,
            page_number=page_number,
            dpi=dpi,
            output_dir=output_dir,
        )

        # Return JSON serializable dict with string path
        res = rendered.model_dump(mode="json")
        res["image_path"] = str(rendered.image_path)
        return res
