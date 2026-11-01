"""Unit tests for Governed Document Intelligence Tools (Phase 2B)."""

from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_structured_digital_pdf,
)

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.config import ExtractionConfig
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.tools.extract_document_tool import ExtractDocumentTool
from docagent.document_intelligence.tools.extract_tables_tool import ExtractTableDataTool
from docagent.document_intelligence.tools.parse_tool import ParseDigitalPDFTool
from docagent.tools.models import ToolCategory, ToolExecutionMode


def test_parse_digital_pdf_tool_metadata() -> None:
    """Verify tool metadata and subprocess isolation declarations for parse_digital_pdf."""
    tool = ParseDigitalPDFTool()
    assert tool.metadata.tool_id == "parse_digital_pdf"
    assert tool.metadata.category == ToolCategory.DOCUMENT_TOOLS
    assert tool.metadata.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
    assert tool.metadata.autonomy_level == AutonomyLevel.LEVEL_1
    assert tool.metadata.read_only is True


def test_parse_digital_pdf_tool_execution(tmp_path: Path) -> None:
    """Verify parse_digital_pdf execution extracts pages or single page."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path, text="Tool Parsing Test")

    tool = ParseDigitalPDFTool()

    # Single page
    res_single = tool.execute({"pdf_path": str(pdf_path), "page_number": 1})
    assert res_single["page_number"] == 1
    assert len(res_single["blocks"]) >= 1

    # Whole document
    res_doc = tool.execute({"pdf_path": str(pdf_path)})
    assert res_doc["page_count"] == 1
    assert len(res_doc["pages"]) == 1


def test_extract_tables_tool(tmp_path: Path) -> None:
    """Verify extract_table_data tool extracts structured tables and CSV."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    tool = ExtractTableDataTool()
    assert tool.metadata.tool_id == "extract_table_data"
    assert tool.metadata.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
    assert tool.metadata.category == ToolCategory.DOCUMENT_TOOLS

    res = tool.execute({"pdf_path": str(pdf_path), "page_number": 1})
    assert res["table_count"] >= 1
    assert "Quarter" in (res["tables"][0]["csv_repr"] or "")


def test_extract_document_tool(tmp_path: Path) -> None:
    """Verify extract_document tool coordinates complete extraction pipeline."""
    pdf_path = tmp_path / "structured.pdf"
    create_structured_digital_pdf(pdf_path)

    config = ExtractionConfig(
        output_artifacts_dir=tmp_path / "extractions",
        figures_artifacts_dir=tmp_path / "figures",
    )
    service = DocumentExtractionService(config=config, ocr_adapter=MockOCRAdapter())
    tool = ExtractDocumentTool(service=service)

    assert tool.metadata.tool_id == "extract_document"
    assert tool.metadata.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
    assert tool.metadata.read_only is False

    res = tool.execute({"file_path": str(pdf_path), "document_id": "tool_doc_1"})
    assert res["document_id"] == "tool_doc_1"
    assert res["status"] == "success"
    assert res["page_count"] == 2
    assert res["total_blocks"] > 0
    assert res["total_tables"] >= 1
    assert Path(res["artifact_path"]).exists()
