"""Report Deliverable Validator for DocAgent (Phase 2D).

Validates generated report deliverables against template specifications,
structural integrity rules, citation field presence, and tabular constraints.

Validation Scope & Boundaries:
    ReportValidator operates on GeneratedReport deliverable artifacts and evaluates:
    1. Report structure validation (sections present, ordering >= 1, required content).
    2. Report schema validation (field types, IDs, mandatory metadata).
    3. Content completeness validation (non-empty required section text, tabular alignments).
    4. Evidence-reference field validation (presence and syntax of citation reference strings).

    Explicit Boundaries (Excluded / Deferred):
    5. Source-CDO repository grounding: Checking whether cited element IDs exist in the
       underlying source CDO is validated during CDO construction and Agent Core retrieval;
       ReportValidator operates standalone on deliverable models without a database handle.
    6. Semantic correctness: Verifying factual or accounting validity of claims is deferred
       to Phase 3 analytical verification skills.
"""

from __future__ import annotations

import logging
from typing import Any

from docagent.reporting.models import GeneratedReport
from docagent.reporting.templates import ReportTemplate

logger = logging.getLogger(__name__)


class ReportValidationError(Exception):
    """Raised when a generated report violates deliverable integrity constraints."""


class ReportValidator:
    """Validates GeneratedReport deliverable instances prior to export."""

    def __init__(self) -> None:
        pass

    def validate(
        self,
        report: GeneratedReport,
        template: ReportTemplate | None = None,
        raise_on_error: bool = False,
    ) -> dict[str, Any]:
        """Validate deliverable structure, schema completeness, and citation field presence.

        Verifies deliverable structural completeness and evidence reference field formatting.
        Does NOT query external CDO databases for factual grounding or semantic truth.
        """
        errors: list[str] = []
        warnings: list[str] = []
        checks_passed = 0
        checks_failed = 0

        # 1. Identity & Metadata Check
        if not report.report_id or not report.report_id.strip():
            errors.append("Report report_id is missing or empty")
            checks_failed += 1
        else:
            checks_passed += 1

        if not report.title or not report.title.strip():
            errors.append("Report title is missing or empty")
            checks_failed += 1
        else:
            checks_passed += 1

        if not report.document_ids:
            warnings.append("Report has no source document_ids listed")
        else:
            checks_passed += 1

        if not report.source_hashes:
            warnings.append("Report has no source_hashes listed")
        else:
            checks_passed += 1

        # 2. Section Checks
        if not report.sections:
            errors.append("Report has no sections")
            checks_failed += 1
        else:
            checks_passed += 1

        section_ids = {s.section_id for s in report.sections}

        # Template Required Sections Check
        if template:
            for sec_spec in template.sections:
                if sec_spec.required and sec_spec.id not in section_ids:
                    errors.append(
                        f"Required section '{sec_spec.id}' ('{sec_spec.title}') missing from report"
                    )
                    checks_failed += 1
                elif sec_spec.id in section_ids:
                    checks_passed += 1

        for sec in report.sections:
            if not sec.content or not sec.content.strip():
                if sec.required:
                    errors.append(f"Required section '{sec.section_id}' has empty content")
                    checks_failed += 1
                else:
                    warnings.append(f"Optional section '{sec.section_id}' has empty content")
            else:
                checks_passed += 1

            if sec.order < 1:
                errors.append(
                    f"Section '{sec.section_id}' has invalid order {sec.order} (must be >= 1)"
                )
                checks_failed += 1
            else:
                checks_passed += 1

        # 3. Tabular Sanity Check
        for tbl in report.tables:
            if not tbl.table_id:
                errors.append("A table has an empty table_id")
                checks_failed += 1
            else:
                checks_passed += 1

            if tbl.page_number < 1:
                errors.append(f"Table '{tbl.table_id}' has invalid page number {tbl.page_number}")
                checks_failed += 1
            else:
                checks_passed += 1

            # Validate column alignment if headers exist
            if tbl.headers:
                col_len = len(tbl.headers)
                for r_idx, row in enumerate(tbl.rows):
                    if len(row) != col_len:
                        warnings.append(
                            f"Table '{tbl.table_id}' row {r_idx} column count ({len(row)}) "
                            f"does not match headers count ({col_len})"
                        )

        # 4. Evidence-Reference Field Validation (Field Presence & Page Number Checks)
        for cit in report.citations:
            if not cit.evidence_ref or not cit.evidence_ref.strip():
                errors.append(f"Citation '{cit.citation_id}' has empty evidence_ref")
                checks_failed += 1
            else:
                checks_passed += 1

            if cit.page_number < 1:
                errors.append(
                    f"Citation '{cit.citation_id}' has invalid page number {cit.page_number}"
                )
                checks_failed += 1
            else:
                checks_passed += 1

        # 5. Limitations Check
        if not report.limitations:
            warnings.append("Report specifies no limitations or boundaries")
        else:
            checks_passed += 1

        valid = len(errors) == 0
        summary = {
            "valid": valid,
            "errors": errors,
            "warnings": warnings,
            "checks_passed": checks_passed,
            "checks_failed": checks_failed,
        }

        if not valid and raise_on_error:
            raise ReportValidationError(
                f"Report validation failed with {len(errors)} error(s): {'; '.join(errors)}"
            )

        return summary
