"""Governed Tool for Document Semantic Classification."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.classification.classifier import DocumentClassifier
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class ClassifyDocumentInput(BaseModel):
    file_path: str = Field(..., description="Path to target document file to classify")
    document_id: str | None = Field(default=None, description="Optional unique document identifier")


class ClassifyDocumentTool(BaseTool):
    """Classifies document domain, type, subtype, multi-label profiles, and segments."""

    def __init__(
        self,
        classifier: DocumentClassifier | None = None,
        extraction_service: DocumentExtractionService | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="classify_document",
                name="classify_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Classifies document business domain, type, subtype, multi-label profiles, "
                    "page-level classifications, and segment boundaries."
                ),
                timeout_seconds=60.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ClassifyDocumentInput,
            )
        )
        self.classifier = classifier or DocumentClassifier()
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
        classification = self.classifier.classify_document(
            pages=extraction.pages,
            document_title=path.name,
        )

        return {
            "document_id": extraction.document_id,
            "primary_label": classification.primary_label.model_dump(),
            "secondary_labels": [lbl.model_dump() for lbl in classification.secondary_labels],
            "is_mixed_document": classification.is_mixed_document,
            "segment_count": len(classification.segment_classifications),
            "segments": [seg.model_dump() for seg in classification.segment_classifications],
            "taxonomy_version": classification.taxonomy_version,
        }
