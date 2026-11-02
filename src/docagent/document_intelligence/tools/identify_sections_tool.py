"""Governed Tool for Document Section and Structure Identification."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.document_understanding.sections import SectionIdentifier
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class IdentifySectionsInput(BaseModel):
    file_path: str = Field(..., description="Path to target document file to inspect")
    document_id: str | None = Field(default=None, description="Optional unique document identifier")


class IdentifySectionsTool(BaseTool):
    """Identifies hierarchical sections, headings, clauses, and structural layout."""

    def __init__(
        self,
        identifier: SectionIdentifier | None = None,
        extraction_service: DocumentExtractionService | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="identify_sections",
                name="identify_sections",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Identifies hierarchical document sections (H1, H2, H3), contractual clauses, "
                    "headings, captions, and structural reading boundaries."
                ),
                timeout_seconds=60.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=IdentifySectionsInput,
            )
        )
        self.identifier = identifier or SectionIdentifier()
        self.extraction_service = extraction_service or DocumentExtractionService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        file_path_str = parameters.get("file_path", "")
        if not file_path_str:
            raise ValueError("Parameter 'file_path' is required")

        path = Path(file_path_str)
        doc_id = parameters.get("document_id")

        extraction = None
        if doc_id:
            for cand in [
                Path(f"data/artifacts/extractions/{doc_id}.json"),
                Path(f"data/artifacts/extractions/doc_{doc_id}.json"),
            ]:
                if cand.exists():
                    try:
                        from docagent.document_intelligence.extraction.models import (
                            DocumentExtractionResult,
                        )

                        extraction = DocumentExtractionResult.model_validate_json(
                            cand.read_text(encoding="utf-8")
                        )
                        break
                    except Exception:
                        pass

        if extraction is None:
            extraction = self.extraction_service.extract_document(path, document_id=doc_id)
        structure = self.identifier.identify_structure(extraction.pages)

        return {
            "document_id": extraction.document_id,
            "section_count": len(structure.sections),
            "sections": [s.model_dump() for s in structure.sections],
            "heading_count": len(structure.headings),
            "headings": [h.model_dump() for h in structure.headings],
            "clause_count": len(structure.clauses),
            "clauses": [c.model_dump() for c in structure.clauses],
            "paragraphs_count": structure.paragraphs_count,
            "lists_count": structure.lists_count,
        }
