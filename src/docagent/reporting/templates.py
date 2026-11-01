"""Report Template System and Registry for DocAgent (Phase 2D).

Loads, validates, and manages external YAML report templates governing section
requirements, structure, ordering, and rendering options.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from docagent.reporting.models import ReportType

logger = logging.getLogger(__name__)


class SectionTemplate(BaseModel):
    """Specification for an individual report section within a template."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="Unique section identifier key")
    title: str = Field(description="Display heading of section")
    order: int = Field(ge=1, description="Sequential ordering")
    required: bool = Field(default=True, description="Whether section must be present")
    element_types: list[str] = Field(
        default_factory=list, description="Target elements e.g. ['metadata', 'tables', 'findings']"
    )
    description: str = Field(default="", description="Guidance notes for section content")


class ReportTemplate(BaseModel):
    """Configurable report template governing report composition and structure."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="Unique template name")
    version: str = Field(default="1.0.0", description="Template semantic version")
    report_type: ReportType = Field(description="Associated ReportType")
    description: str = Field(default="", description="High-level description of report purpose")
    sections: list[SectionTemplate] = Field(
        default_factory=list, description="Ordered section specifications"
    )
    default_limitations: list[str] = Field(
        default_factory=list, description="Standard limitations to attach to deliverables"
    )
    options: dict[str, Any] = Field(
        default_factory=dict, description="Custom styling and rendering options"
    )


def get_default_report_templates_dir() -> Path:
    """Resolve default path to config/report_templates directory."""
    return Path(__file__).resolve().parent.parent.parent.parent / "config" / "report_templates"


class TemplateRegistry:
    """Central registry for discovering and loading report templates."""

    def __init__(self, templates_dir: Path | str | None = None) -> None:
        self.templates_dir = (
            Path(templates_dir) if templates_dir else get_default_report_templates_dir()
        )
        self._templates: dict[str, ReportTemplate] = {}
        self._load_builtins()
        if self.templates_dir.exists():
            self.load_from_directory(self.templates_dir)

    def register(self, template: ReportTemplate) -> None:
        """Register a report template in memory."""
        self._templates[template.name] = template

    def get_template(self, name_or_type: str | ReportType) -> ReportTemplate:
        """Retrieve template by name or by ReportType."""
        key = name_or_type.value if isinstance(name_or_type, ReportType) else str(name_or_type)
        if key in self._templates:
            return self._templates[key]

        # Look up by report_type match
        for tmpl in self._templates.values():
            if tmpl.report_type == key or tmpl.report_type.value == key:
                return tmpl

        raise KeyError(f"Report template '{key}' not found in registry")

    def list_templates(self) -> list[ReportTemplate]:
        """List all registered templates sorted by name."""
        return sorted(self._templates.values(), key=lambda t: t.name)

    def load_from_directory(self, directory: Path) -> None:
        """Scan directory for YAML templates and load them."""
        if not directory.exists() or not directory.is_dir():
            return

        for yml_path in sorted(directory.glob("*.yaml")):
            try:
                raw_data = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
                if isinstance(raw_data, dict) and "name" in raw_data and "report_type" in raw_data:
                    tmpl = ReportTemplate.model_validate(raw_data)
                    self.register(tmpl)
            except Exception as e:
                logger.warning(f"Failed to load report template from {yml_path}: {e}")

    def _load_builtins(self) -> None:
        """Load default built-in templates covering all 5 ReportTypes."""
        builtins = [
            ReportTemplate(
                name="general_summary",
                version="1.0.0",
                report_type=ReportType.GENERAL_SUMMARY,
                description="Executive summary and high-level structure of document.",
                sections=[
                    SectionTemplate(
                        id="executive_summary",
                        title="Executive Summary",
                        order=1,
                        required=True,
                        element_types=["metadata", "classification"],
                        description="Document identity, domain, classification, and core facts.",
                    ),
                    SectionTemplate(
                        id="document_structure",
                        title="Document Structure & Sections",
                        order=2,
                        required=True,
                        element_types=["structure", "headings"],
                        description="Key sections and layout hierarchy.",
                    ),
                    SectionTemplate(
                        id="key_observations",
                        title="Key Observations & Metrics",
                        order=3,
                        required=True,
                        element_types=["findings", "values"],
                        description="Extracted quantitative values and principal findings.",
                    ),
                    SectionTemplate(
                        id="evidence_provenance",
                        title="Evidence & Provenance",
                        order=4,
                        required=False,
                        element_types=["citations"],
                        description="Source anchors and verification status.",
                    ),
                ],
                default_limitations=[
                    "Findings are derived deterministically from extracted text and layout.",
                    "Unverified OCR regions or unclassified sections may require manual review.",
                ],
            ),
            ReportTemplate(
                name="extraction_report",
                version="1.0.0",
                report_type=ReportType.EXTRACTION_REPORT,
                description="Technical inventory of extracted tables, blocks, and entities.",
                sections=[
                    SectionTemplate(
                        id="extraction_overview",
                        title="Extraction Technical Overview",
                        order=1,
                        required=True,
                        element_types=["metadata", "identity"],
                        description="Extraction parameters, hash, modality, and page counts.",
                    ),
                    SectionTemplate(
                        id="extracted_tables",
                        title="Tabular Data Inventory",
                        order=2,
                        required=True,
                        element_types=["tables"],
                        description="Reconstructed tables with row/column counts and coordinates.",
                    ),
                    SectionTemplate(
                        id="extracted_entities",
                        title="Entity & Mention Directory",
                        order=3,
                        required=True,
                        element_types=["entities"],
                        description="Extracted entities, mentions, and coordinate bounding boxes.",
                    ),
                    SectionTemplate(
                        id="extraction_quality",
                        title="Confidence & Validation Metrics",
                        order=4,
                        required=True,
                        element_types=["validation"],
                        description="Extraction confidence scores, quality, and validation checks.",
                    ),
                ],
                default_limitations=[
                    "Extraction coverage is bounded by input page rendering and document quality.",
                ],
            ),
            ReportTemplate(
                name="findings_report",
                version="1.0.0",
                report_type=ReportType.FINDINGS_REPORT,
                description="Synthesized quantitative values, key facts, and observations.",
                sections=[
                    SectionTemplate(
                        id="findings_summary",
                        title="Findings Executive Summary",
                        order=1,
                        required=True,
                        element_types=["metadata", "summary"],
                        description="Overview of primary document findings and risk posture.",
                    ),
                    SectionTemplate(
                        id="quantitative_findings",
                        title="Quantitative & Financial Findings",
                        order=2,
                        required=True,
                        element_types=["values", "metrics"],
                        description="Extracted financial, numeric, and percentage values.",
                    ),
                    SectionTemplate(
                        id="qualitative_observations",
                        title="Entities & Key Observations",
                        order=3,
                        required=True,
                        element_types=["entities", "clauses"],
                        description="Key entities, relationships, and structural clauses.",
                    ),
                    SectionTemplate(
                        id="evidence_audit_trail",
                        title="Audit Trail & Citations",
                        order=4,
                        required=True,
                        element_types=["citations"],
                        description="Page numbers, bounding boxes, and evidence references.",
                    ),
                ],
                default_limitations=[
                    "Deterministic analysis does not constitute formal legal or financial advice.",
                ],
            ),
            ReportTemplate(
                name="analytical_report",
                version="1.0.0",
                report_type=ReportType.ANALYTICAL_REPORT,
                description="Deep analytical breakdown and cross-section relationships.",
                sections=[
                    SectionTemplate(
                        id="analysis_framework",
                        title="Analytical Framework & Scope",
                        order=1,
                        required=True,
                        element_types=["metadata", "scope"],
                        description="Scope of analysis, methodology, and domain context.",
                    ),
                    SectionTemplate(
                        id="structured_breakdown",
                        title="Structural & Thematic Analysis",
                        order=2,
                        required=True,
                        element_types=["sections", "themes"],
                        description="Section-by-section breakdown of core assertions.",
                    ),
                    SectionTemplate(
                        id="tabular_analytics",
                        title="Tabular Data & Numerical Analysis",
                        order=3,
                        required=True,
                        element_types=["tables", "values"],
                        description="Detailed metrics, totals, and numerical consistency.",
                    ),
                    SectionTemplate(
                        id="risks_and_limitations",
                        title="Risks, Sensitivities & Limitations",
                        order=4,
                        required=True,
                        element_types=["limitations", "risks"],
                        description="Identified data gaps and analytical limitations.",
                    ),
                ],
                default_limitations=[
                    "Analyses assume fidelity of underlying source document representations.",
                    "External market benchmarks are outside the scope of single-document analysis.",
                ],
            ),
            ReportTemplate(
                name="comparison_report",
                version="1.0.0",
                report_type=ReportType.COMPARISON_REPORT,
                description="Comparative analysis across documents, periods, or sections.",
                sections=[
                    SectionTemplate(
                        id="comparison_scope",
                        title="Comparison Scope & Subject Documents",
                        order=1,
                        required=True,
                        element_types=["metadata", "documents"],
                        description="Documents or periods subject to comparison.",
                    ),
                    SectionTemplate(
                        id="key_differences",
                        title="Key Differences & Variance Analysis",
                        order=2,
                        required=True,
                        element_types=["variance", "findings"],
                        description="Discrepancies, delta values, and structural variance.",
                    ),
                    SectionTemplate(
                        id="tabular_comparisons",
                        title="Comparative Tabular Metrics",
                        order=3,
                        required=True,
                        element_types=["tables", "metrics"],
                        description="Side-by-side table comparisons and numeric trends.",
                    ),
                    SectionTemplate(
                        id="synthesis_and_limitations",
                        title="Comparative Synthesis & Limitations",
                        order=4,
                        required=True,
                        element_types=["limitations", "citations"],
                        description="Synthesis, alignment confidence, and comparative limitations.",
                    ),
                ],
                default_limitations=[
                    "Comparison reliability depends on structural alignment of inputs.",
                ],
            ),
        ]
        for tmpl in builtins:
            self._templates[tmpl.name] = tmpl
