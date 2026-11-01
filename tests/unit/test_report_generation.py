"""Unit tests for Report Generation Engine and Templates (Phase 2D)."""

import pytest
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
from docagent.reporting.builder import ReportBuilder
from docagent.reporting.models import GeneratedReport, ReportType
from docagent.reporting.templates import TemplateRegistry


@pytest.fixture
def sample_cdo() -> CanonicalDocumentObject:
    return create_sample_cdo()


@pytest.fixture
def template_registry() -> TemplateRegistry:
    return TemplateRegistry()


@pytest.fixture
def report_builder(template_registry: TemplateRegistry) -> ReportBuilder:
    return ReportBuilder(template_registry=template_registry)


def test_template_registry_builtins_and_files(template_registry: TemplateRegistry) -> None:
    templates = template_registry.list_templates()
    assert len(templates) >= 5

    names = {t.name for t in templates}
    assert "general_summary" in names
    assert "extraction_report" in names
    assert "findings_report" in names
    assert "analytical_report" in names
    assert "comparison_report" in names

    # Retrieval by type and by name
    t_summary = template_registry.get_template(ReportType.GENERAL_SUMMARY)
    assert t_summary.name == "general_summary"
    assert len(t_summary.sections) == 4

    t_by_name = template_registry.get_template("extraction_report")
    assert t_by_name.report_type == ReportType.EXTRACTION_REPORT


def test_build_general_summary(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    report = report_builder.build_report(sample_cdo, ReportType.GENERAL_SUMMARY)

    assert isinstance(report, GeneratedReport)
    assert report.report_type == ReportType.GENERAL_SUMMARY
    assert report.template_name == "general_summary"
    assert len(report.sections) == 4
    assert report.metadata.page_count == sample_cdo.total_pages
    assert len(report.document_ids) == 1
    assert report.validation_summary.get("valid") is True


def test_build_extraction_report(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    report = report_builder.build_report(sample_cdo, ReportType.EXTRACTION_REPORT)

    assert report.report_type == ReportType.EXTRACTION_REPORT
    assert len(report.sections) == 4
    sec_ids = [s.section_id for s in report.sections]
    assert "extraction_overview" in sec_ids
    assert "extracted_tables" in sec_ids
    assert "extracted_entities" in sec_ids
    assert "extraction_quality" in sec_ids
    assert report.validation_summary.get("valid") is True


def test_build_findings_report(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    report = report_builder.build_report(sample_cdo, ReportType.FINDINGS_REPORT)

    assert report.report_type == ReportType.FINDINGS_REPORT
    assert len(report.findings) > 0
    assert len(report.citations) > 0
    assert report.validation_summary.get("valid") is True


def test_build_analytical_report(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    report = report_builder.build_report(sample_cdo, ReportType.ANALYTICAL_REPORT)

    assert report.report_type == ReportType.ANALYTICAL_REPORT
    assert len(report.sections) == 4
    assert len(report.limitations) > 0
    assert report.validation_summary.get("valid") is True


def test_build_comparison_report(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    # Build report with 2 CDOs
    cdo2 = sample_cdo.model_copy(
        update={
            "identity": sample_cdo.identity.model_copy(update={"document_id": "doc_cmp_2"}),
        }
    )
    report = report_builder.build_report([sample_cdo, cdo2], ReportType.COMPARISON_REPORT)

    assert report.report_type == ReportType.COMPARISON_REPORT
    assert len(report.document_ids) == 2
    assert report.metadata.page_count == sample_cdo.total_pages + cdo2.total_pages
    assert "doc_cmp_2" in report.document_ids
    assert report.validation_summary.get("valid") is True


def test_build_report_custom_title_and_limitations(
    sample_cdo: CanonicalDocumentObject, report_builder: ReportBuilder
) -> None:
    custom_title = "Custom Audited Report 2026"
    custom_lims = ["Custom boundary constraint 1"]
    report = report_builder.build_report(
        sample_cdo,
        ReportType.GENERAL_SUMMARY,
        title=custom_title,
        limitations=custom_lims,
    )

    assert report.title == custom_title
    assert "Custom boundary constraint 1" in report.limitations


def test_build_report_empty_cdos_raises(report_builder: ReportBuilder) -> None:
    with pytest.raises(ValueError):
        report_builder.build_report([], ReportType.GENERAL_SUMMARY)
