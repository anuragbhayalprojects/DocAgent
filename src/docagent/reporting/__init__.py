"""Report Generation Engine for DocAgent (Phase 2D).

Provides models, template registry, builder, and deliverable validator for
generating comprehensive, grounded document intelligence reports.
"""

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
from docagent.reporting.templates import ReportTemplate, SectionTemplate, TemplateRegistry
from docagent.reporting.validator import ReportValidationError, ReportValidator

__all__ = [
    "GeneratedReport",
    "ReportBuilder",
    "ReportCitation",
    "ReportFinding",
    "ReportMetadata",
    "ReportSection",
    "ReportTable",
    "ReportTemplate",
    "ReportType",
    "ReportValidationError",
    "ReportValidator",
    "SectionTemplate",
    "TemplateRegistry",
]
