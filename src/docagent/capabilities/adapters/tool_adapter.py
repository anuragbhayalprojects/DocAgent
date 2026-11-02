"""Tool Adapter for Reflecting Document Intelligence Tools into CapabilityDescriptors."""

from __future__ import annotations

import logging
from typing import Any

from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.capabilities.schema_resolver import resolve_json_schema
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# Known verified output schemas and metadata for the 16 document intelligence tools
TOOL_SPECIFIC_METADATA: dict[str, dict[str, Any]] = {
    "ingest_document": {
        "purpose": (
            "Ingest local document into content-addressed repository and "
            "generate unique document ID."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": [
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/tiff",
            "pdf",
            "png",
            "jpg",
            "tiff",
        ],
        "prerequisites": ["local_file_exists"],
        "expected_outputs": ["document_id", "file_hash", "storage_path", "file_path"],
        "output_schema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string"},
                "file_hash": {"type": "string"},
                "storage_path": {"type": "string"},
                "file_path": {"type": "string"},
            },
            "required": ["document_id", "file_hash"],
        },
        "limitations": ["Input path must be located on local filesystem and within workspace."],
    },
    "identify_file_format": {
        "purpose": (
            "Inspect file headers, magic bytes, and page structures to identify MIME "
            "format and modality."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": [
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/tiff",
            "pdf",
            "png",
            "jpg",
            "tiff",
        ],
        "prerequisites": ["file_exists"],
        "expected_outputs": ["detected_format", "mime_type", "modality", "is_valid"],
        "output_schema": {
            "type": "object",
            "properties": {
                "detected_format": {"type": "string"},
                "mime_type": {"type": "string"},
                "modality": {"type": "string", "enum": ["digital", "scanned", "mixed"]},
                "is_valid": {"type": "boolean"},
            },
            "required": ["detected_format", "mime_type", "modality"],
        },
        "limitations": ["15s execution timeout."],
    },
    "inspect_pdf": {
        "purpose": (
            "Inspect PDF page counts, security encryption, geometry, and font/image streams."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/pdf", "pdf"],
        "prerequisites": ["is_pdf_format"],
        "expected_outputs": ["page_count", "encrypted", "is_digital", "pages"],
        "output_schema": {
            "type": "object",
            "properties": {
                "page_count": {"type": "integer"},
                "encrypted": {"type": "boolean"},
                "is_digital": {"type": "boolean"},
                "pages": {"type": "array"},
            },
            "required": ["page_count", "encrypted"],
        },
        "limitations": [
            "Encrypted password-protected PDFs without credentials cannot be inspected."
        ],
    },
    "parse_digital_pdf": {
        "purpose": (
            "Extract structured text blocks, reading order, and vector graphics coordinates "
            "from digital PDFs."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/pdf", "pdf"],
        "prerequisites": ["is_digital_pdf"],
        "expected_outputs": ["text_blocks", "pages", "total_pages"],
        "output_schema": {
            "type": "object",
            "properties": {
                "text_blocks": {"type": "array"},
                "pages": {"type": "array"},
                "total_pages": {"type": "integer"},
            },
            "required": ["text_blocks", "total_pages"],
        },
        "limitations": ["Digital PDFs only; scanned image pages yield empty text blocks."],
    },
    "extract_document": {
        "purpose": (
            "End-to-end multi-modal document extraction with OCR routing and layout analysis."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": [
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/tiff",
            "pdf",
            "png",
            "tiff",
        ],
        "prerequisites": ["file_exists"],
        "expected_outputs": ["document_id", "extraction_id", "text_blocks", "tables", "figures"],
        "output_schema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string"},
                "extraction_id": {"type": "string"},
                "text_blocks": {"type": "array"},
                "tables": {"type": "array"},
                "figures": {"type": "array"},
            },
            "required": ["document_id", "extraction_id"],
        },
        "limitations": ["OCR processing on complex scans may take up to 60s."],
    },
    "classify_document": {
        "purpose": "Classify document domain, primary type, subtype, and segment boundaries.",
        "applicability": ["financial", "legal", "corporate", "regulatory", "general"],
        "supported_formats": ["application/pdf", "pdf", "text/plain"],
        "prerequisites": ["text_content_available"],
        "expected_outputs": ["document_domain", "document_type", "confidence"],
        "output_schema": {
            "type": "object",
            "properties": {
                "document_domain": {"type": "string"},
                "document_type": {"type": "string"},
                "confidence": {"type": "number"},
            },
            "required": ["document_domain", "document_type"],
        },
        "limitations": [
            "Requires sufficient text tokens (>= 20 words) for reliable classification."
        ],
    },
    "identify_sections": {
        "purpose": (
            "Identify hierarchical sections, contractual clauses, headings, and reading boundaries."
        ),
        "applicability": ["legal", "corporate", "regulatory", "financial", "general"],
        "supported_formats": ["application/pdf", "pdf", "text/plain"],
        "prerequisites": ["text_blocks_available"],
        "expected_outputs": ["sections", "headings", "structure"],
        "output_schema": {
            "type": "object",
            "properties": {
                "sections": {"type": "array"},
                "headings": {"type": "array"},
            },
            "required": ["sections"],
        },
        "limitations": ["Visual heading identification requires font size / weight metadata."],
    },
    "extract_entities_and_values": {
        "purpose": (
            "Extract grounded named entities, relationships, monetary figures, "
            "percentages, and dates."
        ),
        "applicability": ["financial", "legal", "corporate", "regulatory", "general"],
        "supported_formats": ["application/pdf", "pdf", "text/plain"],
        "prerequisites": ["text_blocks_available"],
        "expected_outputs": ["entities", "relations", "values"],
        "output_schema": {
            "type": "object",
            "properties": {
                "entities": {"type": "array"},
                "relations": {"type": "array"},
                "values": {"type": "array"},
            },
            "required": ["entities"],
        },
        "limitations": ["Grounding requires source coordinates in text blocks."],
    },
    "extract_table_data": {
        "purpose": "Extract tabular structures, header hierarchies, and numeric data cells.",
        "applicability": ["financial", "accounting", "corporate", "general"],
        "supported_formats": ["application/pdf", "image/png", "image/tiff", "pdf", "png", "tiff"],
        "prerequisites": ["file_exists"],
        "expected_outputs": ["tables", "count"],
        "output_schema": {
            "type": "object",
            "properties": {
                "tables": {"type": "array"},
                "count": {"type": "integer"},
            },
            "required": ["tables", "count"],
        },
        "limitations": ["Borderless or deeply nested multi-header tables require rule refinement."],
    },
    "construct_canonical_document": {
        "purpose": (
            "Synthesize extraction, classification, sections, entities, and tables "
            "into a validated CDO."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/json", "cdo"],
        "prerequisites": ["extraction_results_available"],
        "expected_outputs": ["cdo", "cdo_id", "validation_status"],
        "output_schema": {
            "type": "object",
            "properties": {
                "cdo": {"type": "object"},
                "cdo_id": {"type": "string"},
                "validation_status": {"type": "string"},
            },
            "required": ["cdo", "cdo_id"],
        },
        "limitations": [
            "CDO construction validates schema conformance; ungrounded elements are flagged."
        ],
    },
    "validate_canonical_document": {
        "purpose": "Perform layered structural, semantic, and coordinate validation on a CDO.",
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/json", "cdo"],
        "prerequisites": ["cdo_exists"],
        "expected_outputs": ["is_valid", "error_count", "warning_count", "checks"],
        "output_schema": {
            "type": "object",
            "properties": {
                "is_valid": {"type": "boolean"},
                "error_count": {"type": "integer"},
                "warning_count": {"type": "integer"},
                "checks": {"type": "array"},
            },
            "required": ["is_valid"],
        },
        "limitations": ["Read-only deterministic check."],
    },
    "transform_document": {
        "purpose": (
            "Transform CDO into structured Markdown, JSON, tabular CSV, or normalized findings."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/json", "cdo"],
        "prerequisites": ["valid_cdo_available"],
        "expected_outputs": ["transformed_data", "format", "metadata"],
        "output_schema": {
            "type": "object",
            "properties": {
                "transformed_data": {"type": "string"},
                "format": {"type": "string"},
                "metadata": {"type": "object"},
            },
            "required": ["transformed_data", "format"],
        },
        "limitations": ["Target format must be supported by transformation registry."],
    },
    "generate_report": {
        "purpose": ("Generate evidence-grounded, template-driven analytical and findings reports."),
        "applicability": ["financial", "legal", "corporate", "regulatory", "general"],
        "supported_formats": ["application/json", "cdo"],
        "prerequisites": ["valid_cdo_available"],
        "expected_outputs": ["report_id", "report_type", "content", "citations"],
        "output_schema": {
            "type": "object",
            "properties": {
                "report_id": {"type": "string"},
                "report_type": {"type": "string"},
                "content": {"type": "string"},
                "citations": {"type": "array"},
            },
            "required": ["report_id", "report_type", "content"],
        },
        "limitations": [
            "Report templates are deterministic; citations must link to valid anchors."
        ],
    },
    "validate_report_deliverable": {
        "purpose": (
            "Verify pre-export deliverable schema, section completeness, "
            "and citation anchor presence."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/json"],
        "prerequisites": ["report_available"],
        "expected_outputs": ["is_valid", "checks", "errors"],
        "output_schema": {
            "type": "object",
            "properties": {
                "is_valid": {"type": "boolean"},
                "checks": {"type": "array"},
                "errors": {"type": "array"},
            },
            "required": ["is_valid"],
        },
        "limitations": ["Pre-export check only."],
    },
    "export_report": {
        "purpose": (
            "Export validated report to Markdown, JSON, CSV, XLSX, or DOCX in workspace artifacts."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/json"],
        "prerequisites": ["report_available", "target_path_within_workspace"],
        "expected_outputs": ["output_path", "format", "file_size_bytes"],
        "output_schema": {
            "type": "object",
            "properties": {
                "output_path": {"type": "string"},
                "format": {"type": "string"},
                "file_size_bytes": {"type": "integer"},
            },
            "required": ["output_path", "format"],
        },
        "limitations": [
            "Destination must be within authorized workspace roots; safe atomic overwrite enforced."
        ],
    },
    "render_pdf_page": {
        "purpose": (
            "Render single or range of PDF pages into raster image files "
            "for two-pane visual inspection."
        ),
        "applicability": ["general", "financial", "legal", "corporate", "regulatory"],
        "supported_formats": ["application/pdf", "pdf"],
        "prerequisites": ["is_pdf_format"],
        "expected_outputs": ["image_path", "page_number", "dimensions"],
        "output_schema": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string"},
                "page_number": {"type": "integer"},
                "dimensions": {"type": "object"},
            },
            "required": ["image_path", "page_number"],
        },
        "limitations": ["Raster rendering memory bounded; max 300 DPI."],
    },
}


class ToolCapabilityAdapter(BaseCapabilityAdapter):
    """Reflects registered ToolRegistry tools into standardized CapabilityDescriptors."""

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or register_all_document_tools()

    def build_descriptors(self) -> list[CapabilityDescriptor]:
        """Construct CapabilityDescriptor for every registered tool."""
        descriptors: list[CapabilityDescriptor] = []

        for meta in self.registry.list_tools(enabled_only=False):
            tool_id = meta.tool_id

            # Exclude prohibited tools (e.g. execute_shell_command) per ADR-0012 & Constitution
            if meta.execution_mode == ToolExecutionMode.PROHIBITED:
                continue

            # Exclude non-document tools lacking verified Phase 2 document intelligence contracts
            if (
                meta.category != ToolCategory.DOCUMENT_TOOLS
                or tool_id not in TOOL_SPECIFIC_METADATA
            ):
                continue

            tool = self.registry.get_tool(tool_id)

            extra_meta = TOOL_SPECIFIC_METADATA.get(tool_id, {})
            input_schema = resolve_json_schema(meta.input_schema)
            output_schema = resolve_json_schema(extra_meta.get("output_schema", meta.output_schema))

            impl_ref = (
                f"{tool.__class__.__module__}.{tool.__class__.__name__}"
                if isinstance(tool, BaseTool)
                else f"docagent.tools.registry.{tool_id}"
            )

            desc = CapabilityDescriptor(
                capability_id=tool_id,
                name=meta.name,
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description=meta.description,
                purpose=extra_meta.get("purpose", meta.description),
                applicability=extra_meta.get("applicability", ["general"]),
                input_schema=input_schema,
                output_schema=output_schema,
                prerequisites=extra_meta.get("prerequisites", []),
                dependencies=meta.dependencies,
                supported_formats=extra_meta.get("supported_formats", ["pdf", "application/pdf"]),
                supported_document_types=extra_meta.get("supported_document_types", []),
                required_permissions=meta.required_permissions,
                autonomy_level=meta.autonomy_level,
                resource_requirements={
                    "timeout_seconds": meta.timeout_seconds,
                    "execution_mode": meta.execution_mode.value,
                    "max_memory_mb": 512,
                    "read_only": meta.read_only,
                },
                expected_outputs=extra_meta.get("expected_outputs", []),
                limitations=extra_meta.get("limitations", []),
                failure_modes=extra_meta.get(
                    "failure_modes", ["STEP_TIMEOUT", "INVALID_INPUT", "EXECUTION_FAILURE"]
                ),
                verification_requirements=extra_meta.get("verification_requirements", []),
                implementation_reference=impl_ref,
                enabled=meta.enabled,
                metadata={
                    "execution_mode": meta.execution_mode.value,
                    "read_only": meta.read_only,
                    "category": meta.category.value,
                },
            )
            descriptors.append(desc)

        return descriptors
