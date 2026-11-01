"""Governed Document Intelligence Tools for DocAgent."""

from docagent.document_intelligence.tools.build_cdo_tool import BuildCDOTool
from docagent.document_intelligence.tools.classify_document_tool import ClassifyDocumentTool
from docagent.document_intelligence.tools.export_report_tool import ExportReportTool
from docagent.document_intelligence.tools.extract_document_tool import ExtractDocumentTool
from docagent.document_intelligence.tools.extract_entities_tool import ExtractEntitiesTool
from docagent.document_intelligence.tools.extract_tables_tool import ExtractTableDataTool
from docagent.document_intelligence.tools.generate_report_tool import GenerateReportTool
from docagent.document_intelligence.tools.identify_sections_tool import IdentifySectionsTool
from docagent.document_intelligence.tools.identify_tool import IdentifyFileFormatTool
from docagent.document_intelligence.tools.ingest_tool import IngestDocumentTool
from docagent.document_intelligence.tools.inspect_pdf_tool import InspectPDFTool
from docagent.document_intelligence.tools.parse_tool import ParseDigitalPDFTool
from docagent.document_intelligence.tools.render_page_tool import RenderPDFPageTool
from docagent.document_intelligence.tools.transform_document_tool import TransformDocumentTool
from docagent.document_intelligence.tools.validate_cdo_tool import ValidateCDOTool
from docagent.document_intelligence.tools.validate_deliverable_tool import (
    ValidateDeliverableTool,
)
from docagent.tools.registry import ToolRegistry


def register_all_document_tools(registry: ToolRegistry | None = None) -> ToolRegistry:
    """Populate a ToolRegistry with all Phase 2 document intelligence tools."""
    if registry is None:
        registry = ToolRegistry()
        registry.load_from_yaml()

    tools = [
        IngestDocumentTool(),
        IdentifyFileFormatTool(),
        InspectPDFTool(),
        ParseDigitalPDFTool(),
        ExtractDocumentTool(),
        ClassifyDocumentTool(),
        IdentifySectionsTool(),
        ExtractEntitiesTool(),
        ExtractTableDataTool(),
        BuildCDOTool(),
        ValidateCDOTool(),
        TransformDocumentTool(),
        GenerateReportTool(),
        ValidateDeliverableTool(),
        ExportReportTool(),
        RenderPDFPageTool(),
    ]
    for t in tools:
        if registry.get_tool(t.tool_id) is None:
            registry.register(t)
    return registry


__all__ = [
    "BuildCDOTool",
    "ClassifyDocumentTool",
    "ExportReportTool",
    "ExtractDocumentTool",
    "ExtractEntitiesTool",
    "ExtractTableDataTool",
    "GenerateReportTool",
    "IdentifyFileFormatTool",
    "IdentifySectionsTool",
    "IngestDocumentTool",
    "InspectPDFTool",
    "ParseDigitalPDFTool",
    "RenderPDFPageTool",
    "TransformDocumentTool",
    "ValidateCDOTool",
    "ValidateDeliverableTool",
    "register_all_document_tools",
]
