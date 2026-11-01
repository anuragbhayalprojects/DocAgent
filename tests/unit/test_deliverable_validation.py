"""Unit tests for Deliverable Validation and Pre/Post-Export Verification (Phase 2D)."""

from collections.abc import Generator
from pathlib import Path

import pytest
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.document_intelligence.tools.validate_deliverable_tool import (
    ValidateDeliverableTool,
)
from docagent.reporting.builder import ReportBuilder
from docagent.reporting.models import GeneratedReport, ReportCitation, ReportType
from docagent.reporting.templates import TemplateRegistry
from docagent.reporting.validator import ReportValidationError, ReportValidator


@pytest.fixture
def sample_report() -> GeneratedReport:
    cdo = create_sample_cdo()
    builder = ReportBuilder()
    return builder.build_report(cdo, ReportType.GENERAL_SUMMARY)


@pytest.fixture
def temp_val_dir() -> Generator[Path]:
    target_dir = Path("data/temporary/unit_val_tests")
    target_dir.mkdir(parents=True, exist_ok=True)
    yield target_dir
    import shutil

    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)


def test_validator_clean_report_passes(sample_report: GeneratedReport) -> None:
    validator = ReportValidator()
    registry = TemplateRegistry()
    template = registry.get_template(sample_report.report_type)

    res = validator.validate(sample_report, template=template)
    assert res["valid"] is True
    assert len(res["errors"]) == 0
    assert res["checks_passed"] > 5


def test_validator_missing_required_section_fails(sample_report: GeneratedReport) -> None:
    validator = ReportValidator()
    registry = TemplateRegistry()
    template = registry.get_template(sample_report.report_type)

    # Drop executive_summary section
    filtered_sections = [s for s in sample_report.sections if s.section_id != "executive_summary"]
    bad_report = sample_report.model_copy(update={"sections": filtered_sections})

    res = validator.validate(bad_report, template=template)
    assert res["valid"] is False
    assert any("executive_summary" in err for err in res["errors"])

    with pytest.raises(ReportValidationError):
        validator.validate(bad_report, template=template, raise_on_error=True)


def test_validator_empty_citation_evidence_fails(sample_report: GeneratedReport) -> None:
    validator = ReportValidator()
    bad_citations = [
        ReportCitation(
            citation_id="cit_bad",
            source_element_id="el_1",
            evidence_ref="",  # Empty evidence ref
            page_number=1,
        )
    ]
    bad_report = sample_report.model_copy(update={"citations": bad_citations})

    res = validator.validate(bad_report)
    assert res["valid"] is False
    assert any("empty evidence_ref" in err for err in res["errors"])


def test_validate_deliverable_tool_report_data(sample_report: GeneratedReport) -> None:
    tool = ValidateDeliverableTool()
    params = {
        "report_data": sample_report.model_dump(mode="json"),
        "template_name": sample_report.template_name,
    }

    result = tool.execute(params)
    assert result["report_id"] == sample_report.report_id
    assert result["valid"] is True
    assert len(result["errors"]) == 0


def test_validate_deliverable_tool_exported_file(
    sample_report: GeneratedReport, temp_val_dir: Path
) -> None:
    tool = ValidateDeliverableTool()
    file_path = temp_val_dir / "deliverable.txt"
    file_path.write_text("Exported artifact content", encoding="utf-8")

    result = tool.execute({"deliverable_path": str(file_path)})
    assert result["valid"] is True
    assert result["deliverable_hash"] is not None
    assert result["file_size_bytes"] > 0


def test_validate_deliverable_tool_nonexistent_file(temp_val_dir: Path) -> None:
    tool = ValidateDeliverableTool()
    bad_path = temp_val_dir / "does_not_exist.txt"

    result = tool.execute({"deliverable_path": str(bad_path)})
    assert result["valid"] is False
    assert any("does not exist" in err for err in result["errors"])


def test_validator_edge_cases(sample_report: GeneratedReport, temp_val_dir: Path) -> None:
    validator = ReportValidator()

    # Missing ID and Title
    bad_rep = sample_report.model_copy(update={"report_id": "", "title": ""})
    res = validator.validate(bad_rep)
    assert res["valid"] is False
    assert any("report_id is missing" in err for err in res["errors"])
    assert any("title is missing" in err for err in res["errors"])

    # Section with order < 1
    bad_sec = sample_report.sections[0].model_copy(update={"order": 0})
    bad_rep2 = sample_report.model_copy(update={"sections": [bad_sec]})
    res2 = validator.validate(bad_rep2)
    assert any("invalid order" in err for err in res2["errors"])

    # Empty optional section creates warning
    empty_opt_sec = sample_report.sections[0].model_copy(update={"required": False, "content": " "})
    bad_rep3 = sample_report.model_copy(update={"sections": [empty_opt_sec]})
    res3 = validator.validate(bad_rep3)
    assert any("empty content" in w for w in res3["warnings"])

    # Table with column mismatch and invalid page
    bad_tbl = sample_report.tables[0].model_copy(
        update={"page_number": 0, "headers": ["A", "B"], "rows": [["1"]]}
    )
    bad_rep4 = sample_report.model_copy(update={"tables": [bad_tbl]})
    res4 = validator.validate(bad_rep4)
    assert any("invalid page number" in err for err in res4["errors"])
    assert any("column count" in w for w in res4["warnings"])

    # Empty deliverable file
    tool = ValidateDeliverableTool()
    empty_file = temp_val_dir / "empty.txt"
    empty_file.write_text("", encoding="utf-8")
    res_empty = tool.execute({"deliverable_path": str(empty_file)})
    assert res_empty["valid"] is False
    assert any("empty" in err for err in res_empty["errors"])

    # No input parameters to tool
    with pytest.raises(ValueError):
        tool.execute({})
