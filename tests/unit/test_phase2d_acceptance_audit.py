"""Independent Technical Acceptance Audit Verification Suite for Phase 2D.

Verifies:
1. CDO information preservation, numerical parsing, and classification preservation.
2. TemplateRegistry and ReportBuilder across all 5 report types.
3. Spreadsheet formula injection defense boundary analysis (CWE-1236 / DDE).
4. Filesystem security: workspace containment, atomic writes, and overwrite behavior.
5. Export format integrity: round-trip inspection of JSON, Markdown, CSV, XLSX, and DOCX.
6. PDF follow-on contract verification.
7. Subprocess isolation and governed tool contracts.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from pathlib import Path

import docx
import openpyxl
import pytest

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
)
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.engine import PolicyEngine
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOEntity,
    CDOFigure,
    CDOPage,
    CDOTable,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentStructure,
    EntityMention,
    ExtractedDate,
    ExtractedValue,
    PeriodInfo,
    ValueType,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionMethod,
    ExtractionStatus,
    FigureType,
    TableCell,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.tools.export_report_tool import ExportReportTool
from docagent.document_intelligence.tools.generate_report_tool import GenerateReportTool
from docagent.document_intelligence.tools.transform_document_tool import TransformDocumentTool
from docagent.document_intelligence.tools.validate_deliverable_tool import (
    ValidateDeliverableTool,
)
from docagent.document_intelligence.transformation.models import TransformationTarget
from docagent.document_intelligence.transformation.transformer import CDOTransformer
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationReport,
    ValidationStatus,
)
from docagent.export.base import (
    ExportFormat,
    atomic_export_write,
    compute_file_sha256,
    sanitize_for_spreadsheet,
)
from docagent.export.manager import ExportManager
from docagent.reporting.builder import ReportBuilder
from docagent.reporting.models import ReportType
from docagent.reporting.templates import TemplateRegistry
from docagent.reporting.validator import ReportValidator
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


def create_comprehensive_audit_cdo() -> CanonicalDocumentObject:
    """Create a rich CDO with Indian comma grouping, negative values, and mixed classifications."""
    bbox = BoundingBox(l=50.0, b=100.0, r=500.0, t=700.0)
    identity = DocumentIdentity(
        document_id="doc_audit_cdo_2d",
        original_filename="audit_comprehensive_sample.pdf",
        content_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        file_size_bytes=1048576,
        detected_format="pdf",
        overall_status=ExtractionStatus.SUCCESS,
    )
    metadata = DocumentMetadata(
        title="Comprehensive Audit Testing Filing FY25",
        document_type="financial.annual_report",
        domain="financial",
        jurisdiction="IN",
        issuing_entity="Audit Horizons Ltd",
        author="Financial Controllers",
        reporting_period=PeriodInfo(fiscal_year="FY25", raw_text="FY2024-2025"),
        relevant_dates=[
            ExtractedDate(
                date_type="filing_date",
                raw_text="31-03-2025",
                iso_date="2025-03-31",
                evidence_ref="page:1#date_0",
            )
        ],
    )
    classification = DocumentClassification(
        primary_label=ClassificationLabel(
            taxonomy_id="financial.annual_report",
            domain="financial",
            document_type="annual_report",
            confidence=0.98,
        )
    )
    page = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        modality=DocumentModality.DIGITAL,
        provenance=ExtractionMethod.NATIVE_PDF,
        evidence_ref="page:1#page_1",
    )

    # Tables with Indian formatting, parentheses negatives, and empty cells
    table_cells = [
        TableCell(
            cell_id="c_0_0", row_index=0, col_index=0, text="Financial Line Item", is_header=True
        ),
        TableCell(cell_id="c_0_1", row_index=0, col_index=1, text="FY25 (INR)", is_header=True),
        TableCell(cell_id="c_0_2", row_index=0, col_index=2, text="FY24 (INR)", is_header=True),
        # Row 1: Indian grouping
        TableCell(cell_id="c_1_0", row_index=1, col_index=0, text="Gross Revenue", is_header=False),
        TableCell(
            cell_id="c_1_1", row_index=1, col_index=1, text="₹ 12,34,567.89", is_header=False
        ),
        TableCell(cell_id="c_1_2", row_index=1, col_index=2, text="10,00,000.00", is_header=False),
        # Row 2: Accounting negative in parentheses
        TableCell(cell_id="c_2_0", row_index=2, col_index=0, text="Net Profit", is_header=False),
        TableCell(cell_id="c_2_1", row_index=2, col_index=1, text="(1,23,456.00)", is_header=False),
        TableCell(cell_id="c_2_2", row_index=2, col_index=2, text="50,000.00", is_header=False),
        # Row 3: Dash / Missing cell
        TableCell(
            cell_id="c_3_0", row_index=3, col_index=0, text="Exceptional Items", is_header=False
        ),
        TableCell(cell_id="c_3_1", row_index=3, col_index=1, text="-", is_header=False),
        TableCell(cell_id="c_3_2", row_index=3, col_index=2, text="", is_header=False),
    ]
    table = CDOTable(
        table_id="tbl_audit_01",
        page_number=1,
        bbox=bbox,
        row_count=4,
        col_count=3,
        headers=["Financial Line Item", "FY25 (INR)", "FY24 (INR)"],
        cells=table_cells,
        evidence_ref="page:1#tbl_audit_01",
    )

    # Figures
    figure = CDOFigure(
        figure_id="fig_audit_01",
        page_number=1,
        figure_type=FigureType.CHART,
        bbox=bbox,
        caption="Revenue Breakdown Chart",
    )

    # Entities with mentions
    entity = CDOEntity(
        entity_id="ent_audit_01",
        name="Audit Horizons Ltd",
        result_classification=ResultClassification.EXTRACTED,
        mentions=[
            EntityMention(
                mention_id="m_1",
                page_number=1,
                bbox=bbox,
                text="Audit Horizons Ltd",
                evidence_ref="page:1#ent_audit_01",
                confidence=0.99,
            )
        ],
    )

    # Values with explicit classifications
    values = [
        ExtractedValue(
            value_id="val_rev_01",
            raw_text="₹ 12,34,567.89",
            normalized_value=1234567.89,
            value_type=ValueType.MONETARY,
            currency="INR",
            evidence_ref="page:1#val_rev_01",
            result_classification=ResultClassification.EXTRACTED,
        ),
        ExtractedValue(
            value_id="val_margin_01",
            raw_text="-10.5%",
            normalized_value=-10.5,
            value_type=ValueType.PERCENTAGE,
            unit="%",
            evidence_ref="page:1#val_margin_01",
            result_classification=ResultClassification.CALCULATED,
        ),
        ExtractedValue(
            value_id="val_inferred_01",
            raw_text="Projected Growth 18%",
            normalized_value=18.0,
            value_type=ValueType.PERCENTAGE,
            unit="%",
            evidence_ref="page:1#val_inferred_01",
            result_classification=ResultClassification.INFERRED,
        ),
    ]

    val_report = ValidationReport(
        overall_status=ValidationStatus.VALID,
        total_checks=10,
        passed_checks=10,
        failed_checks=0,
        warning_checks=0,
        issues=[],
    )

    return CanonicalDocumentObject(
        identity=identity,
        metadata=metadata,
        classification=classification,
        pages=[page],
        structure=DocumentStructure(),
        tables=[table],
        figures=[figure],
        entities=[entity],
        relationships=[],
        values=values,
        validation_report=val_report,
    )


@pytest.fixture
def audit_temp_dir() -> Generator[Path]:
    p = Path("data/temporary/audit_p2d_acceptance_tests")
    p.mkdir(parents=True, exist_ok=True)
    yield p
    import shutil

    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


# =============================================================================
# Audit A: CDO Transformation Verification
# =============================================================================


def test_audit_cdo_transformation_preservation() -> None:
    """Audit A1 & A2: Verify preservation of metadata, result classifications, and provenance."""
    cdo = create_comprehensive_audit_cdo()
    transformer = CDOTransformer()

    # 1. Structured JSON
    res_json = transformer.transform(cdo, TransformationTarget.STRUCTURED_JSON)
    assert res_json.document_id == cdo.document_id
    assert res_json.source_hash == cdo.identity.content_hash
    assert len(res_json.tables) == 1
    assert len(res_json.findings) == 4  # 3 values + 1 entity

    # Verify Result Classification preservation
    classifications = {f.finding_id: f.classification for f in res_json.findings}
    assert ResultClassification.EXTRACTED in classifications.values()
    assert ResultClassification.CALCULATED in classifications.values()
    assert ResultClassification.INFERRED in classifications.values()

    # 2. Normalized Tables
    res_tables = transformer.transform(cdo, TransformationTarget.NORMALIZED_TABLES)
    tbl = res_tables.tables[0]
    assert tbl.headers == ["Financial Line Item", "FY25 (INR)", "FY24 (INR)"]
    assert len(tbl.rows) == 3

    # Audit A3: Numerical parsing verification (Indian grouping and accounting negatives)
    nums = {n["raw"]: n["value"] for n in tbl.numeric_values}
    assert nums["₹ 12,34,567.89"] == 1234567.89
    assert nums["(1,23,456.00)"] == -123456.00
    assert nums["10,00,000.00"] == 1000000.00
    assert nums["50,000.00"] == 50000.00

    # Dash "-" or empty cell "" must NOT be converted to numeric 0.0
    assert "-" not in nums
    assert "" not in nums

    # 3. Evidence Linked Content
    res_ev = transformer.transform(cdo, TransformationTarget.EVIDENCE_LINKED_CONTENT)
    assert len(res_ev.evidence_links) >= 3
    for link in res_ev.evidence_links:
        assert link.page_number >= 1
        assert link.evidence_ref != ""


# =============================================================================
# Audit B: Report Generation and Templates Verification
# =============================================================================


def test_audit_report_templates_and_builder() -> None:
    """Audit B1 & B2: Verify template registry and report generation across all 5 types."""
    cdo = create_comprehensive_audit_cdo()
    registry = TemplateRegistry()
    builder = ReportBuilder(template_registry=registry)

    # Verify external templates loaded
    assert len(registry.list_templates()) >= 5
    for r_type in ReportType:
        tmpl = registry.get_template(r_type)
        assert tmpl.report_type == r_type
        assert len(tmpl.sections) >= 3

        report = builder.build_report(cdo, r_type)
        assert report.report_type == r_type
        assert len(report.sections) >= len(tmpl.sections)
        assert report.validation_summary.get("valid") is True


def test_audit_comparison_report_behavior() -> None:
    """Audit B4: Verify comparison report handling of multi-document comparisons."""
    cdo1 = create_comprehensive_audit_cdo()
    cdo2 = cdo1.model_copy(
        update={
            "identity": cdo1.identity.model_copy(
                update={"document_id": "doc_audit_cdo_2d_cmp", "content_hash": "a" * 64}
            ),
            "metadata": cdo1.metadata.model_copy(
                update={
                    "title": "Comparison Document 2",
                    "reporting_period": PeriodInfo(fiscal_year="FY26"),
                }
            ),
        }
    )

    builder = ReportBuilder()
    report = builder.build_report([cdo1, cdo2], ReportType.COMPARISON_REPORT)

    assert report.report_type == ReportType.COMPARISON_REPORT
    assert len(report.document_ids) == 2
    assert "doc_audit_cdo_2d" in report.document_ids
    assert "doc_audit_cdo_2d_cmp" in report.document_ids

    # Check that structural variance is reported
    sec_map = {s.section_id: s.content for s in report.sections}
    assert "key_differences" in sec_map
    assert "Length Variance" in sec_map["key_differences"]
    assert "Table Count Variance" in sec_map["key_differences"]


def test_audit_report_validator_integrity() -> None:
    """Audit B5: Verify structural vs evidence validation."""
    cdo = create_comprehensive_audit_cdo()
    builder = ReportBuilder()
    report = builder.build_report(cdo, ReportType.GENERAL_SUMMARY)
    validator = ReportValidator()

    # Valid report passes
    res = validator.validate(report)
    assert res["valid"] is True

    # Bad table row count creates warning
    bad_tbl = report.tables[0].model_copy(update={"rows": [["1", "2"]]})  # Expected 3 cols
    bad_report = report.model_copy(update={"tables": [bad_tbl]})
    res_bad = validator.validate(bad_report)
    assert len(res_bad["warnings"]) > 0


# =============================================================================
# Audit C: Export Engine, Spreadsheet Injection & Filesystem Security
# =============================================================================


def test_audit_spreadsheet_formula_injection_boundaries() -> None:
    """Audit C3: Verify formula injection defense and legitimate negative values."""
    # 1. Untrusted strings starting with formula characters (including with leading whitespace)
    assert sanitize_for_spreadsheet("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert sanitize_for_spreadsheet("+1+2") == "'+1+2"
    assert sanitize_for_spreadsheet("-2+3") == "'-2+3"
    assert sanitize_for_spreadsheet("@SUM(A1:B10)") == "'@SUM(A1:B10)"
    assert sanitize_for_spreadsheet("\t=1+1") == "'\t=1+1"
    assert sanitize_for_spreadsheet("\r=1+1") == "'\r=1+1"

    # Remediation 2D-M01: leading whitespace followed by formula character is escaped
    assert sanitize_for_spreadsheet(" =1+1") == "' =1+1"
    assert sanitize_for_spreadsheet("   +1+1") == "'   +1+1"
    assert sanitize_for_spreadsheet(" +CMD...") == "' +CMD..."
    assert sanitize_for_spreadsheet("\r@SUM(A1:B10)") == "'\r@SUM(A1:B10)"
    assert sanitize_for_spreadsheet("\t -2+3") == "'\t -2+3"
    assert sanitize_for_spreadsheet(" =cmd|' /C calc'!A0") == "' =cmd|' /C calc'!A0"
    assert sanitize_for_spreadsheet("-1250000; DROP TABLE") == "'-1250000; DROP TABLE"

    # 2. Legitimate typed numeric data
    assert sanitize_for_spreadsheet(-1250000) == -1250000
    assert sanitize_for_spreadsheet(-0.25) == -0.25
    assert sanitize_for_spreadsheet(100.5) == 100.5
    assert sanitize_for_spreadsheet(0) == 0

    # 3. Remediation 2D-L01: strictly recognized numeric strings preserved without quote escape
    assert sanitize_for_spreadsheet("-1250000") == "-1250000"
    assert sanitize_for_spreadsheet("-0.25") == "-0.25"
    assert sanitize_for_spreadsheet("-100.50") == "-100.50"
    assert sanitize_for_spreadsheet("-12.5%") == "-12.5%"
    assert sanitize_for_spreadsheet("-12,34,567.89") == "-12,34,567.89"
    assert sanitize_for_spreadsheet("-1,234,567.89") == "-1,234,567.89"
    assert sanitize_for_spreadsheet("-₹ 12,34,567.89") == "-₹ 12,34,567.89"
    assert sanitize_for_spreadsheet("-$1,234.56") == "-$1,234.56"
    assert sanitize_for_spreadsheet("(₹ 12,34,567.89)") == "(₹ 12,34,567.89)"
    assert sanitize_for_spreadsheet("(100.50)") == "(100.50)"
    assert sanitize_for_spreadsheet("(12.5%)") == "(12.5%)"
    assert sanitize_for_spreadsheet("") == ""
    assert sanitize_for_spreadsheet(None) == ""


def test_audit_filesystem_overwrite_and_containment(audit_temp_dir: Path) -> None:
    """Audit C4 & C5: Verify workspace containment and document overwrite behavior."""

    def _write_evil(p: Path) -> None:
        p.write_text("evil")

    def _write_v2(p: Path) -> None:
        p.write_text("version 2")

    # 1. Workspace containment enforcement
    illegal_target = Path("/tmp/audit_illegal_file.txt")
    with pytest.raises(PermissionError):
        atomic_export_write(illegal_target, _write_evil)

    # 2. Remediation 2D-M02: Safe overwrite protection
    target_file = audit_temp_dir / "overwrite_test.txt"
    target_file.write_text("version 1", encoding="utf-8")

    # Default overwrite=False must raise FileExistsError
    with pytest.raises(FileExistsError) as exc_info:
        atomic_export_write(target_file, _write_v2)
    assert "already exists and overwrite is False" in str(exc_info.value)
    assert target_file.read_text(encoding="utf-8") == "version 1"

    # Explicit overwrite=False must raise FileExistsError
    with pytest.raises(FileExistsError):
        atomic_export_write(target_file, _write_v2, overwrite=False)

    # Explicit overwrite=True must atomically replace the target
    atomic_export_write(target_file, _write_v2, overwrite=True)
    assert target_file.read_text(encoding="utf-8") == "version 2"

    # Temporary file cleanup on failed write
    def _crashing_writer(p: Path) -> None:
        p.write_text("incomplete data")
        raise RuntimeError("Disk full simulation")

    new_target = audit_temp_dir / "crash_test.txt"
    with pytest.raises(RuntimeError):
        atomic_export_write(new_target, _crashing_writer)
    assert not new_target.exists()
    # Confirm no leftover .tmp files
    tmp_files = list(audit_temp_dir.glob("export_atomic_*"))
    assert len(tmp_files) == 0


def test_audit_export_adapters_round_trip(audit_temp_dir: Path) -> None:
    """Audit C1: Verify all exported deliverable files can be reopened and parsed."""
    cdo = create_comprehensive_audit_cdo()
    builder = ReportBuilder()
    report = builder.build_report(cdo, ReportType.GENERAL_SUMMARY)
    manager = ExportManager()

    # 1. JSON Export
    json_path = audit_temp_dir / "audit_report.json"
    manager.export(report, ExportFormat.JSON, json_path)
    assert json_path.exists()
    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["report_id"] == report.report_id

    # 2. Markdown Export
    md_path = audit_temp_dir / "audit_report.md"
    manager.export(report, ExportFormat.MARKDOWN, md_path)
    assert md_path.exists()
    assert f"# {report.title}" in md_path.read_text(encoding="utf-8")

    # 3. CSV Export
    csv_path = audit_temp_dir / "audit_report.csv"
    manager.export(report, ExportFormat.CSV, csv_path)
    assert csv_path.exists()
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
        assert len(rows) > 0

    # 4. XLSX Export
    xlsx_path = audit_temp_dir / "audit_report.xlsx"
    manager.export(report, ExportFormat.XLSX, xlsx_path)
    assert xlsx_path.exists()
    wb = openpyxl.load_workbook(xlsx_path)
    assert "Summary" in wb.sheetnames
    assert "Sections" in wb.sheetnames
    assert "Tables" in wb.sheetnames
    assert "Findings" in wb.sheetnames
    assert "Citations" in wb.sheetnames

    # 5. DOCX Export
    docx_path = audit_temp_dir / "audit_report.docx"
    manager.export(report, ExportFormat.DOCX, docx_path)
    assert docx_path.exists()
    doc = docx.Document(str(docx_path))
    assert len(doc.paragraphs) > 5

    # 6. PDF Follow-on Adapter Contract (Audit C2)
    pdf_path = audit_temp_dir / "audit_report.pdf"
    with pytest.raises(NotImplementedError) as exc_info:
        manager.export(report, ExportFormat.PDF, pdf_path)
    assert "follow-on" in str(exc_info.value).lower()


# =============================================================================
# Audit D: Governed Tools & Subprocess Isolation Verification
# =============================================================================


def test_audit_governed_tools_subprocess_isolation(audit_temp_dir: Path) -> None:
    """Audit D: Verify tools execute in isolated subprocesses governed by PermissionBroker."""
    cdo = create_comprehensive_audit_cdo()
    cdo_path = audit_temp_dir / "cdo_source.json"
    cdo_path.write_text(
        json.dumps(cdo.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    registry = ToolRegistry()
    registry.load_from_yaml()
    registry.register(TransformDocumentTool())
    registry.register(GenerateReportTool())
    registry.register(ExportReportTool())
    registry.register(ValidateDeliverableTool())

    runner = SubprocessRunner(base_temp_dir=audit_temp_dir / "runner_temp")
    broker = PermissionBroker(
        registry=registry,
        policy_engine=PolicyEngine(),
        approval_manager=ApprovalManager(),
        tool_executor=ToolExecutionEngine(registry=registry, subprocess_runner=runner),
    )

    # 1. Test generate_report tool via broker
    rep_out = audit_temp_dir / "broker_rep.json"
    req_gen = PermissionCheckRequest(
        task_id="audit_t1",
        step_id="step_1",
        tool_id="generate_report",
        parameters={
            "cdo_path": str(cdo_path),
            "report_type": "findings_report",
            "output_path": str(rep_out),
        },
    )
    res_gen = broker.evaluate_and_execute(req_gen)
    assert res_gen.decision == PermissionDecision.ALLOW
    assert res_gen.executed is True
    assert rep_out.exists()

    # 2. Test export_report tool via broker
    docx_out = audit_temp_dir / "broker_rep.docx"
    req_exp = PermissionCheckRequest(
        task_id="audit_t1",
        step_id="step_2",
        tool_id="export_report",
        parameters={
            "report_path": str(rep_out),
            "format": "docx",
            "output_path": str(docx_out),
        },
    )
    res_exp = broker.evaluate_and_execute(req_exp)
    assert res_exp.decision == PermissionDecision.ALLOW
    assert res_exp.executed is True
    assert docx_out.exists()
    assert res_exp.output is not None
    assert compute_file_sha256(docx_out) == res_exp.output.get("content_hash")
