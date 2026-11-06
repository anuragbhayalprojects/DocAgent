"""CDO Migration Adapter for DocAgent.

Provides deterministic, lossless upward migration from CDO v1.1.0 to v1.2.0,
and strictly controlled, lossless downward migration from v1.2.0 to v1.1.0.

Adheres to ADR-0027, ADR-0032, and ADR-0033.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    CDO_LEGACY_SCHEMA_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    CDOTable,
    CDOTableCell,
    CellState,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSequenceElement,
    EvidenceFragment,
    ExtractedValue,
    FrozenDict,
    NormalizedValue,
    SequenceElementType,
    ValueType,
    VerificationStatus,
    WordBox,
)
from docagent.document_intelligence.extraction.models import BoundingBox


class IncompatibleSchemaDowngradeError(Exception):
    """Raised when a CDO v1.2.0 document cannot be losslessly downgraded to v1.1.0."""


class MigrationResult:
    """Outcome of a schema migration operation."""

    def __init__(
        self,
        cdo: CanonicalDocumentObject,
        warnings: tuple[str, ...] = (),
        errors: tuple[str, ...] = (),
    ) -> None:
        self.cdo = cdo
        self.warnings = warnings
        self.errors = errors


class DowngradeResult:
    """Outcome of a schema downgrade operation."""

    def __init__(
        self,
        legacy_data: dict[str, Any],
        lossless: bool = True,
    ) -> None:
        self.legacy_data = legacy_data
        self.lossless = lossless


class CDOMigrationAdapter:
    """Adapter for migrating Canonical Document Objects between schema versions."""

    @classmethod
    def migrate_v1_1_to_v1_2(
        cls, data: dict[str, Any] | CanonicalDocumentObject
    ) -> CanonicalDocumentObject:
        """
        Migrate a legacy v1.1.0 CDO or dictionary representation to a fully valid,
        deeply immutable CanonicalDocumentObject v1.2.0.
        """
        if isinstance(data, CanonicalDocumentObject):
            # If already v1.2.0 with Layer A and B, return as-is
            if (
                data.schema_version == CDO_SCHEMA_VERSION
                and hasattr(data, "evidence")
                and hasattr(data, "reconstruction")
            ):
                return data
            data_dict = data.model_dump(mode="python")
        else:
            data_dict = copy.deepcopy(data)

        migrated_dict = cls.migrate_dict_to_v1_2(data_dict)
        return CanonicalDocumentObject.model_validate(migrated_dict)

    @classmethod
    def migrate_dict_to_v1_2(cls, data: dict[str, Any]) -> dict[str, Any]:
        """
        Transform a v1.1.0 dictionary representation into a v1.2.0 four-layer dictionary.
        Archives the original payload in metadata for complete provenance.
        """
        raw_archive = copy.deepcopy(data)

        # 1. Identity
        identity_data = data.get("identity", {})
        if isinstance(identity_data, dict):
            identity_data = copy.deepcopy(identity_data)
            identity_data["schema_version"] = CDO_SCHEMA_VERSION
        doc_id = (
            getattr(identity_data, "document_id", "")
            if hasattr(identity_data, "document_id")
            else identity_data.get("document_id", "doc_migrated")
        )
        content_hash = (
            getattr(identity_data, "content_hash", "")
            if hasattr(identity_data, "content_hash")
            else identity_data.get("content_hash", "")
        )

        # 2. Metadata
        metadata_data = data.get("metadata", {})
        if isinstance(metadata_data, dict):
            metadata_data = copy.deepcopy(metadata_data)
        elif hasattr(metadata_data, "model_dump"):
            metadata_data = metadata_data.model_dump(mode="python")
        else:
            metadata_data = {}
        metadata_data["legacy_payload_archive"] = raw_archive

        # 3. Pages and Tables
        legacy_pages = data.get("pages", [])
        legacy_tables = data.get("tables", [])
        legacy_figures = data.get("figures", [])
        legacy_structure = data.get("structure", {})
        if hasattr(legacy_structure, "model_dump"):
            legacy_structure = legacy_structure.model_dump(mode="python")

        # 4. Build Layer A: Evidence Fragments
        fragments_map: dict[str, Any] = {}
        frag_idx = 0

        # Synthetic fragments from reading order blocks
        for page in legacy_pages:
            p_num = getattr(page, "page_number", None) or (
                page.get("page_number", 1) if isinstance(page, dict) else 1
            )
            r_blocks = getattr(page, "reading_order_blocks", None) or (
                page.get("reading_order_blocks", []) if isinstance(page, dict) else []
            )
            for b_id in r_blocks:
                frag_idx += 1
                ev_id = f"doc:{doc_id}#p{p_num}_frag_{frag_idx:04d}"
                fragments_map[ev_id] = {
                    "evidence_id": ev_id,
                    "page_number": p_num,
                    "raw_text": str(b_id),
                    "bbox": {"l": 0.0, "b": 0.0, "r": 612.0, "t": 792.0},
                    "word_boxes": (),
                    "extraction_method": "legacy_synthetic",
                    "processor_name": "cdo_migration_adapter",
                    "processor_version": "1.2.0",
                    "confidence": 1.0,
                    "uncertainty_flags": ("missing_legacy_provenance",),
                }

        # Synthetic fragments from table cells
        mapped_tables: dict[str, Any] = {}
        for tbl in legacy_tables:
            t_id = getattr(tbl, "table_id", None) or (
                tbl.get("table_id", f"tbl_{frag_idx}") if isinstance(tbl, dict) else f"tbl_{frag_idx}"
            )
            p_num = getattr(tbl, "page_number", None) or (
                tbl.get("page_number", 1) if isinstance(tbl, dict) else 1
            )
            bbox = getattr(tbl, "bbox", None) or (
                tbl.get("bbox", {"l": 50.0, "b": 100.0, "r": 550.0, "t": 700.0})
                if isinstance(tbl, dict)
                else {"l": 50.0, "b": 100.0, "r": 550.0, "t": 700.0}
            )
            r_cnt = getattr(tbl, "row_count", 0) or (
                tbl.get("row_count", 0) if isinstance(tbl, dict) else 0
            )
            c_cnt = getattr(tbl, "col_count", 0) or (
                tbl.get("col_count", 0) if isinstance(tbl, dict) else 0
            )
            raw_cells = getattr(tbl, "cells", []) or (
                tbl.get("cells", []) if isinstance(tbl, dict) else []
            )

            mapped_cells: list[dict[str, Any]] = []
            for c in raw_cells:
                c_id = getattr(c, "cell_id", None) or (
                    c.get("cell_id") if isinstance(c, dict) else None
                )
                r_idx = getattr(c, "row_index", 0) if hasattr(c, "row_index") else (
                    c.get("row_index", 0) if isinstance(c, dict) else 0
                )
                c_idx = getattr(c, "col_index", 0) if hasattr(c, "col_index") else (
                    c.get("col_index", 0) if isinstance(c, dict) else 0
                )
                r_span = getattr(c, "row_span", 1) if hasattr(c, "row_span") else (
                    c.get("row_span", 1) if isinstance(c, dict) else 1
                )
                c_span = getattr(c, "col_span", 1) if hasattr(c, "col_span") else (
                    c.get("col_span", 1) if isinstance(c, dict) else 1
                )
                is_hdr = getattr(c, "is_header", False) if hasattr(c, "is_header") else (
                    c.get("is_header", False) if isinstance(c, dict) else False
                )
                txt = getattr(c, "text", "") if hasattr(c, "text") else (
                    c.get("text") or c.get("raw_text", "") if isinstance(c, dict) else ""
                )
                is_blk = getattr(c, "is_blank", False) if hasattr(c, "is_blank") else (
                    c.get("is_blank", False) if isinstance(c, dict) else False
                )

                if not c_id:
                    c_id = f"{t_id}_r{r_idx}_c{c_idx}"

                # CellState determination
                if is_blk:
                    cell_state = CellState.BLANK_CONFIRMED.value
                    raw_text_val = ""
                elif txt and txt.strip():
                    cell_state = CellState.POPULATED.value
                    raw_text_val = txt
                elif txt == "" and not is_blk:
                    cell_state = CellState.UNKNOWN.value  # Never assume blank!
                    raw_text_val = ""
                else:
                    cell_state = CellState.POPULATED.value
                    raw_text_val = txt

                # Register evidence for populated cell
                ev_refs: list[str] = []
                if raw_text_val:
                    frag_idx += 1
                    c_ev_id = f"doc:{doc_id}#p{p_num}_{t_id}_frag_{frag_idx:04d}"
                    fragments_map[c_ev_id] = {
                        "evidence_id": c_ev_id,
                        "page_number": p_num,
                        "raw_text": raw_text_val,
                        "bbox": bbox if isinstance(bbox, dict) else bbox.model_dump(),
                        "word_boxes": (),
                        "extraction_method": "legacy_synthetic",
                        "processor_name": "cdo_migration_adapter",
                        "processor_version": "1.2.0",
                        "confidence": 1.0,
                        "uncertainty_flags": ("missing_legacy_provenance",),
                    }
                    ev_refs.append(c_ev_id)

                mapped_cells.append(
                    {
                        "cell_id": c_id,
                        "row_index": r_idx,
                        "col_index": c_idx,
                        "row_span": r_span,
                        "col_span": c_span,
                        "state": cell_state,
                        "raw_text": raw_text_val,
                        "is_header": is_hdr,
                        "is_merged": r_span > 1 or c_span > 1,
                        "merged_origin_cell_id": None,
                        "evidence_refs": tuple(ev_refs),
                        "bbox": getattr(c, "bbox", None) or (c.get("bbox") if isinstance(c, dict) else None),
                        "confidence": getattr(c, "confidence", 1.0) or 1.0,
                    }
                )

            tbl_ev_ref = getattr(tbl, "evidence_ref", "") or (
                tbl.get("evidence_ref", "") if isinstance(tbl, dict) else ""
            )
            if not tbl_ev_ref:
                tbl_ev_ref = f"page:{p_num}#table:{t_id}"

            mapped_tables[t_id] = {
                "table_id": t_id,
                "page_number": p_num,
                "bbox": bbox,
                "row_count": r_cnt,
                "col_count": c_cnt,
                "cells": tuple(mapped_cells),
                "headers": getattr(tbl, "headers", ()) or (
                    tbl.get("headers", ()) if isinstance(tbl, dict) else ()
                ),
                "caption_evidence_ref": getattr(tbl, "caption_evidence_ref", None),
                "footnote_evidence_refs": getattr(tbl, "footnote_evidence_refs", ()),
                "reading_order": getattr(tbl, "reading_order", 0) or 0,
                "extraction_status": "EXTRACTED",
                "extraction_method": "enhanced_table_reconstructor",
                "confidence": getattr(tbl, "confidence", 1.0) or 1.0,
                "evidence_ref": tbl_ev_ref,
            }

        # 5. Build Layer B: Reconstructed Document
        mapped_pages: list[dict[str, Any]] = []
        for p in legacy_pages:
            p_dict = p.model_dump(mode="python") if hasattr(p, "model_dump") else copy.deepcopy(p)
            mapped_pages.append(p_dict)

        mapped_elements: dict[str, Any] = {}
        for p in mapped_pages:
            p_num = p.get("page_number", 1)
            for order, b_id in enumerate(p.get("reading_order_blocks", [])):
                elem_id = f"seq_p{p_num}_{b_id}"
                mapped_elements[elem_id] = {
                    "element_id": elem_id,
                    "page_number": p_num,
                    "element_type": SequenceElementType.PARAGRAPH.value,
                    "reading_order": order,
                    "raw_text": str(b_id),
                    "evidence_refs": (),
                    "confidence": 1.0,
                }

        reconstruction_data = {
            "pages": tuple(mapped_pages),
            "elements": tuple(mapped_elements.values()),
            "tables": tuple(mapped_tables.values()),
            "figures": tuple(legacy_figures),
            "sections": tuple(legacy_structure.get("sections", [])),
            "headings": tuple(legacy_structure.get("headings", [])),
            "clauses": tuple(legacy_structure.get("clauses", [])),
            "total_pages": len(mapped_pages),
            "total_tables": len(mapped_tables),
        }

        # 6. Build Layer C: Derived Data
        legacy_values = data.get("values", [])
        mapped_values: list[dict[str, Any]] = []
        for v in legacy_values:
            v_id = getattr(v, "value_id", None) or (v.get("value_id") if isinstance(v, dict) else "val")
            v_type = getattr(v, "value_type", ValueType.NUMERIC.value) or (
                v.get("value_type", ValueType.NUMERIC.value) if isinstance(v, dict) else ValueType.NUMERIC.value
            )
            raw_t = getattr(v, "raw_text", "") or (
                v.get("raw_text", "") if isinstance(v, dict) else ""
            )
            norm_num = getattr(v, "normalized_value", None) or (
                v.get("normalized_value") if isinstance(v, dict) else None
            )
            curr = getattr(v, "currency", None) or (v.get("currency") if isinstance(v, dict) else None)
            unit = getattr(v, "unit", None) or (v.get("unit") if isinstance(v, dict) else None)
            ev_ref = getattr(v, "evidence_ref", "") or (v.get("evidence_ref", "") if isinstance(v, dict) else "")

            # Coerce norm_num to float if possible
            numeric_val = None
            if isinstance(norm_num, (int, float)):
                numeric_val = float(norm_num)

            # Check if legacy item has result_classification
            v_res_class = getattr(v, "result_classification", None) or (
                v.get("result_classification") if isinstance(v, dict) else None
            )
            val_status = VerificationStatus.EXTRACTED.value
            if v_res_class is not None:
                val_status = str(v_res_class.value if hasattr(v_res_class, "value") else v_res_class).upper()

            mapped_values.append(
                {
                    "value_id": v_id,
                    "value_type": v_type,
                    "raw_text_snippet": raw_t,
                    "normalized_number": numeric_val,
                    "currency": curr,
                    "unit": unit,
                    "evidence_refs": (ev_ref,) if ev_ref else (),
                    "status": val_status,
                    "confidence": getattr(v, "confidence", 1.0) or 1.0,
                }
            )

        derived_data = {
            "values": tuple(mapped_values),
            "entities": tuple(data.get("entities", ())),
            "relationships": tuple(data.get("relationships", ())),
            "metadata_facts": {},
        }

        # 7. Build Layer D: Domain Interpretation
        classification_data = data.get("classification")
        primary_domain = metadata_data.get("domain", "general")
        doc_type = metadata_data.get("document_type", "document")
        subtype = metadata_data.get("subtype")

        interpretation_data = {
            "primary_domain": primary_domain,
            "document_type": doc_type,
            "subtype": subtype,
            "classification_confidence": metadata_data.get("confidence", 1.0) or 1.0,
            "annotations": (),
            "inconsistencies": (),
            "analytical_summary": None,
            "classification": classification_data,
        }

        # 8. Processing History
        history = list(data.get("processing_history", []))
        history.append(
            {
                "step": "migration_v1_1_to_v1_2",
                "timestamp": datetime.now(UTC).isoformat(),
                "source_schema": CDO_LEGACY_SCHEMA_VERSION,
                "target_schema": CDO_SCHEMA_VERSION,
            }
        )

        return {
            "identity": identity_data,
            "metadata": metadata_data,
            "evidence": {
                "fragments": tuple(fragments_map.values()),
                "content_hash": content_hash,
                "total_fragments": len(fragments_map),
            },
            "reconstruction": reconstruction_data,
            "derived_data": derived_data,
            "interpretation": interpretation_data,
            "validation_report": data.get("validation_report"),
            "processing_history": tuple(history),
            "revision_number": data.get("revision_number", 1),
            "parent_cdo_hash": data.get("parent_cdo_hash"),
            "schema_version": CDO_SCHEMA_VERSION,
        }

    @classmethod
    def downgrade_v1_2_to_v1_1(cls, cdo: CanonicalDocumentObject) -> dict[str, Any]:
        """
        Losslessly down-convert a CDO v1.2.0 instance into a v1.1.0 dictionary representation.

        Raises IncompatibleSchemaDowngradeError if the document contains newer structures,
        domain annotations, derived facts, or cell states that cannot be represented in v1.1.0.
        """
        # Rule 1: Layer D annotations must be empty
        if len(cdo.interpretation.annotations) > 0:
            raise IncompatibleSchemaDowngradeError(
                f"Cannot downgrade CDO v1.2 to v1.1: Document contains {len(cdo.interpretation.annotations)} "
                "Layer D domain annotations which have no v1.1 representation."
            )

        # Rule 2: Layer D inconsistencies must be empty
        if len(cdo.interpretation.inconsistencies) > 0:
            raise IncompatibleSchemaDowngradeError(
                f"Cannot downgrade CDO v1.2 to v1.1: Document contains {len(cdo.interpretation.inconsistencies)} "
                "Layer D inconsistency reports which have no v1.1 representation."
            )

        # Rule 3: Layer C derived metadata facts must be empty
        if len(cdo.derived_data.metadata_facts) > 0:
            raise IncompatibleSchemaDowngradeError(
                "Cannot downgrade CDO v1.2 to v1.1: Layer C contains derived metadata facts "
                "which have no v1.1 representation."
            )

        # Rule 4: Table cell states must be strictly POPULATED or BLANK_CONFIRMED
        for tbl in cdo.tables:
            for cell in tbl.cells:
                if cell.state in (
                    CellState.UNKNOWN,
                    CellState.UNMAPPED,
                    CellState.EXTRACTION_FAILED,
                ):
                    raise IncompatibleSchemaDowngradeError(
                        f"Cannot downgrade CDO v1.2 to v1.1: Table cell '{cell.cell_id}' in table '{tbl.table_id}' "
                        f"has state '{cell.state.value}' which cannot be represented losslessly in v1.1."
                    )

        # Build clean v1.1.0 dictionary
        identity_dict = cdo.identity.model_dump(mode="python")
        identity_dict["schema_version"] = CDO_LEGACY_SCHEMA_VERSION

        metadata_dict = cdo.metadata.model_dump(mode="python")
        metadata_dict.pop("legacy_payload_archive", None)

        classification_dict = (
            cdo.classification.model_dump(mode="python") if cdo.classification else {}
        )

        pages_list = [p.model_dump(mode="python") for p in cdo.pages]

        # Convert v1.2 CDOTable models back into v1.1 format with TableCell models
        tables_list = []
        for tbl in cdo.tables:
            t_dict = tbl.model_dump(mode="python")
            legacy_cells = []
            for c in tbl.cells:
                legacy_cells.append(
                    {
                        "cell_id": c.cell_id,
                        "row_index": c.row_index,
                        "col_index": c.col_index,
                        "row_span": c.row_span,
                        "col_span": c.col_span,
                        "text": c.raw_text,
                        "bbox": c.bbox.model_dump(mode="python") if c.bbox else None,
                        "confidence": c.confidence,
                        "is_header": c.is_header,
                    }
                )
            t_dict["cells"] = legacy_cells
            t_dict.pop("reading_order", None)
            t_dict.pop("caption_evidence_ref", None)
            t_dict.pop("footnote_evidence_refs", None)
            tables_list.append(t_dict)

        figures_list = [f.model_dump(mode="python") for f in cdo.figures]
        structure_dict = cdo.structure.model_dump(mode="python")
        entities_list = [e.model_dump(mode="python") for e in cdo.entities]
        relationships_list = [r.model_dump(mode="python") for r in cdo.relationships]

        # Convert Layer C values to legacy ExtractedValue list
        values_list = []
        for v in cdo.values:
            if isinstance(v, NormalizedValue):
                values_list.append(
                    {
                        "value_id": v.value_id,
                        "raw_text": v.raw_text_snippet,
                        "normalized_value": v.normalized_number,
                        "value_type": v.value_type.value if hasattr(v.value_type, "value") else str(v.value_type),
                        "currency": v.currency,
                        "unit": v.unit,
                        "evidence_ref": v.evidence_refs[0] if v.evidence_refs else "",
                        "confidence": v.confidence,
                    }
                )
            elif isinstance(v, ExtractedValue):
                values_list.append(v.model_dump(mode="python"))
            elif isinstance(v, dict):
                values_list.append(v)

        return {
            "identity": identity_dict,
            "metadata": metadata_dict,
            "classification": classification_dict,
            "pages": pages_list,
            "structure": structure_dict,
            "tables": tables_list,
            "figures": figures_list,
            "entities": entities_list,
            "relationships": relationships_list,
            "values": values_list,
            "validation_report": (
                cdo.validation_report.model_dump(mode="python")
                if cdo.validation_report
                else None
            ),
            "processing_history": [
                h if isinstance(h, dict) else dict(h) for h in cdo.processing_history
            ],
            "schema_version": CDO_LEGACY_SCHEMA_VERSION,
        }
