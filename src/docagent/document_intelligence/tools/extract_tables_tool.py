"""Governed Tool for Tabular Data and Cell Grid Extraction."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.tables.rule_based import RuleBasedTableExtractor
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class ExtractTableDataInput(BaseModel):
    pdf_path: str = Field(..., description="Path to PDF file")
    page_number: int | None = Field(default=None, description="Optional 1-based page number")


class ExtractTableDataTool(BaseTool):
    """Detects and extracts structured tabular data, cell grids, and CSV representations."""

    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="extract_table_data",
                name="extract_table_data",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Detects and extracts structured tabular data, cell grids, and CSV "
                    "representations from document pages."
                ),
                timeout_seconds=30.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ExtractTableDataInput,
            )
        )
        self.parser = NativePDFParser()
        self.table_extractor = RuleBasedTableExtractor()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        pdf_path_str = parameters.get("pdf_path", "")
        if not pdf_path_str:
            raise ValueError("Parameter 'pdf_path' is required")

        path = Path(pdf_path_str)
        page_num = parameters.get("page_number")

        all_tables: list[dict[str, Any]] = []

        if page_num is not None:
            page = self.parser.parse_page(path, int(page_num))
            tables = self.table_extractor.extract_tables(
                blocks=page.blocks,
                page_width=page.width_pts,
                page_height=page.height_pts,
                page_number=page.page_number,
            )
            all_tables.extend(t.model_dump(mode="json") for t in tables)
        else:
            pages = self.parser.parse_document(path)
            for page in pages:
                tables = self.table_extractor.extract_tables(
                    blocks=page.blocks,
                    page_width=page.width_pts,
                    page_height=page.height_pts,
                    page_number=page.page_number,
                )
                all_tables.extend(t.model_dump(mode="json") for t in tables)

        return {
            "table_count": len(all_tables),
            "tables": all_tables,
        }
