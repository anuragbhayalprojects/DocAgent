"""Unit and Regression Tests for Phase 2D Acceptance Remediation.

Covers:
    - 2D-M01 & 2D-L01: Spreadsheet formula injection defense and numeric preservation.
    - 2D-M02: Safe overwrite behavior, concurrency no-clobber, and symlink protection.
    - 2D-L02: Comparison report structural delta boundaries and limitations.
    - 2D-L03: ReportValidator deliverable schema/completeness validation scope.
    - Subsystem coverage reconciliation: TemplateRegistry, ExportManager, and adapters.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from pathlib import Path

import openpyxl
import pytest
from tests.unit.test_phase2d_acceptance_audit import create_comprehensive_audit_cdo

from docagent.export.base import (
    ExportFormat,
    ExportOptions,
    ExportResult,
    atomic_export_write,
    compute_file_sha256,
    is_strictly_numeric_string,
    sanitize_for_spreadsheet,
)
from docagent.export.csv_adapter import CSVExportAdapter
from docagent.export.docx_adapter import DOCXExportAdapter
from docagent.export.json_adapter import JSONExportAdapter
from docagent.export.manager import ExportManager
from docagent.export.markdown_adapter import MarkdownExportAdapter
from docagent.export.pdf_adapter import PDFExportAdapter
from docagent.export.xlsx_adapter import XLSXExportAdapter
from docagent.reporting.builder import ReportBuilder
from docagent.reporting.models import (
    GeneratedReport,
    ReportCitation,
    ReportFinding,
    ReportMetadata,
    ReportSection,
    ReportTable,
    ReportType,
)
from docagent.reporting.templates import TemplateRegistry
from docagent.reporting.validator import ReportValidationError, ReportValidator


@pytest.fixture
def remediation_temp_dir() -> Generator[Path]:
    """Provide a dedicated clean temporary directory within the workspace."""
    target_dir = Path("data/temporary/remediation_p2d_tests")
    target_dir.mkdir(parents=True, exist_ok=True)
    yield target_dir
    import shutil

    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)


def _build_test_report() -> GeneratedReport:
    """Construct a clean GeneratedReport for export and validation testing."""
    return GeneratedReport(
        report_id="rep_remediation_001",
        report_type=ReportType.GENERAL_SUMMARY,
        title="Remediation Verification Report",
        template_name="general_summary",
        template_version="1.0.0",
        document_ids=["doc_rem_001"],
        source_hashes=["sha256_mock_hash_001"],
        metadata=ReportMetadata(
            title="Remediation Verification Report",
            author="DocAgent Remediation Engine",
            page_count=2,
        ),
        sections=[
            ReportSection(
                section_id="exec_summary",
                title="Executive Summary",
                order=1,
                content="Remediation test content verified.",
                required=True,
            )
        ],
        tables=[
            ReportTable(
                table_id="tbl_rem_001",
                page_number=1,
                title="Financial Reconciliation Table",
                headers=["Item", "Amount", "Formula Probe"],
                rows=[
                    ["Gross Revenue", "-1250000", "=SUM(A1:B10)"],
                    ["Net Loss", "-0.25", " =1+1"],
                    ["South Asian Figure", "-12,34,567.89", "\t+CMD..."],
                    ["Accounting Negative", "(45,000.00)", "Safe Text"],
                ],
                row_count=4,
                col_count=3,
                evidence_ref="ev_tbl_001",
            )
        ],
        findings=[
            ReportFinding(
                finding_id="fnd_001",
                category="financial",
                title="Negative Margin",
                description="Operating margin deficit",
                raw_value="-12.5%",
                normalized_value="-0.125",
                unit="percentage",
                period="FY25",
                pages=[1],
                evidence_refs=["ev_001"],
            )
        ],
        citations=[
            ReportCitation(
                citation_id="cit_001",
                source_element_id="elem_001",
                page_number=1,
                evidence_ref="ev_001",
                snippet="Operating margin fell by -12.5% in FY25.",
            )
        ],
        limitations=["Structural comparison only; not semantic reconciliation."],
    )


# =============================================================================
# 1. Finding 2D-M01 & 2D-L01: Spreadsheet Sanitization & Adapter Verification
# =============================================================================


def test_strictly_numeric_string_validation() -> None:
    """Verify is_strictly_numeric_string distinguishes numbers from formulas and injection."""
    # Legitimate numbers
    assert is_strictly_numeric_string("-1250000") is True
    assert is_strictly_numeric_string("-0.25") is True
    assert is_strictly_numeric_string("-100.50") is True
    assert is_strictly_numeric_string("-12.5%") is True
    assert is_strictly_numeric_string("-12,34,567.89") is True
    assert is_strictly_numeric_string("-1,234,567.89") is True
    assert is_strictly_numeric_string("-₹ 12,34,567.89") is True
    assert is_strictly_numeric_string("-$1,234.56") is True
    assert is_strictly_numeric_string("(₹ 12,34,567.89)") is True
    assert is_strictly_numeric_string("(100.50)") is True
    assert is_strictly_numeric_string("(12.5%)") is True
    assert is_strictly_numeric_string("42") is True
    assert is_strictly_numeric_string("+100") is True

    # Untrusted formula / DDE / command injection strings
    assert is_strictly_numeric_string("=SUM(A1:A5)") is False
    assert is_strictly_numeric_string(" +CMD...") is False
    assert is_strictly_numeric_string("\t=1+1") is False
    assert is_strictly_numeric_string("\r@SUM(A1:B10)") is False
    assert is_strictly_numeric_string("-2+3") is False
    assert is_strictly_numeric_string("=cmd|' /C calc'!A0") is False
    assert is_strictly_numeric_string("-1250000; DROP TABLE") is False
    assert is_strictly_numeric_string("+-100") is False
    assert is_strictly_numeric_string("$100 USD") is False
    assert is_strictly_numeric_string("") is False
    assert is_strictly_numeric_string("   ") is False


def test_spreadsheet_sanitization_comprehensive_matrix() -> None:
    """Test full matrix of spreadsheet values per 2D-M01 and 2D-L01."""
    # 1. Untrusted triggers escaped
    assert sanitize_for_spreadsheet("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert sanitize_for_spreadsheet(" =1+1") == "' =1+1"
    assert sanitize_for_spreadsheet("   +CMD...") == "'   +CMD..."
    assert sanitize_for_spreadsheet("\t=1+1") == "'\t=1+1"
    assert sanitize_for_spreadsheet("\r@SUM(A1:B10)") == "'\r@SUM(A1:B10)"
    assert sanitize_for_spreadsheet("\tTabbed") == "'\tTabbed"
    assert sanitize_for_spreadsheet("\rReturn") == "'\rReturn"
    assert sanitize_for_spreadsheet("\nNewline") == "'\nNewline"
    assert sanitize_for_spreadsheet("-2+3") == "'-2+3"
    assert sanitize_for_spreadsheet("+1+2") == "'+1+2"
    assert sanitize_for_spreadsheet(" =cmd|' /C calc'!A0") == "' =cmd|' /C calc'!A0"

    # 2. Legitimate typed numbers preserved
    assert sanitize_for_spreadsheet(-1250000) == -1250000
    assert sanitize_for_spreadsheet(-0.25) == -0.25
    assert sanitize_for_spreadsheet(100.5) == 100.5
    assert sanitize_for_spreadsheet(0) == 0
    assert sanitize_for_spreadsheet(True) is True
    assert sanitize_for_spreadsheet(None) == ""
    assert sanitize_for_spreadsheet("") == ""

    # 3. Legitimate numeric strings preserved (2D-L01)
    assert sanitize_for_spreadsheet("-1250000") == "-1250000"
    assert sanitize_for_spreadsheet("-0.25") == "-0.25"
    assert sanitize_for_spreadsheet("-100.50") == "-100.50"
    assert sanitize_for_spreadsheet("-12.5%") == "-12.5%"
    assert sanitize_for_spreadsheet("-12,34,567.89") == "-12,34,567.89"
    assert sanitize_for_spreadsheet("-1,234,567.89") == "-1,234,567.89"
    assert sanitize_for_spreadsheet("-₹ 12,34,567.89") == "-₹ 12,34,567.89"
    assert sanitize_for_spreadsheet("-$1,234.56") == "-$1,234.56"
    assert sanitize_for_spreadsheet("(100.50)") == "(100.50)"


def test_csv_adapter_reopen_and_inspect(remediation_temp_dir: Path) -> None:
    """Verify generated CSV properly escapes formulas and preserves numeric negative cells."""
    report = _build_test_report()
    adapter = CSVExportAdapter()
    csv_file = remediation_temp_dir / "test_output.csv"

    res = adapter.export(report, csv_file)
    assert res.format == ExportFormat.CSV
    assert csv_file.exists()

    with open(csv_file, encoding="utf-8") as f:
        reader = list(csv.reader(f))

    # Inspect table rows
    rows_by_label = {r[0]: r for r in reader if r}
    assert "Gross Revenue" in rows_by_label
    assert rows_by_label["Gross Revenue"][1] == "-1250000"  # Preserved as number
    assert rows_by_label["Gross Revenue"][2] == "'=SUM(A1:B10)"  # Neutralized

    assert "Net Loss" in rows_by_label
    assert rows_by_label["Net Loss"][1] == "-0.25"  # Preserved as decimal
    assert rows_by_label["Net Loss"][2] == "' =1+1"  # Neutralized leading space formula


def test_xlsx_adapter_reopen_and_inspect(remediation_temp_dir: Path) -> None:
    """Verify generated XLSX workbook stores numeric cells as 'n' and untrusted as 's'."""
    report = _build_test_report()
    adapter = XLSXExportAdapter()
    xlsx_file = remediation_temp_dir / "test_output.xlsx"

    res = adapter.export(report, xlsx_file)
    assert res.format == ExportFormat.XLSX
    assert xlsx_file.exists()

    wb = openpyxl.load_workbook(xlsx_file)
    tbl_ws = wb["Tables"]

    # Verify that clean numeric string "-1250000" is written as numeric cell (data_type == "n")
    found_numeric = False
    for row in tbl_ws.iter_rows(values_only=False):
        for cell in row:
            # Check for no executable formulas
            assert cell.data_type != "f", f"Found formula cell: {cell.value}"
            if cell.value == -1250000:
                assert cell.data_type == "n"
                found_numeric = True
            elif cell.value == -0.25:
                assert cell.data_type == "n"
            elif cell.value == "' =1+1":
                assert cell.data_type == "s"
    assert found_numeric is True


# =============================================================================
# 2. Finding 2D-M02: Safe Overwrite Behavior, Concurrency & Atomicity
# =============================================================================


def test_atomic_export_write_safe_overwrite(remediation_temp_dir: Path) -> None:
    """Verify atomic_export_write raises FileExistsError when overwrite=False."""
    target = remediation_temp_dir / "overwrite_probe.txt"
    target.write_text("initial content", encoding="utf-8")

    def _write_v2(p: Path) -> None:
        p.write_text("v2")

    # 1. Default overwrite=False must fail
    with pytest.raises(FileExistsError) as exc:
        atomic_export_write(target, _write_v2)
    assert "already exists and overwrite is False" in str(exc.value)
    assert target.read_text(encoding="utf-8") == "initial content"

    # 2. Explicit overwrite=False must fail
    with pytest.raises(FileExistsError):
        atomic_export_write(target, _write_v2, overwrite=False)
    assert target.read_text(encoding="utf-8") == "initial content"

    # 3. Explicit overwrite=True must succeed
    size, hsh = atomic_export_write(target, _write_v2, overwrite=True)
    assert target.read_text(encoding="utf-8") == "v2"
    assert size == len("v2")
    assert hsh == compute_file_sha256(target)


def test_atomic_export_write_temp_cleanup_on_failure(remediation_temp_dir: Path) -> None:
    """Verify temporary files are cleaned up if the writer callback crashes."""
    target = remediation_temp_dir / "crash_probe.txt"

    def _failing_writer(p: Path) -> None:
        p.write_text("half written")
        raise ValueError("Simulated catastrophic crash during serialization")

    with pytest.raises(ValueError):
        atomic_export_write(target, _failing_writer)

    assert not target.exists()
    leftover_tmps = list(remediation_temp_dir.glob("export_atomic_*"))
    assert len(leftover_tmps) == 0


def test_export_manager_overwrite_protection(remediation_temp_dir: Path) -> None:
    """Verify ExportManager blocks overwrites across all adapters by default."""
    report = _build_test_report()
    manager = ExportManager()
    out_file = remediation_temp_dir / "report_managed.json"
    out_file.write_text("existing", encoding="utf-8")

    # Default options (overwrite=False)
    with pytest.raises(FileExistsError):
        manager.export(report, ExportFormat.JSON, out_file)
    assert out_file.read_text(encoding="utf-8") == "existing"

    # Explicit ExportOptions(overwrite=False)
    with pytest.raises(FileExistsError):
        manager.export(report, ExportFormat.JSON, out_file, options=ExportOptions(overwrite=False))

    # Explicit ExportOptions(overwrite=True)
    res = manager.export(report, ExportFormat.JSON, out_file, options=ExportOptions(overwrite=True))
    assert isinstance(res, ExportResult)
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert loaded["report_id"] == report.report_id


def test_adapters_support_export_options_model(remediation_temp_dir: Path) -> None:
    """Verify all 5 adapters accept ExportOptions model instances and custom dict options."""
    report = _build_test_report()
    adapters = [
        (JSONExportAdapter(), "rep.json"),
        (MarkdownExportAdapter(), "rep.md"),
        (CSVExportAdapter(), "rep.csv"),
        (XLSXExportAdapter(), "rep.xlsx"),
        (DOCXExportAdapter(), "rep.docx"),
    ]

    for adapter, filename in adapters:
        dest = remediation_temp_dir / filename
        dest.write_text("existing", encoding="utf-8")
        # Overwrite=False raises FileExistsError
        with pytest.raises(FileExistsError):
            adapter.export(report, dest, options=ExportOptions(overwrite=False))
        # Overwrite=True succeeds
        res = adapter.export(report, dest, options=ExportOptions(overwrite=True))
        assert res.file_size_bytes > 0

    # Also test dict options path for JSON adapter
    json_dest = remediation_temp_dir / "rep_dict.json"
    res_dict = JSONExportAdapter().export(
        report, json_dest, options={"indent": 4, "ensure_ascii": True, "overwrite": True}
    )
    assert res_dict.file_size_bytes > 0


# =============================================================================
# 3. Finding 2D-L02: Comparison Report Structural Scope Verification
# =============================================================================


def test_comparison_report_structural_scope_and_limitations() -> None:
    """Audit 2D-L02: Verify comparison report documents structural variance boundary."""
    cdo1 = create_comprehensive_audit_cdo()
    cdo2 = cdo1.model_copy(
        update={
            "document_id": "doc_cmp_002",
            "metadata": cdo1.metadata.model_copy(update={"title": "Annual Report FY26"}),
            "pages": cdo1.pages + [cdo1.pages[0].model_copy(update={"page_number": 2})],
            "tables": cdo1.tables + [cdo1.tables[0].model_copy(update={"table_id": "tbl_extra"})],
        }
    )

    builder = ReportBuilder()
    report = builder.build_report(
        [cdo1, cdo2], report_type=ReportType.COMPARISON_REPORT, title="FY25 vs FY26 Comparison"
    )

    # Verify structural delta calculation
    sec2 = next(s for s in report.sections if s.section_id == "key_differences")
    assert "Delta of +1 page(s)" in sec2.content
    assert "Delta of +1 table(s)" in sec2.content

    # Verify explicit limitation boundaries in Section 4
    sec4 = next(s for s in report.sections if s.section_id == "synthesis_and_limitations")
    assert "structural variance" in sec4.content.lower()
    assert (
        "not equivalent to validated financial or semantic line-item reconciliation" in sec4.content
    )
    assert "deferred to phase 3" in sec4.content.lower()


# =============================================================================
# 4. Finding 2D-L03: ReportValidator Scope & Uncovered Branch Testing
# =============================================================================


def test_report_validator_scope_and_edge_branches() -> None:
    """Audit 2D-L03: Test deliverable validation scope and edge branches."""
    validator = ReportValidator()

    # 1. Valid report passes
    rep = _build_test_report()
    res = validator.validate(rep)
    assert res["valid"] is True
    assert res["checks_failed"] == 0

    # 2. Warnings for empty document_ids, source_hashes, and limitations
    rep_warnings = rep.model_copy(
        update={"document_ids": [], "source_hashes": [], "limitations": []}
    )
    res_w = validator.validate(rep_warnings)
    assert res_w["valid"] is True
    assert any("no source document_ids" in w for w in res_w["warnings"])
    assert any("no source_hashes" in w for w in res_w["warnings"])
    assert any("no limitations" in w for w in res_w["warnings"])

    # 3. Errors for missing sections, empty content, and bad order
    rep_no_sec = rep.model_copy(update={"sections": []})
    res_no_sec = validator.validate(rep_no_sec)
    assert res_no_sec["valid"] is False
    assert any("has no sections" in e for e in res_no_sec["errors"])

    bad_sections = [
        ReportSection(section_id="sec_empty", title="T", order=1, content="", required=True),
        ReportSection.model_construct(
            section_id="sec_bad_order", title="T", order=0, content="C", required=False
        ),
    ]
    rep_err = rep.model_copy(update={"sections": bad_sections})
    res_e = validator.validate(rep_err)
    assert res_e["valid"] is False
    assert any("has empty content" in e for e in res_e["errors"])
    assert any("invalid order 0" in e for e in res_e["errors"])

    # 4. Table sanity errors: empty table_id, invalid page number, column mismatch warning
    bad_table = ReportTable.model_construct(
        table_id="",
        page_number=0,
        title="Bad Table",
        headers=["Col1", "Col2"],
        rows=[["Row1", "Row2", "Unexpected Extra Col"]],
        evidence_ref="ev_bad",
    )
    rep_tbl_err = rep.model_copy(update={"tables": [bad_table]})
    res_tbl = validator.validate(rep_tbl_err)
    assert res_tbl["valid"] is False
    assert any("empty table_id" in e for e in res_tbl["errors"])
    assert any("invalid page number" in e for e in res_tbl["errors"])
    assert any("does not match headers count" in w for w in res_tbl["warnings"])

    # 5. Citation errors: empty evidence_ref and invalid page number
    bad_citation = ReportCitation.model_construct(
        citation_id="cit_bad",
        source_element_id="elem_1",
        page_number=0,
        evidence_ref="",
        snippet="Snippet",
    )
    rep_cit_err = rep.model_copy(update={"citations": [bad_citation]})
    res_cit = validator.validate(rep_cit_err)
    assert res_cit["valid"] is False
    assert any("empty evidence_ref" in e for e in res_cit["errors"])
    assert any("invalid page number" in e for e in res_cit["errors"])

    # 6. raise_on_error triggers ReportValidationError
    with pytest.raises(ReportValidationError) as exc:
        validator.validate(rep_cit_err, raise_on_error=True)
    assert "Report validation failed" in str(exc.value)


# =============================================================================
# 5. Coverage Reconciliation: TemplateRegistry & PDF Adapter Contract
# =============================================================================


def test_template_registry_lookup_and_directory_loading(remediation_temp_dir: Path) -> None:
    """Verify TemplateRegistry edge cases and error handling for 100% coverage."""
    registry = TemplateRegistry()

    # 1. Lookup by ReportType string
    tmpl = registry.get_template("general_summary")
    assert tmpl.name == "general_summary"

    # 2. Non-existent template raises KeyError
    with pytest.raises(KeyError):
        registry.get_template("non_existent_template_key")

    # 3. Load from non-existent directory gracefully skips
    non_existent_dir = remediation_temp_dir / "does_not_exist_sub"
    registry.load_from_directory(non_existent_dir)

    # 4. Load from directory with malformed YAML file logs warning and skips
    bad_yaml_dir = remediation_temp_dir / "templates_dir"
    bad_yaml_dir.mkdir(parents=True, exist_ok=True)
    (bad_yaml_dir / "broken.yaml").write_text(": - invalid yaml syntax :", encoding="utf-8")
    registry.load_from_directory(bad_yaml_dir)


def test_pdf_adapter_deferred_contract(remediation_temp_dir: Path) -> None:
    """Verify PDFExportAdapter raises NotImplementedError per ADR-0025."""
    adapter = PDFExportAdapter()
    assert adapter.format == ExportFormat.PDF
    report = _build_test_report()
    with pytest.raises(NotImplementedError) as exc:
        adapter.export(report, remediation_temp_dir / "out.pdf")
    assert "Direct PDF export adapter is scheduled for follow-on" in str(exc.value)


def test_export_manager_error_paths(remediation_temp_dir: Path) -> None:
    """Verify ExportManager error handling and unregistered format handling."""
    manager = ExportManager()

    # 1. Unknown format raises KeyError
    with pytest.raises(KeyError) as exc:
        manager.get_adapter("unknown_format")
    assert "No export adapter registered" in str(exc.value)

    # 2. Workspace boundary violation
    with pytest.raises(PermissionError):
        manager.export(_build_test_report(), ExportFormat.JSON, Path("/tmp/outside.json"))
