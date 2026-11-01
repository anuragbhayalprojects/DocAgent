"""Unit tests for Export Engine Adapters and Formula Injection Defense (Phase 2D)."""

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.export.base import (
    ExportFormat,
    ExportResult,
    compute_file_sha256,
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
from docagent.reporting.models import GeneratedReport, ReportType


@pytest.fixture
def sample_report() -> GeneratedReport:
    cdo = create_sample_cdo()
    builder = ReportBuilder()
    return builder.build_report(cdo, ReportType.GENERAL_SUMMARY)


@pytest.fixture
def temp_export_dir(tmp_path: Path) -> Generator[Path]:
    # Subpath under workspace data/temporary for workspace containment compliance
    target_dir = Path("data/temporary/unit_export_tests")
    target_dir.mkdir(parents=True, exist_ok=True)
    yield target_dir
    # Cleanup
    import shutil

    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)


def test_formula_injection_defense() -> None:
    # Test formula trigger characters
    assert sanitize_for_spreadsheet("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert sanitize_for_spreadsheet("+12345") == "'+12345"
    assert sanitize_for_spreadsheet("-500") == "-500"  # Remediated: 2D-L01 legitimate negative
    assert sanitize_for_spreadsheet("-2+3") == "'-2+3"  # Arithmetic formula trigger
    assert sanitize_for_spreadsheet(" =1+1") == "' =1+1"  # Remediated: 2D-M01 leading space formula
    assert sanitize_for_spreadsheet("@cmd|' /C calc'!A0") == "'@cmd|' /C calc'!A0"
    assert sanitize_for_spreadsheet("\tTabbedVal") == "'\tTabbedVal"
    assert sanitize_for_spreadsheet("\rReturnVal") == "'\rReturnVal"

    # Safe text and numbers
    assert sanitize_for_spreadsheet("Safe Text") == "Safe Text"
    assert sanitize_for_spreadsheet(42) == 42
    assert sanitize_for_spreadsheet(3.1415) == 3.1415
    assert sanitize_for_spreadsheet(True) is True
    assert sanitize_for_spreadsheet(None) == ""
    assert sanitize_for_spreadsheet("") == ""


def test_json_export_adapter(sample_report: GeneratedReport, temp_export_dir: Path) -> None:
    adapter = JSONExportAdapter()
    out_file = temp_export_dir / "report.json"

    res = adapter.export(sample_report, out_file)

    assert isinstance(res, ExportResult)
    assert res.format == ExportFormat.JSON
    assert out_file.exists()
    assert res.file_size_bytes == out_file.stat().st_size
    assert res.content_hash == compute_file_sha256(out_file)

    # Check JSON validity and round-trip
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["report_id"] == sample_report.report_id
    assert len(data["sections"]) == len(sample_report.sections)


def test_markdown_export_adapter(sample_report: GeneratedReport, temp_export_dir: Path) -> None:
    adapter = MarkdownExportAdapter()
    out_file = temp_export_dir / "report.md"

    res = adapter.export(sample_report, out_file)

    assert res.format == ExportFormat.MARKDOWN
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert f"# {sample_report.title}" in content
    assert "## Table of Contents" in content
    assert "## Tabular Deliverables" in content
    assert "## Consolidated Findings" in content


def test_csv_export_adapter_tables_and_findings(
    sample_report: GeneratedReport, temp_export_dir: Path
) -> None:
    adapter = CSVExportAdapter()

    # 1. Tables export
    out_tbl = temp_export_dir / "tables.csv"
    res_tbl = adapter.export(sample_report, out_tbl)
    assert out_tbl.exists()
    assert res_tbl.file_size_bytes > 0

    # 2. Findings export
    out_fnd = temp_export_dir / "findings.csv"
    res_fnd = adapter.export(sample_report, out_fnd, options={"target": "findings"})
    assert out_fnd.exists()
    assert res_fnd.file_size_bytes > 0
    fnd_content = out_fnd.read_text(encoding="utf-8")
    assert "Finding ID,Category,Title" in fnd_content


def test_xlsx_export_adapter(sample_report: GeneratedReport, temp_export_dir: Path) -> None:
    adapter = XLSXExportAdapter()
    out_file = temp_export_dir / "report.xlsx"

    res = adapter.export(sample_report, out_file)

    assert res.format == ExportFormat.XLSX
    assert out_file.exists()
    assert res.file_size_bytes > 0

    # Verify sheets using openpyxl
    import openpyxl

    wb = openpyxl.load_workbook(out_file)
    sheet_names = wb.sheetnames
    assert "Summary" in sheet_names
    assert "Sections" in sheet_names
    assert "Findings" in sheet_names
    assert "Tables" in sheet_names
    assert "Citations" in sheet_names


def test_docx_export_adapter(sample_report: GeneratedReport, temp_export_dir: Path) -> None:
    adapter = DOCXExportAdapter()
    out_file = temp_export_dir / "report.docx"

    res = adapter.export(sample_report, out_file)

    assert res.format == ExportFormat.DOCX
    assert out_file.exists()
    assert res.file_size_bytes > 0

    # Verify document structure using docx
    import docx

    doc = docx.Document(str(out_file))
    text = " ".join([p.text for p in doc.paragraphs])
    assert sample_report.title in text
    assert len(doc.tables) >= 1


def test_pdf_export_contract(sample_report: GeneratedReport, temp_export_dir: Path) -> None:
    adapter = PDFExportAdapter()
    out_file = temp_export_dir / "report.pdf"

    with pytest.raises(NotImplementedError) as exc_info:
        adapter.export(sample_report, out_file)
    assert "follow-on" in str(exc_info.value).lower()


def test_export_manager_full_pipeline(
    sample_report: GeneratedReport, temp_export_dir: Path
) -> None:
    manager = ExportManager()

    for fmt in [
        ExportFormat.JSON,
        ExportFormat.MARKDOWN,
        ExportFormat.CSV,
        ExportFormat.XLSX,
        ExportFormat.DOCX,
    ]:
        out_path = temp_export_dir / f"test_mgr.{fmt.value}"
        res = manager.export(sample_report, fmt, out_path)
        assert res.output_path == str(out_path.resolve())
        assert res.file_size_bytes > 0


def test_export_outside_workspace_raises(sample_report: GeneratedReport) -> None:
    manager = ExportManager()
    illegal_path = Path("/tmp/illegal_escape_report.json")

    with pytest.raises(PermissionError) as exc_info:
        manager.export(sample_report, ExportFormat.JSON, illegal_path)
    assert "workspace" in str(exc_info.value).lower()
