"""Layered Verification and Validation Engine for DocAgent (Phase 2C).

Implements deterministic verification checks across source grounding, extraction
consistency, semantic typing, mathematical validity, and relational entity integrity.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docagent.document_intelligence.canonical_document.models import (
        CanonicalDocumentObject,
    )

from docagent.document_intelligence.validation.models import (
    ValidationIssue,
    ValidationLayer,
    ValidationReport,
    ValidationSeverity,
    ValidationStatus,
)

logger = logging.getLogger(__name__)

EVIDENCE_REF_PATTERN = re.compile(r"^page:(\d+)(?:#.*)?$")


class LayeredDocumentValidator:
    """Executes multi-layered deterministic validation on a Canonical Document Object."""

    def __init__(self) -> None:
        pass

    def validate(self, cdo: CanonicalDocumentObject) -> ValidationReport:
        """Run all validation layers and compile a comprehensive ValidationReport."""
        issues: list[ValidationIssue] = []
        total_checks = 0
        passed_checks = 0

        # Layer 1: Source Grounding
        g_issues, g_tot, g_pass = self._validate_source_grounding(cdo)
        issues.extend(g_issues)
        total_checks += g_tot
        passed_checks += g_pass

        # Layer 2: Extraction Integrity
        e_issues, e_tot, e_pass = self._validate_extraction(cdo)
        issues.extend(e_issues)
        total_checks += e_tot
        passed_checks += e_pass

        # Layer 3: Semantic and Type Consistency
        s_issues, s_tot, s_pass = self._validate_semantic_types(cdo)
        issues.extend(s_issues)
        total_checks += s_tot
        passed_checks += s_pass

        # Layer 4: Mathematical and Structural Consistency
        m_issues, m_tot, m_pass = self._validate_mathematical(cdo)
        issues.extend(m_issues)
        total_checks += m_tot
        passed_checks += m_pass

        # Layer 5: Relational Integrity
        r_issues, r_tot, r_pass = self._validate_relationships(cdo)
        issues.extend(r_issues)
        total_checks += r_tot
        passed_checks += r_pass

        # Compute overall status
        failed_count = sum(1 for i in issues if i.severity == ValidationSeverity.ERROR)
        warning_count = sum(1 for i in issues if i.severity == ValidationSeverity.WARNING)

        if failed_count > 0:
            status = ValidationStatus.INVALID
        elif warning_count > 0:
            status = ValidationStatus.WARNING
        else:
            status = ValidationStatus.VALID

        return ValidationReport(
            overall_status=status,
            total_checks=total_checks,
            passed_checks=passed_checks,
            failed_checks=failed_count,
            warning_checks=warning_count,
            issues=issues,
            validated_at=datetime.now(UTC),
        )

    def _validate_source_grounding(
        self, cdo: CanonicalDocumentObject
    ) -> tuple[list[ValidationIssue], int, int]:
        """Verify that coordinates and evidence references are valid and exist in document pages."""
        issues: list[ValidationIssue] = []
        checks = 0
        passed = 0

        valid_pages = {p.page_number for p in cdo.pages}

        # Check entity mentions
        for entity in cdo.entities:
            for mention in entity.mentions:
                checks += 1
                if mention.page_number not in valid_pages:
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.SOURCE_GROUNDING,
                            severity=ValidationSeverity.ERROR,
                            code="ERR_PAGE_OUT_OF_BOUNDS",
                            message=(
                                f"Entity '{entity.name}' mention references "
                                f"non-existent page {mention.page_number}"
                            ),
                            evidence_ref=mention.evidence_ref,
                            field_name=entity.entity_id,
                        )
                    )
                else:
                    passed += 1

                # Check bounding box validity
                checks += 1
                if mention.bbox.r < mention.bbox.l or mention.bbox.t < mention.bbox.b:
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.SOURCE_GROUNDING,
                            severity=ValidationSeverity.ERROR,
                            code="ERR_INVERTED_COORDINATES",
                            message=(
                                f"Entity mention '{mention.text}' has inverted "
                                f"bounding box coordinates"
                            ),
                            evidence_ref=mention.evidence_ref,
                            field_name=mention.mention_id,
                        )
                    )
                else:
                    passed += 1

        # Check tables coordinates
        for table in cdo.tables:
            checks += 1
            if table.bbox.r < table.bbox.l or table.bbox.t < table.bbox.b:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.SOURCE_GROUNDING,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVERTED_COORDINATES",
                        message=f"Table '{table.table_id}' has inverted bounding box coordinates",
                        evidence_ref=table.evidence_ref,
                        field_name=table.table_id,
                    )
                )
            else:
                passed += 1

        # Check figures coordinates
        for figure in cdo.figures:
            checks += 1
            if figure.bbox.r < figure.bbox.l or figure.bbox.t < figure.bbox.b:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.SOURCE_GROUNDING,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVERTED_COORDINATES",
                        message=(
                            f"Figure '{figure.figure_id}' has inverted bounding box coordinates"
                        ),
                        evidence_ref=f"page:{figure.page_number}#{figure.figure_id}",
                        field_name=figure.figure_id,
                    )
                )
            else:
                passed += 1

        # Check headings coordinates
        for heading in cdo.structure.headings:
            checks += 1
            if heading.bbox.r < heading.bbox.l or heading.bbox.t < heading.bbox.b:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.SOURCE_GROUNDING,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVERTED_COORDINATES",
                        message=(
                            f"Heading '{heading.heading_id}' has inverted bounding box coordinates"
                        ),
                        evidence_ref=heading.evidence_ref,
                        field_name=heading.heading_id,
                    )
                )
            else:
                passed += 1

        # Check sections page ranges
        for sec in cdo.structure.sections:
            checks += 1
            start_p, end_p = sec.page_range
            if start_p > end_p or start_p < 1 or (valid_pages and end_p not in valid_pages):
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.SOURCE_GROUNDING,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVALID_SECTION_PAGE_RANGE",
                        message=(
                            f"Section '{sec.section_id}' has invalid "
                            f"page range ({start_p}, {end_p})"
                        ),
                        evidence_ref=sec.evidence_ref,
                        field_name=sec.section_id,
                    )
                )
            else:
                passed += 1

        # Check extracted values evidence refs
        for val in cdo.values:
            checks += 1
            m = EVIDENCE_REF_PATTERN.match(val.evidence_ref)
            if not m or int(m.group(1)) not in valid_pages:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.SOURCE_GROUNDING,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVALID_EVIDENCE_REF",
                        message=(
                            f"Value '{val.raw_text}' has invalid or ungrounded "
                            f"evidence ref '{val.evidence_ref}'"
                        ),
                        evidence_ref=val.evidence_ref,
                        field_name=val.value_id,
                    )
                )
            else:
                passed += 1

        return issues, checks, passed

    def _validate_extraction(
        self, cdo: CanonicalDocumentObject
    ) -> tuple[list[ValidationIssue], int, int]:
        """Verify extraction geometry and confidence scores."""
        issues: list[ValidationIssue] = []
        checks = 0
        passed = 0

        # Check pages
        for page in cdo.pages:
            checks += 1
            if page.width_pts <= 0 or page.height_pts <= 0:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.EXTRACTION,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_INVALID_PAGE_DIMENSIONS",
                        message=(
                            f"Page {page.page_number} has non-positive dimensions "
                            f"({page.width_pts}x{page.height_pts})"
                        ),
                        evidence_ref=page.evidence_ref,
                        field_name=f"page_{page.page_number}",
                    )
                )
            else:
                passed += 1

        # Check tables
        for table in cdo.tables:
            checks += 1
            if table.row_count > 0 and table.col_count > 0:
                expected_max_cells = table.row_count * table.col_count
                if len(table.cells) > expected_max_cells:
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.EXTRACTION,
                            severity=ValidationSeverity.WARNING,
                            code="WARN_TABLE_CELL_OVERFLOW",
                            message=(
                                f"Table {table.table_id} cell count ({len(table.cells)}) "
                                f"exceeds grid size ({expected_max_cells})"
                            ),
                            evidence_ref=table.evidence_ref,
                            field_name=table.table_id,
                        )
                    )
                else:
                    passed += 1
            else:
                passed += 1

        return issues, checks, passed

    def _validate_semantic_types(
        self, cdo: CanonicalDocumentObject
    ) -> tuple[list[ValidationIssue], int, int]:
        """Verify semantic formats for dates, currencies, and percentages."""
        issues: list[ValidationIssue] = []
        checks = 0
        passed = 0

        iso_date_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}$")

        for val in cdo.values:
            if val.value_type == "date" and val.normalized_value:
                checks += 1
                if not iso_date_pattern.match(str(val.normalized_value)):
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.SEMANTIC_TYPE,
                            severity=ValidationSeverity.WARNING,
                            code="WARN_NON_ISO_DATE",
                            message=(
                                f"Date value '{val.raw_text}' normalized to "
                                f"non-ISO format: '{val.normalized_value}'"
                            ),
                            evidence_ref=val.evidence_ref,
                            field_name=val.value_id,
                        )
                    )
                else:
                    passed += 1

            if val.value_type == "percentage" and isinstance(val.normalized_value, (int, float)):
                checks += 1
                if val.normalized_value < -100.0 or val.normalized_value > 1000.0:
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.SEMANTIC_TYPE,
                            severity=ValidationSeverity.WARNING,
                            code="WARN_UNUSUAL_PERCENTAGE",
                            message=(
                                f"Percentage value '{val.raw_text}' ({val.normalized_value}%) "
                                "is outside typical expected bounds"
                            ),
                            evidence_ref=val.evidence_ref,
                            field_name=val.value_id,
                        )
                    )
                else:
                    passed += 1

        return issues, checks, passed

    def _validate_mathematical(
        self, cdo: CanonicalDocumentObject
    ) -> tuple[list[ValidationIssue], int, int]:
        """Layer 4: Verify internal structural mathematical consistency and grid index bounds.

        Validates that all extracted table cells strictly conform to declared matrix dimensions.
        Note: High-level cross-table arithmetic formula reconciliation is deferred to Phase 3
        analytical domain skills.
        """
        issues: list[ValidationIssue] = []
        checks = 0
        passed = 0

        # Validate table row/col indices are within table bounds
        for table in cdo.tables:
            for cell in table.cells:
                checks += 1
                if cell.row_index >= table.row_count or cell.col_index >= table.col_count:
                    issues.append(
                        ValidationIssue(
                            layer=ValidationLayer.MATHEMATICAL,
                            severity=ValidationSeverity.ERROR,
                            code="ERR_CELL_COORDINATES_OUT_OF_BOUNDS",
                            message=(
                                f"Cell ({cell.row_index}, {cell.col_index}) exceeds "
                                f"table grid bounds ({table.row_count}x{table.col_count})"
                            ),
                            evidence_ref=table.evidence_ref,
                            field_name=cell.cell_id,
                        )
                    )
                else:
                    passed += 1

        return issues, checks, passed

    def _validate_relationships(
        self, cdo: CanonicalDocumentObject
    ) -> tuple[list[ValidationIssue], int, int]:
        """Layer 5: Verify referential integrity of entity links within the canonical document.

        Validates that explicit relationships connect registered entities without baseless links.
        Note: Multi-document cross-corpus reconciliation is deferred to Phase 3 skills.
        """
        issues: list[ValidationIssue] = []
        checks = 0
        passed = 0

        entity_ids = {e.entity_id for e in cdo.entities}

        for rel in cdo.relationships:
            checks += 1
            if rel.source_entity_id not in entity_ids:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.CROSS_DOCUMENT,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_RELATION_MISSING_SOURCE",
                        message=(
                            f"Relationship {rel.relationship_id} references "
                            f"missing source entity ID '{rel.source_entity_id}'"
                        ),
                        evidence_ref=rel.evidence_ref,
                        field_name=rel.relationship_id,
                    )
                )
            elif rel.target_entity_id not in entity_ids:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.CROSS_DOCUMENT,
                        severity=ValidationSeverity.ERROR,
                        code="ERR_RELATION_MISSING_TARGET",
                        message=(
                            f"Relationship {rel.relationship_id} references "
                            f"missing target entity ID '{rel.target_entity_id}'"
                        ),
                        evidence_ref=rel.evidence_ref,
                        field_name=rel.relationship_id,
                    )
                )
            elif rel.source_entity_id == rel.target_entity_id:
                issues.append(
                    ValidationIssue(
                        layer=ValidationLayer.CROSS_DOCUMENT,
                        severity=ValidationSeverity.WARNING,
                        code="WARN_SELF_REFERENTIAL_RELATION",
                        message=(
                            f"Relationship {rel.relationship_id} connects entity "
                            f"'{rel.source_entity_id}' to itself"
                        ),
                        evidence_ref=rel.evidence_ref,
                        field_name=rel.relationship_id,
                    )
                )
            else:
                passed += 1

        return issues, checks, passed
