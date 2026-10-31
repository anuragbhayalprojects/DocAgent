"""Governed Tool for Document Ingestion and Content-Addressed Registration."""

from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.ingestion.service import DocumentIngestionService
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class IngestDocumentInput(BaseModel):
    source_path: str = Field(..., description="Path to source document to ingest")
    original_filename: str | None = Field(default=None, description="Original filename metadata")
    metadata: dict[str, Any] | None = Field(default=None, description="Custom provenance metadata")
    storage_root: str | None = Field(
        default=None, description="Optional custom destination root directory"
    )
    db_path: str | None = Field(
        default=None, description="Optional path to SQLite database for repository persistence"
    )


class IngestDocumentTool(BaseTool):
    """Registers, hashes, validates, and stores document in content-addressed storage."""

    def __init__(self, service: DocumentIngestionService | None = None) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="ingest_document",
                name="ingest_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Registers, hashes, validates, and stores document in content-addressed "
                    "storage."
                ),
                timeout_seconds=30.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=IngestDocumentInput,
            )
        )
        self.service = service or DocumentIngestionService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        source_path = parameters.get("source_path", "")
        if not source_path:
            raise ValueError("Parameter 'source_path' is required")

        original_filename = parameters.get("original_filename")
        metadata = parameters.get("metadata")
        storage_root_param = parameters.get("storage_root")
        db_path_param = parameters.get("db_path")

        from pathlib import Path

        from docagent.document_intelligence.config import IngestionConfig

        repo = self.service.repository
        if db_path_param:
            from docagent.persistence.sqlite_repository import SQLiteTaskRepository

            repo = SQLiteTaskRepository(db_path_param)

        cfg = (
            IngestionConfig(storage_root=Path(storage_root_param))
            if storage_root_param
            else self.service.config
        )
        service = DocumentIngestionService(repository=repo, config=cfg)

        result = service.ingest_file(
            source_path=source_path,
            original_filename=original_filename,
            custom_metadata=metadata,
        )

        res = result.model_dump(mode="json")
        res["document"]["storage_path"] = str(result.document.storage_path)
        return res
