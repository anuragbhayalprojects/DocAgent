"""Governed Tool for Entity and Value Extraction."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.document_understanding.entities import EntityExtractor
from docagent.document_intelligence.document_understanding.values import ValueExtractor
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class ExtractEntitiesInput(BaseModel):
    file_path: str = Field(..., description="Path to target document file to inspect")
    document_id: str | None = Field(default=None, description="Optional unique document identifier")


class ExtractEntitiesTool(BaseTool):
    """Extracts named entities, relationships, monetary values, and dates with evidence."""

    def __init__(
        self,
        entity_extractor: EntityExtractor | None = None,
        value_extractor: ValueExtractor | None = None,
        extraction_service: DocumentExtractionService | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="extract_entities_and_values",
                name="extract_entities_and_values",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Extracts recognized named entities (companies, regulators, persons), "
                    "grounded relationships, monetary amounts, percentages, and dates with "
                    "evidence references."
                ),
                timeout_seconds=60.0,
                read_only=True,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=ExtractEntitiesInput,
            )
        )
        self.entity_extractor = entity_extractor or EntityExtractor()
        self.value_extractor = value_extractor or ValueExtractor()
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
        entities, relationships = self.entity_extractor.extract_entities_and_relationships(
            extraction.pages
        )
        values, relevant_dates, primary_period = self.value_extractor.extract_values(
            extraction.pages
        )

        return {
            "document_id": extraction.document_id,
            "entity_count": len(entities),
            "entities": [e.model_dump() for e in entities],
            "relationship_count": len(relationships),
            "relationships": [r.model_dump() for r in relationships],
            "value_count": len(values),
            "values": [v.model_dump() for v in values],
            "date_count": len(relevant_dates),
            "reporting_period": primary_period.model_dump() if primary_period else None,
        }
