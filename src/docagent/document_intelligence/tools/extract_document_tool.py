"""Governed Tool for Full Document Extraction Pipeline."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class ExtractDocumentInput(BaseModel):
    file_path: str = Field(..., description="Path to document file to extract")
    document_id: str | None = Field(default=None, description="Optional unique document identifier")
    start_page: int | None = Field(default=None, description="Optional starting page (1-based)")
    end_page: int | None = Field(default=None, description="Optional ending page (1-based)")
    ocr_strategy: str | None = Field(
        default=None,
        description="Optional OCR routing strategy: native_first, ocr_first, hybrid, auto",
    )
    db_path: str | None = Field(default=None, description="Optional database path for persistence")


class ExtractDocumentTool(BaseTool):
    """Executes full document extraction pipeline: parsing, OCR, layout, tables, and figures."""

    def __init__(self, service: DocumentExtractionService | None = None) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="extract_document",
                name="extract_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Executes end-to-end document extraction: native parsing, OCR routing, "
                    "layout analysis, tables, and figures into versioned artifacts."
                ),
                timeout_seconds=60.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ExtractDocumentInput,
            )
        )
        self.service = service or DocumentExtractionService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        file_path_str = parameters.get("file_path", "")
        if not file_path_str:
            raise ValueError("Parameter 'file_path' is required")

        path = Path(file_path_str)
        doc_id = parameters.get("document_id")
        start_p = parameters.get("start_page")
        end_p = parameters.get("end_page")
        db_path_str = parameters.get("db_path")

        if db_path_str and not self.service.repository:
            from docagent.persistence.sqlite_repository import SQLiteTaskRepository

            self.service.repository = SQLiteTaskRepository(db_path_str)

        page_range = None
        if start_p is not None and end_p is not None:
            page_range = (int(start_p), int(end_p))

        result = self.service.extract_document(
            file_path=path,
            document_id=doc_id,
            page_range=page_range,
            ocr_strategy=parameters.get("ocr_strategy"),
        )

        return {
            "document_id": result.document_id,
            "sha256": result.sha256,
            "status": result.status.value,
            "page_count": result.page_count,
            "total_blocks": result.total_blocks,
            "total_tables": result.total_tables,
            "total_figures": result.total_figures,
            "schema_version": result.schema_version,
            "artifact_path": f"{self.service.extractions_dir}/{result.document_id}.json",
            "metadata": result.metadata,
        }
