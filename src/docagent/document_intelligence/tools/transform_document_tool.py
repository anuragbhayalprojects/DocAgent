"""Governed Tool for Transforming Canonical Document Objects (CDO)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.document_intelligence.transformation.models import (
    TransformationTarget,
    TransformedDocument,
)
from docagent.document_intelligence.transformation.transformer import CDOTransformer
from docagent.export.base import atomic_export_write
from docagent.tools.base import BaseTool
from docagent.tools.models import ToolCategory, ToolExecutionMode, ToolMetadata


class TransformDocumentInput(BaseModel):
    cdo_path: str | None = Field(default=None, description="Path to CDO JSON file")
    document_id: str | None = Field(default=None, description="Document ID in persistence store")
    file_path: str | None = Field(
        default=None, description="Direct file path to process and transform"
    )
    target_format: str = Field(
        default="structured_json",
        description=(
            "Target: structured_json, markdown, normalized_tables, "
            "structured_findings, evidence_linked_content"
        ),
    )
    output_path: str | None = Field(
        default=None, description="Optional path to write transformed deliverable"
    )
    overwrite: bool = Field(
        default=False, description="Whether to overwrite existing output_path if it exists"
    )


class TransformDocumentTool(BaseTool):
    """Transforms a CDO into targeted representations (JSON, Markdown, tables, etc.)."""

    def __init__(
        self,
        transformer: CDOTransformer | None = None,
        service: DocumentUnderstandingService | None = None,
    ) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="transform_document",
                name="transform_document",
                category=ToolCategory.DOCUMENT_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description=(
                    "Transforms a Canonical Document Object (CDO) into structured JSON, "
                    "Markdown, normalized tables, structured findings, or evidence links."
                ),
                timeout_seconds=30.0,
                read_only=False,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                input_schema=TransformDocumentInput,
            )
        )
        self.transformer = transformer or CDOTransformer()
        self.service = service or DocumentUnderstandingService()

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        cdo = self._resolve_cdo(parameters)
        target_str = parameters.get("target_format", "structured_json")
        target = TransformationTarget(target_str)

        transformed: TransformedDocument = self.transformer.transform(cdo, target)

        output_path_str = parameters.get("output_path")
        written_path: str | None = None
        if output_path_str:
            out_p = Path(output_path_str)

            def write_transformed(dest: Path) -> None:
                if transformed.content_text is not None:
                    dest.write_text(transformed.content_text, encoding="utf-8")
                else:
                    dest.write_text(
                        json.dumps(
                            transformed.model_dump(mode="json"), indent=2, ensure_ascii=False
                        ),
                        encoding="utf-8",
                    )

            atomic_export_write(
                out_p, write_transformed, overwrite=bool(parameters.get("overwrite", False))
            )
            written_path = str(out_p)

        return {
            "document_id": transformed.document_id,
            "target_format": transformed.target_format.value,
            "title": transformed.title,
            "domain": transformed.domain,
            "tables_count": len(transformed.tables),
            "findings_count": len(transformed.findings),
            "evidence_links_count": len(transformed.evidence_links),
            "output_path": written_path,
        }

    def _resolve_cdo(self, parameters: dict[str, Any]) -> CanonicalDocumentObject:
        cdo_path = parameters.get("cdo_path")
        if cdo_path:
            p = Path(cdo_path)
            if not p.exists():
                raise FileNotFoundError(f"CDO file '{p}' not found")
            return CanonicalDocumentObject.model_validate_json(p.read_text(encoding="utf-8"))

        doc_id = parameters.get("document_id")
        if doc_id:
            cdo = self.service.get_canonical_document(doc_id)
            if cdo:
                return cdo
            potential_p = Path("data/processed") / f"{doc_id}_cdo.json"
            if potential_p.exists():
                return CanonicalDocumentObject.model_validate_json(
                    potential_p.read_text(encoding="utf-8")
                )
            raise FileNotFoundError(f"CDO for document_id '{doc_id}' not found in service")

        file_path = parameters.get("file_path")
        if file_path:
            p = Path(file_path)
            if not p.exists():
                raise FileNotFoundError(f"Source file '{p}' not found")
            return self.service.process_document(file_path=p)

        raise ValueError("Must provide 'cdo_path', 'document_id', or 'file_path'")
