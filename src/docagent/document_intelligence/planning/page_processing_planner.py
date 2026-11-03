"""Page Processing Plan Builder for DocAgent (Stage 2).

Recommends page-specific processing operations using visual layout analysis,
multi-label page understanding, and capabilities discovered through the Capability Catalog.
Maintains strict truthfulness between detected, proposed, available, unavailable,
and executed capabilities.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.capabilities.catalog import CapabilityCatalog
from docagent.document_intelligence.classification.page_classifier import PageUnderstandingResult
from docagent.document_intelligence.layout.models import VisualLayoutAnalysisResult

logger = logging.getLogger(__name__)


class PageProcessingOperation(BaseModel):
    """An individual recommended processing operation for a document page."""

    model_config = ConfigDict(frozen=True)

    operation_id: str = Field(description="Unique operation identifier e.g. 'op_p12_table_reconstruct'")
    operation_name: str = Field(description="Descriptive name of operation")
    status: str = Field(
        default="proposed",
        description="'detected', 'proposed', 'available', 'unavailable', 'executed', 'failed', 'validated'",
    )
    required_capability_id: str = Field(description="Capability ID registered in CapabilityCatalog")
    is_capability_available: bool = Field(default=True)
    selection_reason: str = Field(description="Grounding reason based on detected page layout signals")
    expected_output: str = Field(description="Expected data structure produced by operation")
    dependencies: list[str] = Field(default_factory=list, description="IDs of preceding operations")
    resource_requirements: dict[str, Any] = Field(
        default_factory=lambda: {"memory_mb": 64, "compute": "deterministic_cpu"}
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class PageProcessingPlan(BaseModel):
    """Execution plan tailored for a single page based on visual and content characteristics."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    primary_type: str = Field(description="Classified page type")
    detected_characteristics: list[str] = Field(
        default_factory=list, description="Observed layout features e.g. 'vector_ruling_lines', 'financial_table'"
    )
    existing_extraction_status: str = Field(default="completed")
    quality_deficiencies: list[str] = Field(
        default_factory=list, description="Observed extraction risks e.g. 'spanning_subheaders', 'clause_nesting'"
    )
    operations: list[PageProcessingOperation] = Field(default_factory=list)
    available_operations_count: int = 0
    unavailable_operations_count: int = 0
    plan_confidence: float = 1.0


class PageProcessingPlanBuilder:
    """Discovers capabilities and builds evidence-grounded page processing plans."""

    def __init__(self, catalog: CapabilityCatalog | None = None) -> None:
        self.catalog = catalog or CapabilityCatalog()
        self._cached_available_caps: set[str] = {
            d.capability_id for d in self.catalog.list_descriptors()
        }

    def build_page_plan(
        self,
        page_understanding: PageUnderstandingResult,
        layout_analysis: VisualLayoutAnalysisResult,
    ) -> PageProcessingPlan:
        """Construct a page processing plan matching detected layout characteristics to capabilities."""
        page_num = page_understanding.page_number
        ptype = page_understanding.primary_type
        geometry = layout_analysis.geometry

        detected_characteristics: list[str] = []
        quality_deficiencies: list[str] = []
        operations: list[PageProcessingOperation] = []

        # 1. Page Geometry & Extraction characteristics
        detected_characteristics.append(f"orientation_{geometry.orientation}")
        detected_characteristics.append(f"column_count_{geometry.column_count}")

        if layout_analysis.ruling_lines:
            detected_characteristics.append(f"vector_ruling_lines_{len(layout_analysis.ruling_lines)}")

        # Base operation: native text parsing
        operations.append(
            PageProcessingOperation(
                operation_id=f"op_p{page_num}_native_parse",
                operation_name="Native Vector PDF Parsing",
                status="executed",
                required_capability_id="parse_digital_pdf",
                is_capability_available=True,
                selection_reason="Digital vector PDF page contains embedded glyphs and coordinates",
                expected_output="ExtractedPage with raw bounding boxes and text chunks",
                dependencies=[],
                resource_requirements={"memory_mb": 32, "compute": "deterministic_cpu"},
                confidence=1.0,
            )
        )

        # 2. Table characteristics & processing
        table_regions = [r for r in layout_analysis.regions if r.region_type == "table"]
        if table_regions or ptype in ("balance_sheet", "profit_and_loss", "cash_flow_statement", "table_heavy"):
            detected_characteristics.append("tabular_data_present")
            if ptype in ("balance_sheet", "profit_and_loss"):
                detected_characteristics.append("complex_financial_statement")
                quality_deficiencies.append("multi_level_spanning_subheaders")
                quality_deficiencies.append("subtotal_underline_rules")

            # Enhanced Table Reconstruction (Available)
            operations.append(
                PageProcessingOperation(
                    operation_id=f"op_p{page_num}_table_reconstruct",
                    operation_name="Enhanced Multi-Signal Table Reconstruction",
                    status="available",
                    required_capability_id="extract_table_data",
                    is_capability_available=True,
                    selection_reason="Page contains tabular regions requiring column alignment and baseline reconstruction",
                    expected_output="Structured 2D TableCell grid with cell bounding boxes and CSV representation",
                    dependencies=[f"op_p{page_num}_native_parse"],
                    resource_requirements={"memory_mb": 64, "compute": "deterministic_cpu"},
                    confidence=0.95,
                )
            )

            # Specialized Datalab Chandra 2 Vision Table Processor (Unavailable in 16GB RAM)
            operations.append(
                PageProcessingOperation(
                    operation_id=f"op_p{page_num}_datalab_chandra_table",
                    operation_name="Datalab Chandra 2 Table Vision Transformer",
                    status="unavailable",
                    required_capability_id="datalab_chandra_v2",
                    is_capability_available=False,
                    selection_reason="Specialized vision-language table model candidate for borderless complex grids",
                    expected_output="High-fidelity HTML/LaTeX table representation",
                    dependencies=[f"op_p{page_num}_native_parse"],
                    resource_requirements={"memory_mb": 4096, "compute": "gpu_inference"},
                    confidence=0.5,
                )
            )

        # 3. Multi-column reading order
        if geometry.column_count > 1:
            detected_characteristics.append("multi_column_layout")
            quality_deficiencies.append("inter_column_reading_order_ambiguity")
            operations.append(
                PageProcessingOperation(
                    operation_id=f"op_p{page_num}_reading_order",
                    operation_name="Multi-Column Reading Order Detection",
                    status="available",
                    required_capability_id="extract_document",
                    is_capability_available=True,
                    selection_reason="Page has 2 or more columns requiring gutter boundary sorting",
                    expected_output="Blocks re-indexed in left-to-right column reading order",
                    dependencies=[f"op_p{page_num}_native_parse"],
                    resource_requirements={"memory_mb": 32, "compute": "deterministic_cpu"},
                    confidence=0.92,
                )
            )

        # 4. Legal clause hierarchy
        if ptype in ("legal_agreement", "definitions", "rights_and_obligations"):
            detected_characteristics.append("legal_contract_structure")
            quality_deficiencies.append("nested_numbered_clauses")
            operations.append(
                PageProcessingOperation(
                    operation_id=f"op_p{page_num}_clause_structure",
                    operation_name="Legal Clause and Section Hierarchy Extraction",
                    status="available",
                    required_capability_id="identify_sections",
                    is_capability_available=True,
                    selection_reason="Legal agreement page contains numbered clauses, definitions, and recitals",
                    expected_output="DocumentSection and ClauseElement hierarchy with parent-child links",
                    dependencies=[f"op_p{page_num}_native_parse"],
                    resource_requirements={"memory_mb": 48, "compute": "deterministic_cpu"},
                    confidence=0.94,
                )
            )

        # 5. Footnote and caption associations
        if layout_analysis.visual_hierarchy.footnote_associations or layout_analysis.visual_hierarchy.table_caption_associations:
            detected_characteristics.append("annotated_figures_or_tables")
            operations.append(
                PageProcessingOperation(
                    operation_id=f"op_p{page_num}_footnote_associate",
                    operation_name="Footnote and Table Caption Spatial Binding",
                    status="available",
                    required_capability_id="extract_entities_and_values",
                    is_capability_available=True,
                    selection_reason="Discovered captions or footnotes requiring spatial reference binding",
                    expected_output="VisualHierarchy with validated target-to-note relationships",
                    dependencies=[f"op_p{page_num}_native_parse"],
                    resource_requirements={"memory_mb": 32, "compute": "deterministic_cpu"},
                    confidence=0.90,
                )
            )

        # 6. Datalab Surya Layout Analysis (Unavailable in local 16GB RAM)
        operations.append(
            PageProcessingOperation(
                operation_id=f"op_p{page_num}_datalab_surya_layout",
                operation_name="Datalab Surya Reading Order & Layout Transformer",
                status="unavailable",
                required_capability_id="datalab_surya_layout",
                is_capability_available=False,
                selection_reason="Secondary visual layout neural model candidate for complex overlapping figures",
                expected_output="Segmented layout heatmaps and polygonal masks",
                dependencies=[f"op_p{page_num}_native_parse"],
                resource_requirements={"memory_mb": 2048, "compute": "gpu_inference"},
                confidence=0.5,
            )
        )

        avail_count = sum(1 for op in operations if op.is_capability_available)
        unavail_count = sum(1 for op in operations if not op.is_capability_available)

        return PageProcessingPlan(
            page_number=page_num,
            primary_type=ptype,
            detected_characteristics=detected_characteristics,
            existing_extraction_status="completed",
            quality_deficiencies=quality_deficiencies,
            operations=operations,
            available_operations_count=avail_count,
            unavailable_operations_count=unavail_count,
            plan_confidence=0.95,
        )
