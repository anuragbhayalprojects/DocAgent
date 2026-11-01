"""Stage Registry and Parameter/Output Adapters for Governed Pipeline Tools (Phase 2E).

Maps pipeline stage categories and tool identifiers to standardized parameter builders
and output unpackers, ensuring consistent data flow across pipeline stages.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from docagent.document_intelligence.pipeline.models import (
    PipelineArtifact,
    PipelineStageDefinition,
    StageCategory,
)
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext


def _compute_sha256(path: Path) -> str:
    """Compute SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


logger = logging.getLogger("docagent.document_intelligence.pipeline.stage_registry")

# Type aliases for stage adapter hooks
ParamBuilder = Callable[[PipelineContext, PipelineStageDefinition], dict[str, Any]]
OutputMapper = Callable[[dict[str, Any], PipelineContext, PipelineStageDefinition], None]


class StageAdapter:
    """Encapsulates parameter building and output mapping for a governed tool stage."""

    def __init__(
        self,
        tool_id: str,
        category: StageCategory,
        param_builder: ParamBuilder,
        output_mapper: OutputMapper,
    ) -> None:
        self.tool_id = tool_id
        self.category = category
        self.param_builder = param_builder
        self.output_mapper = output_mapper


class StageRegistry:
    """Registry managing stage adapter configurations and parameter mappings."""

    def __init__(self) -> None:
        self._adapters: dict[str, StageAdapter] = {}
        self._register_default_adapters()

    def register(self, adapter: StageAdapter) -> None:
        """Register an adapter for a tool_id."""
        self._adapters[adapter.tool_id] = adapter

    def get(self, tool_id: str) -> StageAdapter | None:
        """Retrieve the adapter for a tool_id, or None if using default pass-through."""
        return self._adapters.get(tool_id)

    def build_parameters(
        self, context: PipelineContext, stage_def: PipelineStageDefinition
    ) -> dict[str, Any]:
        """Construct the parameter dictionary for a stage execution."""
        adapter = self.get(stage_def.tool_id)
        if adapter:
            params = adapter.param_builder(context, stage_def)
        else:
            # Fallback pass-through: populate from required/optional inputs and defaults
            params = dict(stage_def.parameters)
            for key in stage_def.required_inputs + stage_def.optional_inputs:
                if context.has(key):
                    params[key] = context.get(key)

        # Merge any explicit stage parameters defined in YAML
        for k, v in stage_def.parameters.items():
            if k not in params:
                params[k] = v
        return params

    def map_output(
        self,
        tool_output: dict[str, Any],
        context: PipelineContext,
        stage_def: PipelineStageDefinition,
    ) -> None:
        """Unpack tool execution output into PipelineContext."""
        adapter = self.get(stage_def.tool_id)
        if adapter:
            adapter.output_mapper(tool_output, context, stage_def)
        else:
            # Fallback: copy matching output_keys into context
            for key in stage_def.output_keys:
                if key in tool_output:
                    context.set(key, tool_output[key])

    def _register_default_adapters(self) -> None:
        """Register adapters for all DocAgent governed document intelligence tools."""

        # 1. Ingestion
        def _build_ingest(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            src = ctx.get("source_path")
            return {
                "source_path": str(src),
                "original_filename": ctx.get("original_filename"),
                "metadata": ctx.get("metadata", {}),
            }

        def _map_ingest(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            raw_doc = out.get("document")
            doc: dict[str, Any] = raw_doc if isinstance(raw_doc, dict) else out
            if "document_id" in doc:
                ctx.set("document_id", doc["document_id"])
            if "file_hash" in doc:
                ctx.set("file_hash", doc["file_hash"])
            if "storage_path" in doc:
                ctx.set("storage_path", str(doc["storage_path"]))
                ctx.set("file_path", str(doc["storage_path"]))
            if "file_size_bytes" in doc:
                ctx.set("file_size_bytes", doc["file_size_bytes"])

            # Fallback file_path to source_path if not set by ingestion
            if not ctx.has("file_path"):
                ctx.set("file_path", str(ctx.get("source_path", "")))

        self.register(
            StageAdapter("ingest_document", StageCategory.INGESTION, _build_ingest, _map_ingest)
        )

        # 2. File Identification
        def _build_identify(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {"file_path": str(file_path)}

        def _map_identify(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "detected_format" in out:
                ctx.set("detected_format", out["detected_format"])
            if "mime_type" in out:
                ctx.set("mime_type", out["mime_type"])
            if "modality" in out:
                ctx.set("modality", out["modality"])

        self.register(
            StageAdapter(
                "identify_file_format", StageCategory.IDENTIFICATION, _build_identify, _map_identify
            )
        )

        # 3. PDF Inspection
        def _build_inspect(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {"pdf_path": str(file_path), "file_path": str(file_path)}

        def _map_inspect(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "page_count" in out:
                ctx.set("page_count", out["page_count"])
            if "is_encrypted" in out:
                ctx.set("is_encrypted", out["is_encrypted"])
            if "metadata" in out:
                ctx.set("pdf_metadata", out["metadata"])

        self.register(
            StageAdapter("inspect_pdf", StageCategory.MODALITY, _build_inspect, _map_inspect)
        )

        # 4. Digital PDF Parsing
        def _build_parse(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {"pdf_path": str(file_path), "file_path": str(file_path)}

        def _map_parse(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "pages" in out:
                ctx.set("parsed_pages", out["pages"])
            if "text_blocks" in out:
                ctx.set("text_blocks", out["text_blocks"])
            if "char_count" in out:
                ctx.set("char_count", out["char_count"])

        self.register(
            StageAdapter("parse_digital_pdf", StageCategory.PARSING, _build_parse, _map_parse)
        )

        # 5. Document Extraction
        def _build_extract(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {
                "file_path": str(file_path),
                "document_id": ctx.get("document_id"),
                "ocr_strategy": stage.parameters.get("ocr_strategy", "hybrid"),
            }

        def _map_extract(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "extracted_document" in out:
                ctx.set("extracted_document", out["extracted_document"])
            if "extracted_pages" in out:
                ctx.set("extracted_pages", out["extracted_pages"])
            if "table_count" in out:
                ctx.set("table_count", out["table_count"])

        self.register(
            StageAdapter("extract_document", StageCategory.LAYOUT, _build_extract, _map_extract)
        )

        # 6. Table Extraction
        def _build_extract_tables(
            ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {"file_path": str(file_path)}

        def _map_extract_tables(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "tables" in out:
                ctx.set("tables", out["tables"])
            if "table_count" in out:
                ctx.set("table_count", out["table_count"])

        self.register(
            StageAdapter(
                "extract_table_data",
                StageCategory.LAYOUT,
                _build_extract_tables,
                _map_extract_tables,
            )
        )

        # 7. Document Classification
        def _build_classify(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {
                "file_path": str(file_path),
                "document_id": ctx.get("document_id"),
                "extracted_document": ctx.get("extracted_document"),
            }

        def _map_classify(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "classification" in out:
                ctx.set("classification", out["classification"])
            if "document_type" in out:
                ctx.set("document_type", out["document_type"])
            if "domain" in out:
                ctx.set("domain", out["domain"])

        self.register(
            StageAdapter(
                "classify_document", StageCategory.CLASSIFICATION, _build_classify, _map_classify
            )
        )

        # 8. Section Identification
        def _build_sections(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {
                "file_path": str(file_path),
                "extracted_document": ctx.get("extracted_document"),
                "document_id": ctx.get("document_id"),
            }

        def _map_sections(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "sections" in out:
                ctx.set("sections", out["sections"])

        self.register(
            StageAdapter(
                "identify_sections", StageCategory.UNDERSTANDING, _build_sections, _map_sections
            )
        )

        # 9. Entity & Value Extraction
        def _build_entities(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {
                "file_path": str(file_path),
                "extracted_document": ctx.get("extracted_document"),
                "document_id": ctx.get("document_id"),
            }

        def _map_entities(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "entities" in out:
                ctx.set("entities", out["entities"])
            if "values" in out:
                ctx.set("values", out["values"])

        entities_adapter = StageAdapter(
            "extract_entities_and_values",
            StageCategory.UNDERSTANDING,
            _build_entities,
            _map_entities,
        )
        self.register(entities_adapter)
        self.register(
            StageAdapter(
                "extract_entities", StageCategory.UNDERSTANDING, _build_entities, _map_entities
            )
        )

        # 10. Build CDO
        def _build_cdo_params(
            ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> dict[str, Any]:
            file_path = ctx.get("file_path") or ctx.get("storage_path") or ctx.get("source_path")
            return {
                "file_path": str(file_path),
                "document_id": ctx.get("document_id"),
                "extracted_document": ctx.get("extracted_document"),
                "classification": ctx.get("classification"),
                "sections": ctx.get("sections"),
                "entities": ctx.get("entities"),
                "tables": ctx.get("tables"),
            }

        def _map_cdo_params(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "cdo_path" in out:
                ctx.set("cdo_path", out["cdo_path"])
                p = Path(out["cdo_path"])
                if p.exists():
                    try:
                        from docagent.document_intelligence.canonical_document.models import (
                            CanonicalDocumentObject,
                        )

                        ctx.set(
                            "cdo",
                            CanonicalDocumentObject.model_validate_json(
                                p.read_text(encoding="utf-8")
                            ),
                        )
                    except Exception as e:
                        logger.warning("Could not deserialize CDO from %s: %s", p, e)
            if "document_id" in out:
                ctx.set("document_id", out["document_id"])
            if "cdo" in out:
                ctx.set("cdo", out["cdo"])
            if "cdo_data" in out:
                ctx.set("cdo_data", out["cdo_data"])

        self.register(
            StageAdapter(
                "construct_canonical_document",
                StageCategory.CANONICALIZATION,
                _build_cdo_params,
                _map_cdo_params,
            )
        )
        self.register(
            StageAdapter(
                "build_cdo", StageCategory.CANONICALIZATION, _build_cdo_params, _map_cdo_params
            )
        )

        # 11. Validate CDO
        def _build_val_cdo(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            return {
                "document_id": ctx.get("document_id"),
                "cdo_path": ctx.get("cdo_path"),
            }

        def _map_val_cdo(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "overall_status" in out:
                ctx.set("cdo_validation", {"is_valid": out["overall_status"] == "valid", **out})
                ctx.set("is_cdo_valid", out["overall_status"] == "valid")
            elif "valid" in out:
                ctx.set("cdo_validation", {"is_valid": bool(out["valid"]), **out})
                ctx.set("is_cdo_valid", bool(out["valid"]))
            if "checks" in out:
                ctx.set("validation_checks", out["checks"])

        self.register(
            StageAdapter(
                "validate_canonical_document",
                StageCategory.VALIDATION,
                _build_val_cdo,
                _map_val_cdo,
            )
        )
        self.register(
            StageAdapter("validate_cdo", StageCategory.VALIDATION, _build_val_cdo, _map_val_cdo)
        )

        # 12. Transform Document
        def _build_transform(
            ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> dict[str, Any]:
            return {
                "document_id": ctx.get("document_id"),
                "cdo_path": ctx.get("cdo_path"),
                "target_format": stage.parameters.get("target_format", "structured_json"),
                "transformation_type": stage.parameters.get("transformation_type", "report_ready"),
            }

        def _map_transform(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "transformed_document" in out:
                ctx.set("transformed_document", out["transformed_document"])

        self.register(
            StageAdapter(
                "transform_document", StageCategory.TRANSFORMATION, _build_transform, _map_transform
            )
        )

        # 13. Generate Report
        def _build_report(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            out_dir = Path("data/temporary")
            out_dir.mkdir(parents=True, exist_ok=True)
            doc_id = ctx.get("document_id") or "doc"
            rep_file = out_dir / f"{doc_id}_report.json"
            return {
                "document_id": ctx.get("document_id"),
                "cdo_path": ctx.get("cdo_path"),
                "report_type": ctx.get("report_type")
                or stage.parameters.get("report_type", "general_summary"),
                "title": ctx.get("report_title")
                or stage.parameters.get("title", "Document Analysis Report"),
                "output_path": str(rep_file),
                "overwrite": True,
            }

        def _map_report(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "output_path" in out and out["output_path"]:
                ctx.set("report_path", out["output_path"])
                p = Path(out["output_path"])
                if p.exists():
                    try:
                        import json

                        ctx.set("generated_report", json.loads(p.read_text(encoding="utf-8")))
                    except Exception as e:
                        logger.warning("Could not load report from %s: %s", p, e)
            if "report" in out:
                ctx.set("generated_report", out["report"])
            if "report_id" in out:
                ctx.set("report_id", out["report_id"])

        self.register(
            StageAdapter("generate_report", StageCategory.REPORTING, _build_report, _map_report)
        )

        # 14. Export Report
        def _build_export(ctx: PipelineContext, stage: PipelineStageDefinition) -> dict[str, Any]:
            rep = ctx.get("generated_report")
            fmt = ctx.get("export_format") or stage.parameters.get("format", "json")
            out_path = ctx.get("export_output_path") or stage.parameters.get("output_path")
            if not out_path:
                doc_id = ctx.get("document_id", "doc")
                out_dir = Path("data/artifacts")
                out_dir.mkdir(parents=True, exist_ok=True)
                ext = "md" if fmt.lower() == "markdown" else fmt.lower()
                out_path = f"data/artifacts/{doc_id}_deliverable.{ext}"
            return {
                "report": rep,
                "report_path": ctx.get("report_path"),
                "format": fmt,
                "output_path": str(out_path),
                "overwrite": True,
                "options": ctx.get("export_options")
                or stage.parameters.get("options", {"overwrite": True}),
            }

        def _map_export(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            out_path_val = out.get("output_path") or (
                out.get("export_result", {}).get("output_path")
                if isinstance(out.get("export_result"), dict)
                else None
            )
            if out_path_val:
                p = Path(str(out_path_val))
                if p.exists():
                    artifact = PipelineArtifact(
                        artifact_id=f"art_{stage.stage_id}_{p.name}",
                        artifact_type=p.suffix.lstrip("."),
                        storage_path=str(p),
                        content_hash=out.get("content_hash") or _compute_sha256(p),
                        file_size_bytes=out.get("file_size_bytes") or p.stat().st_size,
                    )
                    ctx.add_artifact("primary_export", artifact)
                    ctx.set("primary_export_path", str(p))

        self.register(
            StageAdapter("export_report", StageCategory.EXPORT, _build_export, _map_export)
        )

        # 15. Validate Deliverable
        def _build_val_deliv(
            ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> dict[str, Any]:
            return {
                "report": ctx.get("generated_report"),
                "report_path": ctx.get("report_path"),
                "deliverable_path": ctx.get("primary_export_path"),
            }

        def _map_val_deliv(
            out: dict[str, Any], ctx: PipelineContext, stage: PipelineStageDefinition
        ) -> None:
            if "valid" in out:
                ctx.set("is_deliverable_valid", out["valid"])
            if "deliverable_validation_result" in out:
                ctx.set("deliverable_validation_result", out["deliverable_validation_result"])

        self.register(
            StageAdapter(
                "validate_report_deliverable",
                StageCategory.VALIDATION,
                _build_val_deliv,
                _map_val_deliv,
            )
        )
        self.register(
            StageAdapter(
                "validate_deliverable", StageCategory.VALIDATION, _build_val_deliv, _map_val_deliv
            )
        )
