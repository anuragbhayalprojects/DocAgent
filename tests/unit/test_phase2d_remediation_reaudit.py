"""DocAgent Phase 2D Remediation Independent Technical Re-Audit Test Suite.

Independent re-audit verification suite validating all remediated findings:
- Finding 2D-M01: Neutralization of formula execution triggers (=, +, -, @, \\t, \\r, \\n).
- Finding 2D-L01: Preservation of legitimate negative numbers, Indian grouping, and currencies.
- Finding 2D-M02: Safe atomic export writes, no-clobber concurrency, and symlink handling.
- Finding 2D-L02: Comparison report structural variance boundaries and limitation declarations.
- Finding 2D-L03: ReportValidator deliverable schema/completeness scope boundaries.
- Observation 2D-O01: Multi-span table reconstruction characteristics.
"""

from __future__ import annotations

import concurrent.futures
import csv
from collections.abc import Generator
from pathlib import Path

import openpyxl
import pytest
from tests.unit.test_phase2d_acceptance_audit import create_comprehensive_audit_cdo

from docagent.export.base import (
    ExportFormat,
    ExportOptions,
    atomic_export_write,
    is_strictly_numeric_string,
    sanitize_for_spreadsheet,
)
from docagent.export.csv_adapter import CSVExportAdapter
from docagent.export.manager import ExportManager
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
from docagent.reporting.validator import ReportValidationError, ReportValidator


@pytest.fixture
def reaudit_scratch_dir() -> Generator[Path]:
    """Provide a dedicated clean temporary scratch directory within the workspace."""
    target_dir = Path("data/temporary/reaudit_p2d_scratch")
    target_dir.mkdir(parents=True, exist_ok=True)
    yield target_dir
    import shutil

    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)


def _build_adversarial_audit_report() -> GeneratedReport:
    """Build a report with a rich adversarial payload matrix for export re-audit."""
    return GeneratedReport(
        report_id="rep_reaudit_adv_001",
        report_type=ReportType.FINDINGS_REPORT,
        title="Re-Audit Adversarial Deliverable",
        template_name="findings_report",
        template_version="1.0.0",
        document_ids=["doc_adv_001"],
        source_hashes=["sha256_mock_reaudit_hash"],
        metadata=ReportMetadata(
            title="Re-Audit Adversarial Deliverable",
            author="Independent Security Auditor",
            page_count=2,
            organization="Audit Horizon Labs",
        ),
        sections=[
            ReportSection(
                section_id="exec_summary",
                title="Executive Summary",
                order=1,
                content="Adversarial evaluation content for spreadsheet injection defense.",
                required=True,
            )
        ],
        tables=[
            ReportTable(
                table_id="tbl_adv_001",
                page_number=1,
                title="Formula Attack and Financial Matrix",
                headers=["Description", "Amount", "Injection Probe"],
                rows=[
                    ["DDE Calc Payload", "-1250000", "=cmd|' /C calc'!A0"],
                    ["Leading Space Formula", "-0.25", "   =10+20"],
                    ["Tab Formula", "-12,34,567.89", "\t=SUM(A1:B10)"],
                    ["Return Formula", "($1,234.56)", "\r@SUM(A1:B10)"],
                    ["Newline Negative Calc", "-100.50", "\n-cmd|' /C calc'!A0"],
                    ["Plus Operator Calc", "42", "+cmd|' /C calc'!A0"],
                    ["Indian Accounting Neg", "(₹ 12,34,567.89)", "'+1+2"],
                    ["Negative Percentage", "-12.5%", "'-2+3"],
                    ["Malformed Number Query", "Safe Text", "-1250000; DROP TABLE"],
                ],
                row_count=9,
                col_count=3,
                evidence_ref="ev_tbl_adv_001",
            )
        ],
        findings=[
            ReportFinding(
                finding_id="fnd_adv_001",
                category="financial",
                title="Operating Loss",
                description="Deficit margin",
                raw_value="-12.5%",
                normalized_value="-0.125",
                unit="percentage",
                period="FY25",
                pages=[1],
                evidence_refs=["ev_fnd_adv_001"],
            ),
            ReportFinding(
                finding_id="fnd_adv_002",
                category="adversarial",
                title="=cmd|' /C calc'!A0",
                description="Probe in title and description",
                raw_value="+1+1",
                normalized_value="@SUM(A1:A5)",
                unit="cmd",
                period="FY25",
                pages=[1],
                evidence_refs=["ev_fnd_adv_002"],
            ),
        ],
        citations=[
            ReportCitation(
                citation_id="cit_adv_001",
                source_element_id="elem_adv_001",
                page_number=1,
                evidence_ref="ev_cit_adv_001",
                snippet="Operating margin fell by -12.5% in FY25.",
            )
        ],
        limitations=["Independent re-audit verification deliverable."],
    )


# =============================================================================
# 1. Independent Formula Injection & Strict Numeric Recognition Tests
# =============================================================================


def test_independent_formula_injection_defense_matrix() -> None:
    """Stress-test spreadsheet sanitization against advanced injection vectors (CWE-1236)."""
    # 1. Direct formula triggers must be escaped with single quote
    dangerous_payloads = [
        "=SUM(A1:B10)",
        "=cmd|' /C calc'!A0",
        "+cmd|' /C calc'!A0",
        "-cmd|' /C calc'!A0",
        "@SUM(A1:B10)",
        "=1+1",
        "+1+1",
        "-1+1",
        "@1+1",
        "=-2+3",
        "+-100",
        "--100",
        "-1250000; DROP TABLE",
        "-1250000\n=1+1",
    ]
    for payload in dangerous_payloads:
        sanitized = sanitize_for_spreadsheet(payload)
        assert isinstance(sanitized, str)
        assert sanitized.startswith("'"), f"Failed to sanitize dangerous payload: {payload!r}"

    # 2. Whitespace-prefixed formula triggers must be escaped
    whitespace_prefixed = [
        " =1+1",
        "   =cmd|' /C calc'!A0",
        "  +1+1",
        "   @SUM(A1:B10)",
        "   -cmd|' /C calc'!A0",
        "\t=1+1",
        "\t@calc",
        "\r=1+1",
        "\n=1+1",
        "\r\n=1+1",
    ]
    for payload in whitespace_prefixed:
        sanitized = sanitize_for_spreadsheet(payload)
        assert isinstance(sanitized, str)
        assert sanitized.startswith("'"), f"Failed to sanitize whitespace payload: {payload!r}"


def test_independent_strict_numeric_recognition_matrix() -> None:
    """Verify legitimate negative, Western, Indian, and currency formats are preserved."""
    legitimate_numbers = [
        "-1",
        "-42",
        "-1250000",
        "-0.25",
        "-100.50",
        "-0.00001",
        "-12.5%",
        "-0.5%",
        "-100%",
        "-12,34,567.89",
        "-1,00,000",
        "-9,99,99,999.00",
        "-1,234,567.89",
        "-100,000",
        "-1,000,000.50",
        "-₹ 12,34,567.89",
        "-$1,234.56",
        "-€500",
        "-£250.75",
        "-¥1000",
        "-Rs 50,000",
        "-Rs 1,00,000",
        "-INR 10,000",
        "-USD 500.00",
        "(100.50)",
        "(₹ 12,34,567.89)",
        "($1,234.56)",
        "(12.5%)",
        "(Rs 5,000)",
        "42",
        "100.50",
    ]
    for num_str in legitimate_numbers:
        assert is_strictly_numeric_string(num_str) is True, (
            f"Legitimate number rejected by validator: {num_str!r}"
        )
        sanitized = sanitize_for_spreadsheet(num_str)
        assert sanitized == num_str, f"Legitimate number was mutated: {num_str!r} -> {sanitized!r}"

    # Verify that strings prefixed with '+' are intentionally escaped (legacy formula trigger)
    assert is_strictly_numeric_string("+100") is True
    assert sanitize_for_spreadsheet("+100") == "'+100"
    assert sanitize_for_spreadsheet("+$500") == "'+$500"


def test_reaudit_currency_abbreviation_regex_observation() -> None:
    r"""Document observation on Rs. vs Rs regex word boundary matching.

    In _STRICT_NUMERIC_RE, the subpattern `(?:Rs\.?|INR|USD|EUR|GBP)\b` uses \\b.
    Because '.' is a non-word character, \\b after 'Rs.' followed by whitespace
    does not match, causing 'Rs. 5,000' to be treated as non-numeric string,
    which safely causes '-Rs. 5,000' to be escaped with a single quote.
    Standard 'Rs 5,000' and '₹ 5,000' match \\b correctly and are preserved.
    """
    assert is_strictly_numeric_string("Rs 5,000") is True
    assert is_strictly_numeric_string("-Rs 5,000") is True
    assert sanitize_for_spreadsheet("-Rs 5,000") == "-Rs 5,000"

    # With period, fails word boundary -> treated as unclassified string
    assert is_strictly_numeric_string("Rs. 5,000") is False
    # Safely escaped if starting with '-'
    assert sanitize_for_spreadsheet("-Rs. 5,000") == "'-Rs. 5,000"
    # Unescaped if in parentheses (since '(' is not a formula trigger)
    assert sanitize_for_spreadsheet("(Rs. 5,000)") == "(Rs. 5,000)"

    # Non-string primitives must be returned as primitives
    assert sanitize_for_spreadsheet(-1250000) == -1250000
    assert sanitize_for_spreadsheet(-0.25) == -0.25
    assert sanitize_for_spreadsheet(42) == 42
    assert sanitize_for_spreadsheet(3.14159) == 3.14159
    assert sanitize_for_spreadsheet(True) is True
    assert sanitize_for_spreadsheet(False) is False
    assert sanitize_for_spreadsheet(None) == ""


# =============================================================================
# 2. End-to-End CSV and XLSX Deliverable Inspection
# =============================================================================


def test_reaudit_csv_deliverable_safety(reaudit_scratch_dir: Path) -> None:
    """Reopen and parse generated CSV to confirm neutralization of injection probes."""
    report = _build_adversarial_audit_report()
    adapter = CSVExportAdapter()
    out_csv = reaudit_scratch_dir / "adversarial_output.csv"

    res = adapter.export(report, out_csv, options=ExportOptions(overwrite=False))
    assert res.format == ExportFormat.CSV
    assert out_csv.exists()

    with open(out_csv, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    # Check each row in the CSV
    found_table = False
    for row in rows:
        if not row:
            continue
        # Check table row contents
        if row[0] == "DDE Calc Payload":
            found_table = True
            assert row[1] == "-1250000"  # Number preserved
            assert row[2] == "'=cmd|' /C calc'!A0"  # Formula escaped
        elif row[0] == "Leading Space Formula":
            assert row[1] == "-0.25"
            assert row[2] == "'   =10+20"
        elif row[0] == "Tab Formula":
            assert row[1] == "-12,34,567.89"
            assert row[2] == "'\t=SUM(A1:B10)"
        elif row[0] == "Return Formula":
            assert row[1] == "($1,234.56)"
            assert row[2] == "'\r@SUM(A1:B10)"
        elif row[0] == "Newline Negative Calc":
            assert row[1] == "-100.50"
            assert row[2] == "'\n-cmd|' /C calc'!A0"
        elif row[0] == "Plus Operator Calc":
            assert row[1] == "42"
            assert row[2] == "'+cmd|' /C calc'!A0"
        elif row[0] == "Malformed Number Query":
            assert row[2] == "'-1250000; DROP TABLE"

    assert found_table is True


def test_reaudit_xlsx_deliverable_safety(reaudit_scratch_dir: Path) -> None:
    """Reopen and parse generated XLSX with openpyxl, checking strict cell data types."""
    report = _build_adversarial_audit_report()
    adapter = XLSXExportAdapter()
    out_xlsx = reaudit_scratch_dir / "adversarial_output.xlsx"

    res = adapter.export(report, out_xlsx, options=ExportOptions(overwrite=False))
    assert res.format == ExportFormat.XLSX
    assert out_xlsx.exists()

    wb = openpyxl.load_workbook(out_xlsx)
    expected_sheets = {"Summary", "Sections", "Findings", "Tables", "Citations"}
    assert set(wb.sheetnames) == expected_sheets

    # Invariant: NO cell across ANY worksheet should have formula data_type ('f')
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for row in ws.iter_rows(values_only=False):
            for cell in row:
                err_msg = f"Formula cell in {sheet_name} at {cell.coordinate}: {cell.value}"
                assert cell.data_type != "f", err_msg

    # Inspect Tables worksheet cell typing
    tbl_ws = wb["Tables"]
    numeric_count = 0
    escaped_count = 0
    for row in tbl_ws.iter_rows(values_only=False):
        for cell in row:
            if cell.value in (-1250000, -0.25, -100.5):
                assert cell.data_type == "n"
                numeric_count += 1
            elif cell.value in ("'=cmd|' /C calc'!A0", "'   =10+20", "'+cmd|' /C calc'!A0"):
                assert cell.data_type == "s"
                escaped_count += 1

    assert numeric_count >= 3
    assert escaped_count >= 3


# =============================================================================
# 3. Concurrency Race Conditions, Safe Overwrite & Symlink Handling
# =============================================================================


def test_reaudit_atomic_export_no_clobber_concurrency(reaudit_scratch_dir: Path) -> None:
    """Stress-test atomic_export_write against concurrency races with overwrite=False."""
    target_file = reaudit_scratch_dir / "concurrent_race_target.txt"
    num_threads = 8

    def _attempt_write(thread_id: int) -> tuple[int, bool, str]:
        def _writer(p: Path) -> None:
            p.write_text(f"thread_{thread_id}_content", encoding="utf-8")

        try:
            atomic_export_write(target_file, _writer, overwrite=False)
            return (thread_id, True, "SUCCESS")
        except FileExistsError as e:
            return (thread_id, False, str(e))

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
        futures = [executor.submit(_attempt_write, i) for i in range(num_threads)]
        results = [f.result() for f in futures]

    successes = [r for r in results if r[1] is True]
    failures = [r for r in results if r[1] is False]

    # Exactly one thread must succeed, and all others must receive FileExistsError
    assert len(successes) == 1, f"Expected exactly 1 winner, got: {successes}"
    assert len(failures) == num_threads - 1, f"Expected {num_threads - 1} failures, got: {failures}"
    for _, _, err_msg in failures:
        assert "already exists and overwrite is False" in err_msg

    # Confirm target file integrity matches the successful thread
    winning_thread_id = successes[0][0]
    assert target_file.read_text(encoding="utf-8") == f"thread_{winning_thread_id}_content"

    # Confirm no temporary files leaked
    leak_temps = list(reaudit_scratch_dir.glob("export_atomic_*"))
    assert len(leak_temps) == 0, f"Found leaked temporary files: {leak_temps}"


def test_reaudit_atomic_export_symlink_defense(reaudit_scratch_dir: Path) -> None:
    """Verify atomic_export_write refuses to overwrite pre-existing symlinks."""
    target_symlink = reaudit_scratch_dir / "broken_symlink_target.txt"
    non_existent_target = reaudit_scratch_dir / "does_not_exist_file.txt"

    # Create a broken symlink pointing to non-existent file
    target_symlink.symlink_to(non_existent_target)
    assert target_symlink.is_symlink()
    assert not target_symlink.exists()  # Broken symlink exists=False

    def _writer(p: Path) -> None:
        p.write_text("symlink attack content", encoding="utf-8")

    # With overwrite=False, is_symlink() must trigger FileExistsError
    with pytest.raises(FileExistsError) as exc:
        atomic_export_write(target_symlink, _writer, overwrite=False)
    assert "already exists and overwrite is False" in str(exc.value)

    # Target remains an untouched symlink
    assert target_symlink.is_symlink()


# =============================================================================
# 4. Comparison Report Structural Scope Verification
# =============================================================================


def test_reaudit_comparison_report_structural_scope() -> None:
    """Verify Comparison Report computes structural diffs and disclaims reconciliation."""
    cdo_base = create_comprehensive_audit_cdo()
    # Create second CDO with modified structure
    cdo_variant = cdo_base.model_copy(
        update={
            "document_id": "doc_cmp_variant_002",
            "metadata": cdo_base.metadata.model_copy(
                update={"title": "Comprehensive Audit Testing Filing FY26"}
            ),
            "pages": cdo_base.pages + [cdo_base.pages[0].model_copy(update={"page_number": 2})],
            "tables": cdo_base.tables
            + [cdo_base.tables[0].model_copy(update={"table_id": "tbl_audit_02"})],
        }
    )

    builder = ReportBuilder()
    report = builder.build_report(
        [cdo_base, cdo_variant],
        report_type=ReportType.COMPARISON_REPORT,
        title="FY25 vs FY26 Cross-Filing Comparison",
    )

    # 1. Structural delta presence
    key_diff_sec = next(s for s in report.sections if s.section_id == "key_differences")
    assert "Delta of +1 page(s)" in key_diff_sec.content
    assert "Delta of +1 table(s)" in key_diff_sec.content

    # 2. Strict limitation boundaries
    synthesis_sec = next(s for s in report.sections if s.section_id == "synthesis_and_limitations")
    assert "structural variance" in synthesis_sec.content.lower()
    assert (
        "not equivalent to validated financial or semantic line-item reconciliation"
        in synthesis_sec.content
    )
    assert "deferred to phase 3" in synthesis_sec.content.lower()


# =============================================================================
# 5. ReportValidator Architectural Scope Verification
# =============================================================================


def test_reaudit_report_validator_validation_scope() -> None:
    """Verify ReportValidator checks deliverable integrity and raises on structural defects."""
    validator = ReportValidator()
    report = _build_adversarial_audit_report()

    # Clean report passes validation
    res = validator.validate(report)
    assert res["valid"] is True
    assert res["checks_failed"] == 0

    # Deliverable structural error: invalid section ordering and empty content
    malformed_sections = [
        ReportSection(
            section_id="sec_empty",
            title="Empty Required Section",
            order=1,
            content="",
            required=True,
        ),
        ReportSection.model_construct(
            section_id="sec_zero_order",
            title="Zero Order Section",
            order=0,
            content="Valid text",
            required=False,
        ),
    ]
    corrupted_report = report.model_copy(update={"sections": malformed_sections})

    with pytest.raises(ReportValidationError) as exc:
        validator.validate(corrupted_report, raise_on_error=True)

    err_str = str(exc.value)
    assert "has empty content" in err_str
    assert "invalid order 0" in err_str


# =============================================================================
# 6. Observation 2D-O01: Multi-Span Table Handling
# =============================================================================


def test_reaudit_multi_span_table_rendering(reaudit_scratch_dir: Path) -> None:
    """Verify multi-span table handling behaves gracefully without crashing."""
    cdo = create_comprehensive_audit_cdo()
    builder = ReportBuilder()
    report = builder.build_report(
        [cdo], report_type=ReportType.FINDINGS_REPORT, title="Multi-Span Evaluation"
    )

    manager = ExportManager()
    out_xlsx = reaudit_scratch_dir / "multi_span_test.xlsx"
    res = manager.export(report, ExportFormat.XLSX, out_xlsx, options=ExportOptions(overwrite=True))
    assert res.file_size_bytes > 0
    assert out_xlsx.exists()
