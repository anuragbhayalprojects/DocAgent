"""Governed Tool for Building and Persisting Canonical Document Objects (CDO)."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class BuildCDOInput(BaseModel):
    file_path: str = Field(..., description="Path to target document file to process into CDO")
    document_id: str | None = Field(default=None, description="Optional unique document identifier")
    db_path: str | None = Field(default=None, description="Optional database path for persistence")


class BuildCDOTool(BaseTool):
    """Transforms documents into lossless, validated Canonical Document Objects (CDO)."""

    def __init__(self, service: DocumentUnderstandingService | None = None) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="construct_canonical_document",
                name="construct_canonical_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Transforms document extraction results into a versioned, validated "
                    "Canonical Document Object (CDO) with semantic classification, structure, "
                    "entities, and values."
                ),
                timeout_seconds=60.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=BuildCDOInput,
            )
        )
        self.service = service or DocumentUnderstandingService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        file_path_str = parameters.get("file_path", "")
        if not file_path_str:
            raise ValueError("Parameter 'file_path' is required")

        path = Path(file_path_str)
        doc_id = parameters.get("document_id")
        db_path = parameters.get("db_path")

        if db_path and not self.service.repository:
            self.service.repository = SQLiteTaskRepository(db_path)

        cdo = self.service.process_document(file_path=path, document_id=doc_id)

        # Write CDO artifact to disk for cross-stage isolation and persistence
        out_p_str = parameters.get("cdo_output_path")
        if out_p_str:
            cdo_file = Path(out_p_str)
        else:
            cdo_dir = Path("data/processed")
            cdo_dir.mkdir(parents=True, exist_ok=True)
            cdo_file = cdo_dir / f"{cdo.identity.document_id}_cdo.json"

        cdo_file.write_text(
            json.dumps(cdo.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        val_report = cdo.validation_report
        return {
            "document_id": cdo.identity.document_id,
            "cdo_path": str(cdo_file),
            "schema_version": cdo.identity.schema_version,
            "overall_status": cdo.identity.overall_status.value,
            "domain": cdo.metadata.domain,
            "document_type": cdo.metadata.document_type,
            "page_count": len(cdo.pages),
            "section_count": len(cdo.structure.sections),
            "entity_count": len(cdo.entities),
            "value_count": len(cdo.values),
            "table_count": len(cdo.tables),
            "figure_count": len(cdo.figures),
            "validation_status": val_report.overall_status.value if val_report else "unvalidated",
            "validation_issues_count": len(val_report.issues) if val_report else 0,
        }
