"""Deterministic Document Transformation Engine for DocAgent (Phase 2D).

Transforms Canonical Document Objects (CDO) into structured JSON, Markdown,
normalized tables, structured findings, and evidence-linked representations
while preserving source grounding, provenance, and result classifications.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOTable,
)
from docagent.document_intelligence.transformation.models import (
    EvidenceLink,
    TransformationTarget,
    TransformedDocument,
    TransformedFinding,
    TransformedTable,
)
from docagent.document_intelligence.validation.models import ValidationStatus

logger = logging.getLogger(__name__)

TRANSFORMATION_ENGINE_VERSION = "1.0.0"


class CDOTransformer:
    """Consumes Canonical Document Objects and deterministically produces transformation targets."""

    def __init__(self) -> None:
        pass

    def transform(
        self,
        cdo: CanonicalDocumentObject,
        target: TransformationTarget | str = TransformationTarget.STRUCTURED_JSON,
    ) -> TransformedDocument:
        """Transform a CDO into the requested target representation."""
        if isinstance(target, str):
            target = TransformationTarget(target)

        if target == TransformationTarget.STRUCTURED_JSON:
            return self._transform_to_json(cdo)
        elif target == TransformationTarget.MARKDOWN:
            return self._transform_to_markdown(cdo)
        elif target == TransformationTarget.NORMALIZED_TABLES:
            return self._transform_to_normalized_tables(cdo)
        elif target == TransformationTarget.STRUCTURED_FINDINGS:
            return self._transform_to_structured_findings(cdo)
        elif target == TransformationTarget.EVIDENCE_LINKED_CONTENT:
            return self._transform_to_evidence_linked(cdo)
        else:
            raise ValueError(f"Unsupported transformation target: {target}")

    def _transform_to_json(self, cdo: CanonicalDocumentObject) -> TransformedDocument:
        """Transform CDO into structured, cleanly hierarchical JSON representation."""
        content_dict = {
            "identity": {
                "document_id": cdo.identity.document_id,
                "original_filename": cdo.identity.original_filename,
                "content_hash": cdo.identity.content_hash,
                "file_size_bytes": cdo.identity.file_size_bytes,
                "detected_format": cdo.identity.detected_format,
                "ingested_at": cdo.identity.ingested_at.isoformat(),
            },
            "classification": {
                "primary_domain": cdo.classification.primary_label.domain,
                "document_type": cdo.classification.primary_label.document_type,
                "confidence": cdo.classification.primary_label.confidence,
                "is_mixed_document": cdo.classification.is_mixed_document,
            },
            "metadata": {
                "title": cdo.metadata.title,
                "author": cdo.metadata.author,
                "domain": cdo.metadata.domain,
                "document_type": cdo.metadata.document_type,
                "jurisdiction": cdo.metadata.jurisdiction,
                "issuing_entity": cdo.metadata.issuing_entity,
                "total_pages": cdo.total_pages,
                "reporting_period": (
                    cdo.metadata.reporting_period.fiscal_year
                    if cdo.metadata.reporting_period
                    else None
                ),
            },
            "structure": {
                "sections": [
                    {
                        "section_id": s.section_id,
                        "title": s.title,
                        "level": s.level,
                        "page_range": list(s.page_range),
                        "block_count": len(s.block_ids),
                        "parent_section_id": s.parent_section_id,
                        "evidence_ref": s.evidence_ref,
                    }
                    for s in cdo.structure.sections
                ],
                "headings_count": len(cdo.structure.headings),
                "clauses_count": len(cdo.structure.clauses),
            },
            "tables_count": len(cdo.tables),
            "figures_count": len(cdo.figures),
            "entities_count": len(cdo.entities),
            "relationships_count": len(cdo.relationships),
            "values_count": len(cdo.values),
            "validation_status": (
                cdo.validation_report.overall_status.value
                if cdo.validation_report
                else "unvalidated"
            ),
        }

        tables = self._extract_transformed_tables(cdo)
        findings = self._extract_transformed_findings(cdo)
        evidence_links = self._extract_evidence_links(cdo)

        return TransformedDocument(
            document_id=cdo.document_id,
            source_hash=cdo.identity.content_hash,
            target_format=TransformationTarget.STRUCTURED_JSON,
            transformation_version=TRANSFORMATION_ENGINE_VERSION,
            cdo_schema_version=cdo.identity.schema_version,
            generated_at=datetime.now(UTC),
            title=cdo.metadata.title or "Untitled Document",
            domain=cdo.metadata.domain,
            document_type=cdo.metadata.document_type,
            content_text=None,
            content_json=content_dict,
            tables=tables,
            findings=findings,
            evidence_links=evidence_links,
            metadata={
                "sections_count": len(cdo.structure.sections),
                "entities_count": len(cdo.entities),
                "values_count": len(cdo.values),
            },
        )

    def _transform_to_markdown(self, cdo: CanonicalDocumentObject) -> TransformedDocument:
        """Render high-fidelity Markdown representation with tables, headings, and citations."""
        lines: list[str] = []

        # Document Header
        lines.append(f"# {cdo.metadata.title}")
        lines.append("")
        lines.append(f"> **Document ID:** `{cdo.document_id}`  ")
        lines.append(
            f"> **Domain:** {cdo.metadata.domain.title()} | "
            f"**Type:** {cdo.metadata.document_type}  "
        )
        lines.append(
            f"> **Pages:** {cdo.total_pages} | **SHA-256:** `{cdo.identity.content_hash[:16]}...`  "
        )
        if cdo.metadata.reporting_period:
            period_str = (
                cdo.metadata.reporting_period.fiscal_year or cdo.metadata.reporting_period.raw_text
            )
            lines.append(f"> **Reporting Period:** {period_str}  ")
        lines.append("")

        # Sections
        if cdo.structure.sections:
            lines.append("## Table of Contents & Structure")
            lines.append("")
            for s in cdo.structure.sections:
                indent = "  " * (s.level - 1)
                lines.append(
                    f"{indent}- **{s.title}** (Pages {s.page_range[0]}–{s.page_range[1]}) "
                    f"`[{s.evidence_ref}]`"
                )
            lines.append("")

        # Tables Section
        transformed_tables = self._extract_transformed_tables(cdo)
        if transformed_tables:
            lines.append("## Tabular Data")
            lines.append("")
            for tbl in transformed_tables:
                tbl_title = tbl.title or f"Table {tbl.table_id} (Page {tbl.page_number})"
                lines.append(f"### {tbl_title}")
                lines.append(f"*Source Evidence: `{tbl.evidence_ref}`*")
                lines.append("")
                if tbl.headers:
                    lines.append("| " + " | ".join(tbl.headers) + " |")
                    lines.append("| " + " | ".join(["---"] * len(tbl.headers)) + " |")
                    for row in tbl.rows:
                        # Pad row if columns mismatch
                        padded = row + [""] * (len(tbl.headers) - len(row))
                        clean_row = [
                            c.replace("|", "\\|").replace("\n", " ")
                            for c in padded[: len(tbl.headers)]
                        ]
                        lines.append("| " + " | ".join(clean_row) + " |")
                lines.append("")

        # Key Entities & Values
        transformed_findings = self._extract_transformed_findings(cdo)
        if transformed_findings:
            lines.append("## Key Findings & Extracted Observations")
            lines.append("")
            lines.append("| ID | Category | Finding | Classification | Status | Evidence |")
            lines.append("| :--- | :--- | :--- | :---: | :---: | :--- |")
            for f in transformed_findings:
                ev_str = ", ".join(f.evidence_refs) if f.evidence_refs else "—"
                lines.append(
                    f"| `{f.finding_id}` | {f.category} | {f.title} | "
                    f"`{f.classification.value}` | `{f.validation_status.value}` | `{ev_str}` |"
                )
            lines.append("")

        # Validation Summary
        if cdo.validation_report:
            lines.append("## Validation Provenance")
            lines.append(
                f"- **Overall Status:** `{cdo.validation_report.overall_status.value.upper()}`"
            )
            vr = cdo.validation_report
            lines.append(
                f"- **Total Checks:** {vr.total_checks} (Passed: {vr.passed_checks}, "
                f"Failed: {vr.failed_checks}, Warnings: {vr.warning_checks})"
            )
            lines.append("")

        md_text = "\n".join(lines)
        return TransformedDocument(
            document_id=cdo.document_id,
            source_hash=cdo.identity.content_hash,
            target_format=TransformationTarget.MARKDOWN,
            transformation_version=TRANSFORMATION_ENGINE_VERSION,
            cdo_schema_version=cdo.identity.schema_version,
            generated_at=datetime.now(UTC),
            title=cdo.metadata.title or "Untitled Document",
            domain=cdo.metadata.domain,
            document_type=cdo.metadata.document_type,
            content_text=md_text,
            content_json=None,
            tables=transformed_tables,
            findings=transformed_findings,
            evidence_links=self._extract_evidence_links(cdo),
            metadata={"markdown_line_count": len(lines)},
        )

    def _transform_to_normalized_tables(self, cdo: CanonicalDocumentObject) -> TransformedDocument:
        """Extract and structure all document tables into standardized tabular matrices."""
        transformed_tables = self._extract_transformed_tables(cdo)
        tables_json = [tbl.model_dump() for tbl in transformed_tables]

        return TransformedDocument(
            document_id=cdo.document_id,
            source_hash=cdo.identity.content_hash,
            target_format=TransformationTarget.NORMALIZED_TABLES,
            transformation_version=TRANSFORMATION_ENGINE_VERSION,
            cdo_schema_version=cdo.identity.schema_version,
            generated_at=datetime.now(UTC),
            title=cdo.metadata.title or "Untitled Document",
            domain=cdo.metadata.domain,
            document_type=cdo.metadata.document_type,
            content_text=None,
            content_json={"tables": tables_json, "total_tables": len(transformed_tables)},
            tables=transformed_tables,
            findings=[],
            evidence_links=[
                EvidenceLink(
                    link_id=f"ev_tbl_{t.table_id}",
                    source_element_id=t.table_id,
                    element_type="table",
                    page_number=t.page_number,
                    bbox=t.bbox,
                    evidence_ref=t.evidence_ref,
                    text_snippet=t.title,
                )
                for t in transformed_tables
            ],
            metadata={"tables_count": len(transformed_tables)},
        )

    def _transform_to_structured_findings(
        self, cdo: CanonicalDocumentObject
    ) -> TransformedDocument:
        """Synthesize extracted values, entities, and risks into structured observations."""
        findings = self._extract_transformed_findings(cdo)
        findings_json = [f.model_dump() for f in findings]

        return TransformedDocument(
            document_id=cdo.document_id,
            source_hash=cdo.identity.content_hash,
            target_format=TransformationTarget.STRUCTURED_FINDINGS,
            transformation_version=TRANSFORMATION_ENGINE_VERSION,
            cdo_schema_version=cdo.identity.schema_version,
            generated_at=datetime.now(UTC),
            title=cdo.metadata.title or "Untitled Document",
            domain=cdo.metadata.domain,
            document_type=cdo.metadata.document_type,
            content_text=None,
            content_json={"findings": findings_json, "total_findings": len(findings)},
            tables=[],
            findings=findings,
            evidence_links=self._extract_evidence_links(cdo),
            metadata={"findings_count": len(findings)},
        )

    def _transform_to_evidence_linked(self, cdo: CanonicalDocumentObject) -> TransformedDocument:
        """Create a dense evidence map linking every element to coordinates and provenance."""
        links = self._extract_evidence_links(cdo)
        links_json = [lnk.model_dump() for lnk in links]

        # Generate evidence-annotated text preview
        lines = [f"# Evidence Map for {cdo.metadata.title}"]
        for link in links:
            bbox_str = (
                f"[{link.bbox.l:.1f}, {link.bbox.b:.1f}, {link.bbox.r:.1f}, {link.bbox.t:.1f}]"
                if link.bbox
                else "no_bbox"
            )
            lines.append(
                f"- Page {link.page_number} | `{link.element_type}` | `{link.source_element_id}` | "
                f"BBox {bbox_str} | Ref `{link.evidence_ref}`"
            )
            if link.text_snippet:
                lines.append(f'  Snippet: "{link.text_snippet[:100]}"')

        return TransformedDocument(
            document_id=cdo.document_id,
            source_hash=cdo.identity.content_hash,
            target_format=TransformationTarget.EVIDENCE_LINKED_CONTENT,
            transformation_version=TRANSFORMATION_ENGINE_VERSION,
            cdo_schema_version=cdo.identity.schema_version,
            generated_at=datetime.now(UTC),
            title=cdo.metadata.title or "Untitled Document",
            domain=cdo.metadata.domain,
            document_type=cdo.metadata.document_type,
            content_text="\n".join(lines),
            content_json={"evidence_links": links_json, "total_links": len(links)},
            tables=[],
            findings=[],
            evidence_links=links,
            metadata={"evidence_links_count": len(links)},
        )

    def _extract_transformed_tables(self, cdo: CanonicalDocumentObject) -> list[TransformedTable]:
        """Convert CDO tables into TransformedTable instances."""
        transformed: list[TransformedTable] = []
        for tbl in cdo.tables:
            grid = self._reconstruct_table_grid(tbl)
            if tbl.headers:
                headers = list(tbl.headers)
                rows = grid[1:] if grid and grid[0] == headers else grid
            else:
                headers = grid[0] if grid else []
                rows = grid[1:] if len(grid) > 1 else []

            # Extract numeric values
            num_vals: list[dict[str, Any]] = []
            for cell in tbl.cells:
                num = self._parse_cell_numeric(cell.text)
                if num is not None:
                    num_vals.append(
                        {
                            "row": cell.row_index,
                            "col": cell.col_index,
                            "value": num,
                            "raw": cell.text,
                        }
                    )

            transformed.append(
                TransformedTable(
                    table_id=tbl.table_id,
                    page_number=tbl.page_number,
                    title=f"Table {tbl.table_id} (Page {tbl.page_number})",
                    headers=headers,
                    rows=rows,
                    footers=[],
                    row_count=tbl.row_count,
                    col_count=tbl.col_count,
                    evidence_ref=tbl.evidence_ref,
                    bbox=tbl.bbox,
                    numeric_values=num_vals,
                )
            )
        return transformed

    def _parse_cell_numeric(self, text: str) -> float | None:
        """Attempt to parse cell text into a numeric float."""
        clean = text.strip()
        if not clean:
            return None
        import re

        clean = re.sub(r"^[$€£¥₹\s]+|^(?:Rs\.?|INR)\s*", "", clean, flags=re.IGNORECASE)
        clean = re.sub(r"[%]+$", "", clean)
        clean = clean.replace(",", "").strip()
        if clean.startswith("(") and clean.endswith(")"):
            clean = "-" + clean[1:-1].strip()
        try:
            return float(clean)
        except ValueError:
            return None

    def _reconstruct_table_grid(self, table: CDOTable) -> list[list[str]]:
        """Reconstruct 2D cell grid from unordered table cells."""
        if table.row_count <= 0 or table.col_count <= 0:
            return []

        grid: list[list[str]] = [
            ["" for _ in range(table.col_count)] for _ in range(table.row_count)
        ]
        for cell in table.cells:
            if cell.row_index < table.row_count and cell.col_index < table.col_count:
                grid[cell.row_index][cell.col_index] = cell.text.strip()
        return grid

    def _extract_transformed_findings(
        self, cdo: CanonicalDocumentObject
    ) -> list[TransformedFinding]:
        """Extract all quantitative values, entities, and structural elements as findings."""
        findings: list[TransformedFinding] = []
        f_idx = 1

        # 1. Extracted Values (Monetary, Percentage, Ratio, Date)
        for val in cdo.values:
            unit_str = val.currency if val.currency else val.unit
            findings.append(
                TransformedFinding(
                    finding_id=f"fnd_{f_idx}",
                    title=f"{val.value_type.value.title()}: {val.raw_text}",
                    description=(
                        f"Extracted {val.value_type.value} value '{val.raw_text}' "
                        f"normalized to {val.normalized_value} ({unit_str or 'units'})."
                    ),
                    category=f"quantitative.{val.value_type.value}",
                    classification=val.result_classification,
                    confidence=val.confidence,
                    validation_status=val.validation_status,
                    evidence_refs=[val.evidence_ref],
                    page_numbers=[self._extract_page_from_evidence(val.evidence_ref)],
                    raw_source_value=val.raw_text,
                    normalized_value=val.normalized_value,
                    unit=unit_str,
                    period=val.period,
                )
            )
            f_idx += 1

        # 2. Key Entities
        for ent in cdo.entities:
            pages = sorted({m.page_number for m in ent.mentions})
            ev_refs = [m.evidence_ref for m in ent.mentions]
            ent_confidence = (
                sum(m.confidence for m in ent.mentions) / len(ent.mentions) if ent.mentions else 1.0
            )
            findings.append(
                TransformedFinding(
                    finding_id=f"fnd_{f_idx}",
                    title=f"Entity ({ent.entity_type.value}): {ent.name}",
                    description=(
                        f"Recognized {ent.entity_type.value} '{ent.name}' "
                        f"with {len(ent.mentions)} mention(s) across pages {pages}."
                    ),
                    category=f"entity.{ent.entity_type.value}",
                    classification=ent.result_classification,
                    confidence=ent_confidence,
                    validation_status=ValidationStatus.VALID,
                    evidence_refs=ev_refs,
                    page_numbers=pages,
                    raw_source_value=ent.name,
                    normalized_value=ent.name,
                )
            )
            f_idx += 1

        return findings

    def _extract_evidence_links(self, cdo: CanonicalDocumentObject) -> list[EvidenceLink]:
        """Generate complete collection of EvidenceLink instances across CDO elements."""
        links: list[EvidenceLink] = []
        l_idx = 1

        for s in cdo.structure.sections:
            links.append(
                EvidenceLink(
                    link_id=f"lnk_{l_idx}",
                    source_element_id=s.section_id,
                    element_type="section",
                    page_number=s.page_range[0],
                    bbox=None,
                    evidence_ref=s.evidence_ref,
                    text_snippet=s.title,
                )
            )
            l_idx += 1

        for tbl in cdo.tables:
            links.append(
                EvidenceLink(
                    link_id=f"lnk_{l_idx}",
                    source_element_id=tbl.table_id,
                    element_type="table",
                    page_number=tbl.page_number,
                    bbox=tbl.bbox,
                    evidence_ref=tbl.evidence_ref,
                    text_snippet=f"Table {tbl.table_id} ({tbl.row_count}x{tbl.col_count})",
                )
            )
            l_idx += 1

        for fig in cdo.figures:
            links.append(
                EvidenceLink(
                    link_id=f"lnk_{l_idx}",
                    source_element_id=fig.figure_id,
                    element_type="figure",
                    page_number=fig.page_number,
                    bbox=fig.bbox,
                    evidence_ref=f"page:{fig.page_number}#{fig.figure_id}",
                    text_snippet=fig.caption,
                )
            )
            l_idx += 1

        for ent in cdo.entities:
            for m in ent.mentions:
                links.append(
                    EvidenceLink(
                        link_id=f"lnk_{l_idx}",
                        source_element_id=m.mention_id,
                        element_type="entity_mention",
                        page_number=m.page_number,
                        bbox=m.bbox,
                        evidence_ref=m.evidence_ref,
                        text_snippet=m.text,
                    )
                )
                l_idx += 1

        for val in cdo.values:
            links.append(
                EvidenceLink(
                    link_id=f"lnk_{l_idx}",
                    source_element_id=val.value_id,
                    element_type="value",
                    page_number=self._extract_page_from_evidence(val.evidence_ref),
                    bbox=None,
                    evidence_ref=val.evidence_ref,
                    text_snippet=val.raw_text,
                )
            )
            l_idx += 1

        return links

    def _extract_page_from_evidence(self, ev_ref: str) -> int:
        """Parse page number from evidence reference string like 'page:1#...'."""
        try:
            if ev_ref.startswith("page:"):
                p_part = ev_ref.split("#")[0].replace("page:", "")
                return int(p_part)
        except Exception:
            pass
        return 1
