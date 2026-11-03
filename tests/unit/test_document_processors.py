"""Unit tests for Document AI processor adapters, router, and reconciliation layer.

Verifies:
1. Chandra OCR 2, Surya, and Marker adapter contracts and metadata.
2. Intelligent multi-processor routing decisions across Cases A through F.
3. Ground-truth anchored reconciliation using vector ruling lines and character baselines.
4. Interleaved canonical reading-order sequence generation without table block duplication.
5. Service and endpoint integration for processor comparison.
"""

from __future__ import annotations

from pathlib import Path
import pytest

from docagent.api.models import (
    PageProcessorComparisonResponse,
)
from docagent.api.service import PipelineAPIService
from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.classification.page_classifier import (
    PageContentLabel,
    PageUnderstandingResult,
)
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedTable,
    TableCell,
)
from docagent.document_intelligence.layout.models import (
    LayoutRegion,
    LayoutRegionType,
    PageGeometry,
    RulingLine,
    VisualHierarchy,
    VisualLayoutAnalysisResult,
)
from docagent.document_intelligence.processors import (
    ChandraOCR2Adapter,
    IntelligentProcessorRouter,
    MarkerPipelineAdapter,
    MultiProcessorReconciler,
    ProcessorOperation,
    ProcessorStatus,
    ProcessorType,
    RoutingDecision,
    SuryaDocumentAIAdapter,
)


def test_chandra_adapter_metadata_and_contracts() -> None:
    """Verify Chandra OCR 2 adapter reports correct metadata, devices, and operations."""
    adapter = ChandraOCR2Adapter()
    meta = adapter.get_metadata()

    assert meta.processor_type == ProcessorType.CHANDRA_OCR_2
    assert "Chandra" in meta.processor_name
    assert meta.model_id == "datalab-to/chandra-ocr-2"
    assert ProcessorOperation.TABLE_RECOGNITION in meta.supported_operations
    assert ProcessorOperation.LAYOUT_ANALYSIS in meta.supported_operations
    assert ProcessorOperation.OCR in meta.supported_operations
    assert meta.execution_backend in ("mps", "cpu", "vllm")
    assert meta.memory_budget_mb >= 1024


def test_chandra_coordinate_denormalization() -> None:
    """Verify Chandra coordinate denormalization from 0..1000 scale to PDF points."""
    adapter = ChandraOCR2Adapter()
    page_w = 600.0
    page_h = 800.0

    # Bounding box in 0..1000 scale [x0, y0, x1, y1] (top-left origin)
    box_1000 = [50, 100, 500, 400]
    bbox = adapter._denormalize_bbox(box_1000, page_w, page_h)

    assert bbox.l == pytest.approx(30.0)
    assert bbox.r == pytest.approx(300.0)
    assert bbox.t == pytest.approx(720.0)
    assert bbox.b == pytest.approx(480.0)


def test_surya_adapter_metadata_and_contracts() -> None:
    """Verify Surya Document AI adapter contracts for layout and table recognition."""
    adapter = SuryaDocumentAIAdapter()
    meta = adapter.get_metadata()

    assert meta.processor_type in (ProcessorType.SURYA_LAYOUT, ProcessorType.SURYA_FULL)
    assert "Surya" in meta.processor_name
    assert ProcessorOperation.LAYOUT_ANALYSIS in meta.supported_operations
    assert ProcessorOperation.TABLE_RECOGNITION in meta.supported_operations
    assert ProcessorOperation.READING_ORDER in meta.supported_operations
    assert meta.execution_backend in ("mps", "cpu", "llamacpp")
    assert meta.memory_budget_mb <= 2048


def test_marker_adapter_metadata_and_contracts() -> None:
    """Verify Marker composite pipeline adapter contracts."""
    adapter = MarkerPipelineAdapter()
    meta = adapter.get_metadata()

    assert meta.processor_type == ProcessorType.MARKER_PDF
    assert "Marker" in meta.processor_name
    assert ProcessorOperation.FULL_PAGE_EXTRACTION in meta.supported_operations
    assert meta.is_local is True


def test_intelligent_processor_router_case_a() -> None:
    """Verify Case A: Clean digital text routes to deterministic Native PDFium."""
    router = IntelligentProcessorRouter()

    geom = PageGeometry(
        page_number=1,
        width_pts=595.28,
        height_pts=841.89,
        orientation="portrait",
        rotation=0,
        margins={"top": 40.0, "bottom": 40.0, "left": 50.0, "right": 50.0},
        content_bbox=BoundingBox(l=50.0, b=40.0, r=545.28, t=801.89),
        column_count=1,
    )
    layout = VisualLayoutAnalysisResult(
        page_number=1,
        geometry=geom,
        regions=[],
        ruling_lines=[],
        visual_hierarchy=VisualHierarchy(),
    )
    understanding = PageUnderstandingResult(
        page_number=1,
        primary_type="narrative_body",
        content_labels=[
            PageContentLabel(label="narrative_body", category="body", confidence=0.95, evidence="text")
        ],
        confidence=0.95,
        is_mixed_content=False,
    )

    decision = router.decide_routing(understanding=understanding, layout=layout, quality_score=0.98)

    assert "Case A" in decision.case_type
    assert decision.primary_processor == ProcessorType.NATIVE_PDFIUM
    assert "deterministic" in decision.escalation_policy
    assert decision.estimated_memory_mb <= 256


def test_intelligent_processor_router_case_c_financial() -> None:
    """Verify Case C: Complex financial report routes to Native with table verification."""
    router = IntelligentProcessorRouter()

    geom = PageGeometry(
        page_number=12,
        width_pts=595.28,
        height_pts=841.89,
        orientation="portrait",
        rotation=0,
        margins={"top": 30.0, "bottom": 30.0, "left": 40.0, "right": 40.0},
        content_bbox=BoundingBox(l=40.0, b=30.0, r=555.28, t=811.89),
        column_count=4,
    )
    # 12 horizontal vector ruling lines
    rules = [
        RulingLine(
            line_id=f"r_{i}",
            page_number=12,
            orientation="horizontal",
            x1=50.0,
            y1=700.0 - i * 30.0,
            x2=550.0,
            y2=700.0 - i * 30.0,
            length_pts=500.0,
            thickness_pts=1.0,
            bbox=BoundingBox(l=50.0, b=700.0 - i * 30.0, r=550.0, t=701.0 - i * 30.0),
        )
        for i in range(12)
    ]
    layout = VisualLayoutAnalysisResult(
        page_number=12,
        geometry=geom,
        regions=[],
        ruling_lines=rules,
        visual_hierarchy=VisualHierarchy(),
    )
    understanding = PageUnderstandingResult(
        page_number=12,
        primary_type="financial_statement",
        content_labels=[
            PageContentLabel(label="financial_statement", category="financial", confidence=0.99, evidence="Balance Sheet")
        ],
        confidence=0.99,
        is_mixed_content=True,
    )

    decision = router.decide_routing(understanding=understanding, layout=layout)

    assert "Case C" in decision.case_type
    assert decision.primary_processor == ProcessorType.NATIVE_PDFIUM
    assert ProcessorType.SURYA_TABLE in decision.secondary_processors
    assert ProcessorOperation.TABLE_RECOGNITION in decision.operations


def test_multi_processor_reconciliation_interleaved_sequence() -> None:
    """Verify strict interleaved structural sequence generation without table block duplication."""
    reconciler = MultiProcessorReconciler()

    page_w = 600.0
    page_h = 800.0

    # Heading at top: y in [750, 770]
    heading_blk = ExtractedBlock(
        block_id="blk_head",
        page_number=1,
        block_type=BlockType.HEADING,
        text="Statement of Profit and Loss",
        bbox=BoundingBox(l=50.0, b=750.0, r=400.0, t=770.0),
    )

    # Narrative paragraph: y in [710, 740]
    narrative_blk = ExtractedBlock(
        block_id="blk_para1",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="For the year ended March 31, 2026",
        bbox=BoundingBox(l=50.0, b=710.0, r=350.0, t=740.0),
    )

    # Table spanning y in [400, 700]
    table = ExtractedTable(
        table_id="tbl_1",
        page_number=1,
        row_count=3,
        col_count=3,
        headers=["Particulars", "Note", "Amount"],
        rows=[["Particulars", "Note", "Amount"], ["Revenue", "1", "1,200"], ["Total", "", "1,200"]],
        cells=[
            TableCell(cell_id="c1", row_index=0, col_index=0, text="Particulars", is_header=True),
            TableCell(cell_id="c2", row_index=0, col_index=1, text="Note", is_header=True),
            TableCell(cell_id="c3", row_index=0, col_index=2, text="Amount", is_header=True),
            TableCell(cell_id="c4", row_index=1, col_index=0, text="Revenue"),
            TableCell(cell_id="c5", row_index=1, col_index=1, text="1"),
            TableCell(cell_id="c6", row_index=1, col_index=2, text="1,200"),
        ],
        bbox=BoundingBox(l=50.0, b=400.0, r=550.0, t=700.0),
        confidence=0.98,
    )

    # Text block inside the table bounds: should NOT appear as loose paragraph in sequence
    table_internal_blk = ExtractedBlock(
        block_id="blk_inside_tbl",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="Revenue",
        bbox=BoundingBox(l=60.0, b=500.0, r=120.0, t=520.0),
    )

    # Footnote below table: y in [350, 380]
    footnote_blk = ExtractedBlock(
        block_id="blk_foot",
        page_number=1,
        block_type=BlockType.PARAGRAPH,
        text="Significant accounting policies form an integral part of financial statements.",
        bbox=BoundingBox(l=50.0, b=350.0, r=500.0, t=380.0),
    )

    # Vector ruling lines confirming table
    ruling_lines = [
        RulingLine(
            line_id=f"rl_{i}",
            page_number=1,
            orientation="horizontal",
            x1=50.0,
            y1=700.0 - i * 100.0,
            x2=550.0,
            y2=700.0 - i * 100.0,
            length_pts=500.0,
            thickness_pts=1.0,
            bbox=BoundingBox(l=50.0, b=700.0 - i * 100.0, r=550.0, t=701.0 - i * 100.0),
        )
        for i in range(4)
    ]

    reconciled = reconciler.reconcile_page(
        page_number=1,
        page_width=page_w,
        page_height=page_h,
        native_blocks=[heading_blk, narrative_blk, table_internal_blk, footnote_blk],
        native_tables=[table],
        native_regions=[],
        ruling_lines=ruling_lines,
    )

    # Check reading order sequence: Heading -> Narrative -> Table -> Footnote
    expected_sequence_ids = ["blk_head", "blk_para1", "tbl_1", "blk_foot"]
    assert reconciled.reading_order_sequence == expected_sequence_ids

    # Verify table internal block was excluded from sequence elements
    seq_ids = [el.element_id for el in reconciled.sequence_elements]
    assert "blk_inside_tbl" not in seq_ids
    assert seq_ids == expected_sequence_ids

    # Check element types
    assert reconciled.sequence_elements[0].element_type == "heading"
    assert reconciled.sequence_elements[1].element_type == "paragraph"
    assert reconciled.sequence_elements[2].element_type == "table"
    assert reconciled.sequence_elements[2].table_data is not None
    assert reconciled.sequence_elements[3].element_type == "paragraph"

    # Verify reconciliation audit records
    table_audit = next(e for e in reconciled.audit_entries if e.element_id == "tbl_1")
    assert table_audit.element_type == "table"
    assert "anchored by 4 PDFium vector ruling lines" in table_audit.rationale
    assert table_audit.agreement_score >= 0.95


def test_api_service_processor_comparison_endpoint() -> None:
    """Verify PipelineAPIService provides processor comparison and reconciled sequence."""
    service = PipelineAPIService()
    doc_id = "doc_0e13ec139c01cccf"  # Jio FY25-26 preloaded

    comparison: PageProcessorComparisonResponse = service.get_page_comparison(doc_id, page_number=1)

    assert comparison.document_id == doc_id
    assert comparison.page_number == 1
    assert "native_pdfium" in comparison.processors
    assert "surya" in comparison.processors
    assert "chandra_ocr_2" in comparison.processors
    assert "marker_pdf" in comparison.processors
    assert comparison.processors["native_pdfium"]["status"] == "executed"
    assert comparison.processors["native_pdfium"]["is_local"] is True
    assert len(comparison.reconciled_sequence) > 0
    assert comparison.agreement_percentage >= 0.90
