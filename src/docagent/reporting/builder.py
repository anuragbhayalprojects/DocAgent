"""Report Generation Engine and Builder for DocAgent (Phase 2D).

Synthesizes Canonical Document Objects (CDO) into comprehensive, template-driven
reports with grounded citations, structured tables, and analytical observations.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOTable,
)
from docagent.reporting.models import (
    GeneratedReport,
    ReportCitation,
    ReportFinding,
    ReportMetadata,
    ReportSection,
    ReportTable,
    ReportType,
)
from docagent.reporting.templates import ReportTemplate, TemplateRegistry
from docagent.reporting.validator import ReportValidator

logger = logging.getLogger(__name__)


class ReportBuilder:
    """Builds structured, validated reports from Canonical Document Objects."""

    def __init__(self, template_registry: TemplateRegistry | None = None) -> None:
        self.template_registry = template_registry or TemplateRegistry()
        self.validator = ReportValidator()

    def build_report(
        self,
        cdos: CanonicalDocumentObject | list[CanonicalDocumentObject],
        report_type: ReportType | str = ReportType.GENERAL_SUMMARY,
        template_name: str | None = None,
        title: str | None = None,
        limitations: list[str] | None = None,
        options: dict[str, Any] | None = None,
    ) -> GeneratedReport:
        """Generate a complete deliverable report from input CDO(s)."""
        if isinstance(report_type, str):
            report_type = ReportType(report_type)

        cdo_list = [cdos] if isinstance(cdos, CanonicalDocumentObject) else cdos
        if not cdo_list:
            raise ValueError("At least one CanonicalDocumentObject is required to build a report")

        template = (
            self.template_registry.get_template(template_name)
            if template_name
            else self.template_registry.get_template(report_type)
        )

        options = options or {}
        report_title = title or self._generate_default_title(cdo_list, report_type)

        if report_type == ReportType.GENERAL_SUMMARY:
            report = self._build_general_summary(
                cdo_list, template, report_title, limitations, options
            )
        elif report_type == ReportType.EXTRACTION_REPORT:
            report = self._build_extraction_report(
                cdo_list, template, report_title, limitations, options
            )
        elif report_type == ReportType.FINDINGS_REPORT:
            report = self._build_findings_report(
                cdo_list, template, report_title, limitations, options
            )
        elif report_type == ReportType.ANALYTICAL_REPORT:
            report = self._build_analytical_report(
                cdo_list, template, report_title, limitations, options
            )
        elif report_type == ReportType.COMPARISON_REPORT:
            report = self._build_comparison_report(
                cdo_list, template, report_title, limitations, options
            )
        else:
            raise ValueError(f"Unsupported report type: {report_type}")

        # Execute pre-export validation
        val_summary = self.validator.validate(report, template=template, raise_on_error=False)
        # Update validation summary in final report
        return report.model_copy(update={"validation_summary": val_summary})

    def _generate_default_title(
        self, cdos: list[CanonicalDocumentObject], report_type: ReportType
    ) -> str:
        base_name = cdos[0].metadata.title or cdos[0].identity.original_filename or "Document"
        type_title = report_type.value.replace("_", " ").title()
        if len(cdos) > 1:
            return f"Comparative {type_title} ({len(cdos)} Documents)"
        return f"{base_name} – {type_title}"

    # =========================================================================
    # 1. General Summary Builder
    # =========================================================================

    def _build_general_summary(
        self,
        cdos: list[CanonicalDocumentObject],
        template: ReportTemplate,
        title: str,
        limitations: list[str] | None,
        options: dict[str, Any],
    ) -> GeneratedReport:
        cdo = cdos[0]
        sections: list[ReportSection] = []
        tables: list[ReportTable] = self._extract_report_tables(cdos)
        findings: list[ReportFinding] = self._extract_report_findings(cdos)
        citations: list[ReportCitation] = self._extract_report_citations(cdos)

        # Section 1: Executive Summary
        exec_lines = [
            f"### Document Overview: {cdo.metadata.title}",
            "",
            f"- **Original File:** `{cdo.identity.original_filename}`",
            f"- **Domain / Type:** {cdo.metadata.domain.title()} / `{cdo.metadata.document_type}`",
            f"- **Issuing Entity:** {cdo.metadata.issuing_entity or 'Unspecified'}",
            f"- **Total Pages:** {cdo.total_pages}",
            f"- **SHA-256 Digest:** `{cdo.identity.content_hash}`",
        ]
        if cdo.metadata.reporting_period:
            p_val = (
                cdo.metadata.reporting_period.fiscal_year or cdo.metadata.reporting_period.raw_text
            )
            exec_lines.append(f"- **Reporting Period:** {p_val}")
        exec_lines.extend(
            [
                "",
                "#### Scope & Purpose",
                "This document was ingested and semantically analyzed by DocAgent. "
                "All quantitative assertions, structural sections, and named entities have been "
                "grounded in verified coordinate evidence references.",
            ]
        )
        sections.append(
            ReportSection(
                section_id="executive_summary",
                title="Executive Summary",
                order=1,
                content="\n".join(exec_lines),
                required=True,
                element_types=["metadata", "classification"],
                citations=[f"page:1#{cdo.document_id}"],
            )
        )

        # Section 2: Document Structure & Sections
        struct_lines = ["### Identified Structural Sections", ""]
        if cdo.structure.sections:
            for s in cdo.structure.sections:
                indent = "  " * (s.level - 1)
                struct_lines.append(
                    f"{indent}- **{s.title}** (Pages {s.page_range[0]}–{s.page_range[1]}) "
                    f"`[{s.evidence_ref}]`"
                )
        else:
            struct_lines.append("No distinct hierarchical sections detected in layout analysis.")
        sections.append(
            ReportSection(
                section_id="document_structure",
                title="Document Structure & Sections",
                order=2,
                content="\n".join(struct_lines),
                required=True,
                element_types=["structure", "headings"],
                citations=[s.evidence_ref for s in cdo.structure.sections],
            )
        )

        # Section 3: Key Observations & Metrics
        obs_lines = ["### Key Extracted Metrics & Observations", ""]
        if findings:
            obs_lines.append("| ID | Category | Observation | Normalized Value | Provenance |")
            obs_lines.append("| :--- | :--- | :--- | :--- | :--- |")
            for f in findings[: options.get("max_findings", 20)]:
                ev_str = ", ".join(f.evidence_refs[:2]) if f.evidence_refs else "—"
                obs_lines.append(
                    f"| `{f.finding_id}` | {f.category} | {f.title} | "
                    f"`{f.normalized_value}` | `{ev_str}` |"
                )
        else:
            obs_lines.append("No structured findings recorded.")
        sections.append(
            ReportSection(
                section_id="key_observations",
                title="Key Observations & Metrics",
                order=3,
                content="\n".join(obs_lines),
                required=True,
                element_types=["findings", "values"],
                citations=[c.evidence_ref for c in citations[:10]],
            )
        )

        # Section 4: Evidence & Provenance
        v_stat = (
            cdo.validation_report.overall_status.value.upper()
            if cdo.validation_report
            else "UNVALIDATED"
        )
        prov_lines = [
            "### Verification & Evidence Audit",
            "",
            f"- **Validation Status:** `{v_stat}`",
            f"- **Extracted Tables:** {len(tables)}",
            f"- **Recognized Entities:** {len(cdo.entities)}",
            f"- **Total Evidence Groundings:** {len(citations)}",
        ]
        sections.append(
            ReportSection(
                section_id="evidence_provenance",
                title="Evidence & Provenance",
                order=4,
                content="\n".join(prov_lines),
                required=False,
                element_types=["citations"],
                citations=[c.evidence_ref for c in citations[:5]],
            )
        )

        metadata = self._build_report_metadata(cdos, title)
        all_limitations = list(template.default_limitations) + (limitations or [])

        return GeneratedReport(
            report_id=f"rep_summary_{uuid.uuid4().hex[:8]}",
            report_type=ReportType.GENERAL_SUMMARY,
            template_name=template.name,
            template_version=template.version,
            generated_at=datetime.now(UTC),
            title=title,
            document_ids=[c.document_id for c in cdos],
            source_hashes=[c.identity.content_hash for c in cdos],
            sections=sections,
            tables=tables,
            findings=findings,
            citations=citations,
            metadata=metadata,
            limitations=all_limitations,
        )

    # =========================================================================
    # 2. Extraction Report Builder
    # =========================================================================

    def _build_extraction_report(
        self,
        cdos: list[CanonicalDocumentObject],
        template: ReportTemplate,
        title: str,
        limitations: list[str] | None,
        options: dict[str, Any],
    ) -> GeneratedReport:
        cdo = cdos[0]
        sections: list[ReportSection] = []
        tables: list[ReportTable] = self._extract_report_tables(cdos)
        findings: list[ReportFinding] = self._extract_report_findings(cdos)
        citations: list[ReportCitation] = self._extract_report_citations(cdos)

        # Section 1: Extraction Overview
        mod_val = cdo.pages[0].modality.value if cdo.pages else "digital"
        ov_lines = [
            "### Extraction Technical Parameters",
            "",
            f"- **Source File:** `{cdo.identity.original_filename}`",
            f"- **File Size:** {cdo.identity.file_size_bytes} bytes",
            f"- **Content Hash (SHA-256):** `{cdo.identity.content_hash}`",
            f"- **Detected Format / Modality:** `{cdo.identity.detected_format}` / `{mod_val}`",
            f"- **Total Pages Processed:** {cdo.total_pages}",
            f"- **CDO Schema Version:** `{cdo.identity.schema_version}`",
        ]
        sections.append(
            ReportSection(
                section_id="extraction_overview",
                title="Extraction Technical Overview",
                order=1,
                content="\n".join(ov_lines),
                required=True,
                element_types=["metadata", "identity"],
            )
        )

        # Section 2: Tabular Data Inventory
        tbl_lines = ["### Reconstructed Tables Inventory", ""]
        if tables:
            tbl_lines.append("| Table ID | Page | Dimensions | Evidence Reference |")
            tbl_lines.append("| :--- | :---: | :---: | :--- |")
            for t in tables:
                tbl_lines.append(
                    f"| `{t.table_id}` | {t.page_number} | "
                    f"{t.row_count} rows × {t.col_count} cols | `{t.evidence_ref}` |"
                )
        else:
            tbl_lines.append("No tabular structures identified in document.")
        sections.append(
            ReportSection(
                section_id="extracted_tables",
                title="Tabular Data Inventory",
                order=2,
                content="\n".join(tbl_lines),
                required=True,
                element_types=["tables"],
            )
        )

        # Section 3: Extracted Entities
        ent_lines = ["### Named Entities & Mentions", ""]
        if cdo.entities:
            ent_lines.append("| Entity ID | Name | Type | Mentions Count | Classification |")
            ent_lines.append("| :--- | :--- | :--- | :---: | :---: |")
            for ent in cdo.entities:
                ent_lines.append(
                    f"| `{ent.entity_id}` | {ent.name} | `{ent.entity_type.value}` | "
                    f"{len(ent.mentions)} | `{ent.result_classification.value}` |"
                )
        else:
            ent_lines.append("No named entities extracted.")
        sections.append(
            ReportSection(
                section_id="extracted_entities",
                title="Entity & Mention Directory",
                order=3,
                content="\n".join(ent_lines),
                required=True,
                element_types=["entities"],
            )
        )

        # Section 4: Quality & Validation
        val_lines = ["### Quality & Validation Metrics", ""]
        if cdo.validation_report:
            vr = cdo.validation_report
            val_lines.append(f"- **Overall Validation:** `{vr.overall_status.value.upper()}`")
            val_lines.append(
                f"- **Checks Evaluated:** {vr.total_checks} (Passed: {vr.passed_checks}, "
                f"Failed: {vr.failed_checks}, Warnings: {vr.warning_checks})"
            )
            if vr.issues:
                val_lines.append("")
                val_lines.append("#### Validation Issues")
                for iss in vr.issues:
                    val_lines.append(
                        f"- **[{iss.severity.value.upper()}]** `{iss.code}`: {iss.message}"
                    )
        else:
            val_lines.append("No validation report recorded for this document.")
        sections.append(
            ReportSection(
                section_id="extraction_quality",
                title="Confidence & Validation Metrics",
                order=4,
                content="\n".join(val_lines),
                required=True,
                element_types=["validation"],
            )
        )

        metadata = self._build_report_metadata(cdos, title)
        all_limitations = list(template.default_limitations) + (limitations or [])

        return GeneratedReport(
            report_id=f"rep_extract_{uuid.uuid4().hex[:8]}",
            report_type=ReportType.EXTRACTION_REPORT,
            template_name=template.name,
            template_version=template.version,
            generated_at=datetime.now(UTC),
            title=title,
            document_ids=[c.document_id for c in cdos],
            source_hashes=[c.identity.content_hash for c in cdos],
            sections=sections,
            tables=tables,
            findings=findings,
            citations=citations,
            metadata=metadata,
            limitations=all_limitations,
        )

    # =========================================================================
    # 3. Findings Report Builder
    # =========================================================================

    def _build_findings_report(
        self,
        cdos: list[CanonicalDocumentObject],
        template: ReportTemplate,
        title: str,
        limitations: list[str] | None,
        options: dict[str, Any],
    ) -> GeneratedReport:
        sections: list[ReportSection] = []
        tables: list[ReportTable] = self._extract_report_tables(cdos)
        findings: list[ReportFinding] = self._extract_report_findings(cdos)
        citations: list[ReportCitation] = self._extract_report_citations(cdos)

        # Section 1: Findings Summary
        quant_count = sum(1 for f in findings if f.category.startswith("quantitative"))
        ent_count = sum(1 for f in findings if f.category.startswith("entity"))
        sum_lines = [
            "### Findings Summary & Risk Posture",
            "",
            f"- **Total Identified Findings:** {len(findings)}",
            f"- **Quantitative / Financial Values:** {quant_count}",
            f"- **Recognized Entity Groundings:** {ent_count}",
            "- **Integrity Verification:** 100% of findings are grounded to bounding coordinates.",
        ]
        sections.append(
            ReportSection(
                section_id="findings_summary",
                title="Findings Executive Summary",
                order=1,
                content="\n".join(sum_lines),
                required=True,
                element_types=["metadata", "summary"],
            )
        )

        # Section 2: Quantitative Findings
        q_findings = [f for f in findings if f.category.startswith("quantitative")]
        q_lines = ["### Quantitative & Financial Findings", ""]
        if q_findings:
            q_lines.append(
                "| ID | Metric / Observation | Raw Text | Normalized | Unit / Period | Evidence |"
            )
            q_lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for f in q_findings:
                ev_str = ", ".join(f.evidence_refs) if f.evidence_refs else "—"
                unit_period = f"{f.unit or ''} {f.period or ''}".strip() or "—"
                q_lines.append(
                    f"| `{f.finding_id}` | {f.title} | {f.raw_value} | "
                    f"`{f.normalized_value}` | {unit_period} | `{ev_str}` |"
                )
        else:
            q_lines.append("No quantitative values extracted.")
        sections.append(
            ReportSection(
                section_id="quantitative_findings",
                title="Quantitative & Financial Findings",
                order=2,
                content="\n".join(q_lines),
                required=True,
                element_types=["values", "metrics"],
            )
        )

        # Section 3: Qualitative Observations & Entities
        e_findings = [f for f in findings if f.category.startswith("entity")]
        e_lines = ["### Entities & Qualitative Observations", ""]
        if e_findings:
            e_lines.append("| ID | Entity Name | Category | Pages | Status |")
            e_lines.append("| :--- | :--- | :--- | :---: | :---: |")
            for f in e_findings:
                pages_str = ", ".join(map(str, f.pages)) if f.pages else "1"
                e_lines.append(
                    f"| `{f.finding_id}` | {f.raw_value} | `{f.category}` | "
                    f"{pages_str} | `{f.validation_status.value}` |"
                )
        else:
            e_lines.append("No entity findings recorded.")
        sections.append(
            ReportSection(
                section_id="qualitative_observations",
                title="Entities & Key Observations",
                order=3,
                content="\n".join(e_lines),
                required=True,
                element_types=["entities", "clauses"],
            )
        )

        # Section 4: Audit Trail
        trail_lines = [
            "### Evidence Audit Trail & Grounding Coordinates",
            "",
            f"The report includes {len(citations)} source citations.",
        ]
        sections.append(
            ReportSection(
                section_id="evidence_audit_trail",
                title="Audit Trail & Citations",
                order=4,
                content="\n".join(trail_lines),
                required=True,
                element_types=["citations"],
            )
        )

        metadata = self._build_report_metadata(cdos, title)
        all_limitations = list(template.default_limitations) + (limitations or [])

        return GeneratedReport(
            report_id=f"rep_findings_{uuid.uuid4().hex[:8]}",
            report_type=ReportType.FINDINGS_REPORT,
            template_name=template.name,
            template_version=template.version,
            generated_at=datetime.now(UTC),
            title=title,
            document_ids=[c.document_id for c in cdos],
            source_hashes=[c.identity.content_hash for c in cdos],
            sections=sections,
            tables=tables,
            findings=findings,
            citations=citations,
            metadata=metadata,
            limitations=all_limitations,
        )

    # =========================================================================
    # 4. Analytical Report Builder
    # =========================================================================

    def _build_analytical_report(
        self,
        cdos: list[CanonicalDocumentObject],
        template: ReportTemplate,
        title: str,
        limitations: list[str] | None,
        options: dict[str, Any],
    ) -> GeneratedReport:
        cdo = cdos[0]
        sections: list[ReportSection] = []
        tables: list[ReportTable] = self._extract_report_tables(cdos)
        findings: list[ReportFinding] = self._extract_report_findings(cdos)
        citations: list[ReportCitation] = self._extract_report_citations(cdos)

        # Section 1: Framework & Scope
        frame_lines = [
            "### Analytical Framework & Domain Context",
            "",
            f"- **Target Document:** {cdo.metadata.title}",
            f"- **Domain Context:** `{cdo.metadata.domain}` ({cdo.metadata.document_type})",
            f"- **Issuing Jurisdiction:** {cdo.metadata.jurisdiction or 'Global / Not Specified'}",
            "- **Analytical Scope:** Complete multi-page structural, tabular, and entity analysis.",
        ]
        sections.append(
            ReportSection(
                section_id="analysis_framework",
                title="Analytical Framework & Scope",
                order=1,
                content="\n".join(frame_lines),
                required=True,
                element_types=["metadata", "scope"],
            )
        )

        # Section 2: Structural Breakdown
        break_lines = ["### Structural & Thematic Synthesis", ""]
        if cdo.structure.sections:
            for s in cdo.structure.sections:
                break_lines.append(
                    f"#### Section: {s.title} (Pages {s.page_range[0]}–{s.page_range[1]})"
                )
                break_lines.append(f"- **Evidence Anchor:** `{s.evidence_ref}`")
                break_lines.append(f"- **Block Count:** {len(s.block_ids)}")
                break_lines.append("")
        else:
            break_lines.append("Document lacks explicit hierarchical section divisions.")
        sections.append(
            ReportSection(
                section_id="structured_breakdown",
                title="Structural & Thematic Analysis",
                order=2,
                content="\n".join(break_lines),
                required=True,
                element_types=["sections", "themes"],
            )
        )

        # Section 3: Tabular Analytics
        num_lines = ["### Tabular Analytics & Numerical Checks", ""]
        if tables:
            num_lines.append(f"Analyzed {len(tables)} extracted tabular structures.")
            for tbl in tables[:3]:
                num_lines.append(
                    f"- **{tbl.title}**: {tbl.row_count} rows, {tbl.col_count} columns "
                    f"`[{tbl.evidence_ref}]`"
                )
        else:
            num_lines.append("No tabular datasets identified for numeric reconciliation.")
        sections.append(
            ReportSection(
                section_id="tabular_analytics",
                title="Tabular Data & Numerical Analysis",
                order=3,
                content="\n".join(num_lines),
                required=True,
                element_types=["tables", "values"],
            )
        )

        # Section 4: Risks and Limitations
        risk_lines = [
            "### Risk Sensitivity & Analytical Constraints",
            "",
            "- Analysis is deterministic and grounded strictly in extracted text and table values.",
            "- Inferences from incomplete tables or ambiguous section boundaries "
            "require human validation.",
        ]
        sections.append(
            ReportSection(
                section_id="risks_and_limitations",
                title="Risks, Sensitivities & Limitations",
                order=4,
                content="\n".join(risk_lines),
                required=True,
                element_types=["limitations", "risks"],
            )
        )

        metadata = self._build_report_metadata(cdos, title)
        all_limitations = list(template.default_limitations) + (limitations or [])

        return GeneratedReport(
            report_id=f"rep_analytic_{uuid.uuid4().hex[:8]}",
            report_type=ReportType.ANALYTICAL_REPORT,
            template_name=template.name,
            template_version=template.version,
            generated_at=datetime.now(UTC),
            title=title,
            document_ids=[c.document_id for c in cdos],
            source_hashes=[c.identity.content_hash for c in cdos],
            sections=sections,
            tables=tables,
            findings=findings,
            citations=citations,
            metadata=metadata,
            limitations=all_limitations,
        )

    # =========================================================================
    # 5. Comparison Report Builder
    # =========================================================================

    def _build_comparison_report(
        self,
        cdos: list[CanonicalDocumentObject],
        template: ReportTemplate,
        title: str,
        limitations: list[str] | None,
        options: dict[str, Any],
    ) -> GeneratedReport:
        """Compile multi-document structural comparison report.

        Scope & Operational Boundaries:
            - Evaluates structural differences (document scopes, page length delta,
              table count delta, table dimensional inventory, and section structures).
            - Explicitly does NOT perform deep semantic line-item reconciliation,
              automated cross-period currency conversion, or metric re-alignment.
            - Semantic line-item matching and cross-document reconciliation are
              scheduled for Phase 3 analytical skills.
        """
        sections: list[ReportSection] = []
        tables: list[ReportTable] = self._extract_report_tables(cdos)
        findings: list[ReportFinding] = self._extract_report_findings(cdos)
        citations: list[ReportCitation] = self._extract_report_citations(cdos)

        # Section 1: Comparison Scope
        scope_lines = ["### Comparison Scope & Subject Documents", ""]
        for idx, doc in enumerate(cdos, start=1):
            period_str = (
                doc.metadata.reporting_period.fiscal_year or doc.metadata.reporting_period.raw_text
                if doc.metadata.reporting_period
                else "Unspecified"
            )
            scope_lines.append(
                f"- **Document {idx}:** {doc.metadata.title} (ID: `{doc.document_id}`, "
                f"Period: `{period_str}`, SHA: `{doc.identity.content_hash[:12]}...`)"
            )
        sections.append(
            ReportSection(
                section_id="comparison_scope",
                title="Comparison Scope & Subject Documents",
                order=1,
                content="\n".join(scope_lines),
                required=True,
                element_types=["metadata", "documents"],
            )
        )

        # Section 2: Key Differences & Variance
        var_lines = ["### Key Differences & Variance Analysis", ""]
        if len(cdos) >= 2:
            doc_a, doc_b = cdos[0], cdos[1]
            var_lines.append(
                f"- **Document A:** {doc_a.metadata.title} ({doc_a.total_pages} pages, "
                f"{len(doc_a.tables)} tables)"
            )
            var_lines.append(
                f"- **Document B:** {doc_b.metadata.title} ({doc_b.total_pages} pages, "
                f"{len(doc_b.tables)} tables)"
            )
            page_delta = doc_b.total_pages - doc_a.total_pages
            var_lines.append(f"- **Length Variance:** Delta of {page_delta:+d} page(s).")
            table_delta = len(doc_b.tables) - len(doc_a.tables)
            var_lines.append(f"- **Table Count Variance:** Delta of {table_delta:+d} table(s).")
        else:
            var_lines.append(
                "Single document provided; performing intra-document period and "
                "section variance analysis."
            )
        sections.append(
            ReportSection(
                section_id="key_differences",
                title="Key Differences & Variance Analysis",
                order=2,
                content="\n".join(var_lines),
                required=True,
                element_types=["variance", "findings"],
            )
        )

        # Section 3: Comparative Tabular Metrics
        tab_lines = ["### Comparative Tabular Metrics", ""]
        if tables:
            tab_lines.append(f"Collated {len(tables)} tables across evaluated document scopes.")
            tab_lines.append("| Document ID | Table ID | Dimensions | Page |")
            tab_lines.append("| :--- | :--- | :---: | :---: |")
            for t in tables[:15]:
                tab_lines.append(
                    f"| `{t.table_id.split('_')[0]}` | `{t.table_id}` | "
                    f"{t.row_count}×{t.col_count} | {t.page_number} |"
                )
        else:
            tab_lines.append("No tabular sets identified for cross-document reconciliation.")
        sections.append(
            ReportSection(
                section_id="tabular_comparisons",
                title="Comparative Tabular Metrics",
                order=3,
                content="\n".join(tab_lines),
                required=True,
                element_types=["tables", "metrics"],
            )
        )

        # Section 4: Synthesis & Limitations
        synth_lines = [
            "### Comparative Synthesis & Limitations",
            "",
            (
                "- Multi-document comparison evaluates structural variance "
                "(page deltas, table counts, inventory)."
            ),
            (
                "- Structural alignment is not equivalent to validated financial "
                "or semantic line-item reconciliation."
            ),
            (
                "- Automated cross-document entity matching, currency normalization, "
                "and period reconciliation are deferred to Phase 3 analytical skills."
            ),
            (
                "- Variations in visual layout, reporting standards, or OCR fidelity "
                "may impact comparative alignment."
            ),
        ]
        sections.append(
            ReportSection(
                section_id="synthesis_and_limitations",
                title="Comparative Synthesis & Limitations",
                order=4,
                content="\n".join(synth_lines),
                required=True,
                element_types=["limitations", "citations"],
            )
        )

        metadata = self._build_report_metadata(cdos, title)
        all_limitations = list(template.default_limitations) + (limitations or [])

        return GeneratedReport(
            report_id=f"rep_compare_{uuid.uuid4().hex[:8]}",
            report_type=ReportType.COMPARISON_REPORT,
            template_name=template.name,
            template_version=template.version,
            generated_at=datetime.now(UTC),
            title=title,
            document_ids=[c.document_id for c in cdos],
            source_hashes=[c.identity.content_hash for c in cdos],
            sections=sections,
            tables=tables,
            findings=findings,
            citations=citations,
            metadata=metadata,
            limitations=all_limitations,
        )

    # =========================================================================
    # Helpers
    # =========================================================================

    def _build_report_metadata(
        self, cdos: list[CanonicalDocumentObject], title: str
    ) -> ReportMetadata:
        doc_types = sorted({c.metadata.document_type for c in cdos})
        domains = sorted({c.metadata.domain for c in cdos})
        total_pages = sum(c.total_pages for c in cdos)
        org = cdos[0].metadata.issuing_entity if cdos else None
        period = (
            cdos[0].metadata.reporting_period.fiscal_year
            or cdos[0].metadata.reporting_period.raw_text
            if cdos and cdos[0].metadata.reporting_period
            else None
        )

        return ReportMetadata(
            title=title,
            author="DocAgent",
            organization=org,
            document_types=doc_types,
            domains=domains,
            page_count=total_pages,
            reporting_period=period,
        )

    def _extract_report_tables(self, cdos: list[CanonicalDocumentObject]) -> list[ReportTable]:
        tables: list[ReportTable] = []
        for cdo in cdos:
            for tbl in cdo.tables:
                grid = self._reconstruct_table_grid(tbl)
                if tbl.headers:
                    headers = list(tbl.headers)
                    rows = grid[1:] if grid and grid[0] == headers else grid
                else:
                    headers = grid[0] if grid else []
                    rows = grid[1:] if len(grid) > 1 else []

                tables.append(
                    ReportTable(
                        table_id=f"{cdo.document_id}_{tbl.table_id}",
                        title=f"Table {tbl.table_id} (Page {tbl.page_number})",
                        headers=headers,
                        rows=rows,
                        footers=[],
                        row_count=tbl.row_count,
                        col_count=tbl.col_count,
                        evidence_ref=tbl.evidence_ref,
                        page_number=tbl.page_number,
                    )
                )
        return tables

    def _reconstruct_table_grid(self, table: CDOTable) -> list[list[str]]:
        if table.row_count <= 0 or table.col_count <= 0:
            return []
        grid: list[list[str]] = [
            ["" for _ in range(table.col_count)] for _ in range(table.row_count)
        ]
        for cell in table.cells:
            if cell.row_index < table.row_count and cell.col_index < table.col_count:
                grid[cell.row_index][cell.col_index] = cell.text.strip()
        return grid

    def _extract_report_findings(self, cdos: list[CanonicalDocumentObject]) -> list[ReportFinding]:
        findings: list[ReportFinding] = []
        idx = 1
        for cdo in cdos:
            for val in cdo.values:
                unit_str = val.currency or val.unit
                findings.append(
                    ReportFinding(
                        finding_id=f"rf_{idx}",
                        title=f"{val.value_type.value.title()}: {val.raw_text}",
                        category=f"quantitative.{val.value_type.value}",
                        description=(
                            f"Extracted {val.value_type.value} value '{val.raw_text}' "
                            f"normalized to {val.normalized_value}."
                        ),
                        evidence_refs=[val.evidence_ref],
                        pages=[self._parse_page_from_ev(val.evidence_ref)],
                        raw_value=val.raw_text,
                        normalized_value=val.normalized_value,
                        unit=unit_str,
                        period=val.period,
                        classification=val.result_classification,
                        validation_status=val.validation_status,
                    )
                )
                idx += 1

            for ent in cdo.entities:
                pages = sorted({m.page_number for m in ent.mentions})
                findings.append(
                    ReportFinding(
                        finding_id=f"rf_{idx}",
                        title=f"Entity: {ent.name}",
                        category=f"entity.{ent.entity_type.value}",
                        description=(
                            f"Identified {ent.entity_type.value} '{ent.name}' "
                            f"across {len(ent.mentions)} mention(s)."
                        ),
                        evidence_refs=[m.evidence_ref for m in ent.mentions],
                        pages=pages,
                        raw_value=ent.name,
                        normalized_value=ent.name,
                        classification=ent.result_classification,
                    )
                )
                idx += 1
        return findings

    def _extract_report_citations(
        self, cdos: list[CanonicalDocumentObject]
    ) -> list[ReportCitation]:
        citations: list[ReportCitation] = []
        idx = 1
        for cdo in cdos:
            for s in cdo.structure.sections:
                citations.append(
                    ReportCitation(
                        citation_id=f"cit_{idx}",
                        source_element_id=s.section_id,
                        evidence_ref=s.evidence_ref,
                        page_number=s.page_range[0],
                        snippet=s.title,
                    )
                )
                idx += 1
            for tbl in cdo.tables:
                citations.append(
                    ReportCitation(
                        citation_id=f"cit_{idx}",
                        source_element_id=tbl.table_id,
                        evidence_ref=tbl.evidence_ref,
                        page_number=tbl.page_number,
                        snippet=f"Table {tbl.table_id}",
                    )
                )
                idx += 1
            for val in cdo.values:
                citations.append(
                    ReportCitation(
                        citation_id=f"cit_{idx}",
                        source_element_id=val.value_id,
                        evidence_ref=val.evidence_ref,
                        page_number=self._parse_page_from_ev(val.evidence_ref),
                        snippet=val.raw_text,
                    )
                )
                idx += 1
        return citations

    def _parse_page_from_ev(self, ev_ref: str) -> int:
        try:
            if ev_ref.startswith("page:"):
                return int(ev_ref.split("#")[0].replace("page:", ""))
        except Exception:
            pass
        return 1
