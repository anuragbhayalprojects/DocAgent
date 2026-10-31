"""Governed Tool for Technical File Format Identification and Modality Detection."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.identification.detector import FileFormatDetector
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
)
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class IdentifyFileInput(BaseModel):
    file_path: str = Field(..., description="Path to file to identify")


class IdentifyFileFormatTool(BaseTool):
    """Determines file MIME type, magic bytes, integrity hash, and modality."""

    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="identify_file_format",
                name="identify_file_format",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Determines file MIME type, magic bytes, integrity hash, and modality "
                    "(digital/scanned/mixed)."
                ),
                timeout_seconds=15.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=IdentifyFileInput,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        file_path_str = parameters.get("file_path", "")
        if not file_path_str:
            raise ValueError("Parameter 'file_path' is required")

        path = Path(file_path_str)
        detected_format, mime_type, is_valid, error = FileFormatDetector.detect(path)

        if not is_valid:
            return DocumentIdentificationResult(
                detected_format=detected_format,
                mime_type=mime_type,
                is_valid_format=False,
                is_readable=False,
                error_message=error,
            ).model_dump(mode="json")

        if detected_format == "pdf":
            pdf_result = PDFModalityDetector.inspect_pdf(path)
            return pdf_result.model_dump(mode="json")

        # Standalone images (PNG, JPEG)
        FileFormatDetector.get_image_dimensions(path)
        return DocumentIdentificationResult(
            detected_format=detected_format,
            mime_type=mime_type,
            is_valid_format=True,
            is_readable=True,
            page_count=1,
            modality=DocumentModality.IMAGE,
            error_message=None,
        ).model_dump(mode="json")
