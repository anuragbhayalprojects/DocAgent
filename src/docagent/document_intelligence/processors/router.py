"""Intelligent Multi-Processor Router for DocAgent (Section 5).

Dynamically evaluates page characteristics, extraction quality metrics, and local
hardware resource budgets to route document pages to optimal processing capabilities
(PDFium Native, Surya, Chandra OCR 2, Marker) without unnecessary heavy model execution.
"""

from __future__ import annotations

import logging
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.classification.page_classifier import PageUnderstandingResult
from docagent.document_intelligence.layout.models import VisualLayoutAnalysisResult
from docagent.document_intelligence.processors.base import (
    BaseDocumentProcessorAdapter,
    ProcessorOperation,
    ProcessorType,
)

logger = logging.getLogger("docagent.processors.router")


class RoutingDecision(BaseModel):
    """The outcome of intelligent routing for a specific document page."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    case_type: str  # "Case A: Clean Digital", "Case B: Scanned", "Case C: Complex Financial", etc.
    primary_processor: ProcessorType
    secondary_processors: list[ProcessorType] = Field(default_factory=list)
    operations: list[ProcessorOperation] = Field(default_factory=list)
    routing_reason: str
    estimated_memory_mb: int = 256
    estimated_duration_ms: float = 50.0
    escalation_policy: str = "deterministic_first"


class IntelligentProcessorRouter:
    """Routes document pages to appropriate document AI processors based on layout signals."""

    def __init__(
        self,
        processors: dict[ProcessorType, BaseDocumentProcessorAdapter] | None = None,
        max_memory_budget_mb: int = 8192,
    ) -> None:
        self.processors = processors or {}
        self.max_memory_budget_mb = max_memory_budget_mb

    def decide_routing(
        self,
        understanding: PageUnderstandingResult,
        layout: VisualLayoutAnalysisResult,
        is_scanned: bool = False,
        quality_score: float = 1.0,
    ) -> RoutingDecision:
        """Analyze page characteristics and determine the minimum necessary processor pipeline."""
        p_num = understanding.page_number
        p_type = understanding.primary_type
        vector_rules = len(layout.ruling_lines)
        cols = layout.geometry.column_count
        regions_count = len(layout.regions)

        # ---------------------------------------------------------------------
        # Case B — Scanned PDF
        # ---------------------------------------------------------------------
        if is_scanned or quality_score < 0.60:
            return RoutingDecision(
                page_number=p_num,
                case_type="Case B: Scanned / Bitmap Document",
                primary_processor=ProcessorType.SURYA_FULL,
                secondary_processors=[ProcessorType.CHANDRA_OCR_2],
                operations=[
                    ProcessorOperation.OCR,
                    ProcessorOperation.LAYOUT_ANALYSIS,
                    ProcessorOperation.READING_ORDER,
                ],
                routing_reason="Image-only page or low extraction confidence; requires full OCR & VLM layout",
                estimated_memory_mb=1536,
                estimated_duration_ms=450.0,
                escalation_policy="ocr_fallback",
            )

        # ---------------------------------------------------------------------
        # Case C — Complex Financial Tables (e.g. Jio Page 12 Balance Sheet, Page 13 P&L)
        # ---------------------------------------------------------------------
        if p_type in ("balance_sheet", "profit_and_loss", "cash_flow_statement") or vector_rules >= 10:
            return RoutingDecision(
                page_number=p_num,
                case_type="Case C: Complex Financial Statements",
                primary_processor=ProcessorType.NATIVE_PDFIUM,
                secondary_processors=[ProcessorType.SURYA_TABLE],
                operations=[
                    ProcessorOperation.TABLE_RECOGNITION,
                    ProcessorOperation.LAYOUT_ANALYSIS,
                ],
                routing_reason=(
                    f"Complex tabular financial statement with {vector_rules} vector ruling lines; "
                    "uses native C++ geometry with Surya table recognition verification"
                ),
                estimated_memory_mb=512,
                estimated_duration_ms=120.0,
                escalation_policy="deterministic_with_surya_verification",
            )

        # ---------------------------------------------------------------------
        # Case D — Multi-column Documents
        # ---------------------------------------------------------------------
        if cols >= 2:
            return RoutingDecision(
                page_number=p_num,
                case_type="Case D: Multi-Column Layout",
                primary_processor=ProcessorType.NATIVE_PDFIUM,
                secondary_processors=[ProcessorType.SURYA_LAYOUT],
                operations=[
                    ProcessorOperation.LAYOUT_ANALYSIS,
                    ProcessorOperation.READING_ORDER,
                ],
                routing_reason=f"Detected {cols}-column layout; requires reading order and gutter analysis",
                estimated_memory_mb=350,
                estimated_duration_ms=80.0,
                escalation_policy="column_order_analysis",
            )

        # ---------------------------------------------------------------------
        # Case E — Legal Agreements & Signatures (e.g. Startup SHA Pages 1, 8, 12)
        # ---------------------------------------------------------------------
        if p_type in ("legal_agreement", "signature_page", "annexure_schedule", "definitions"):
            return RoutingDecision(
                page_number=p_num,
                case_type="Case E: Legal Agreement / Signatures / Annexures",
                primary_processor=ProcessorType.NATIVE_PDFIUM,
                secondary_processors=[ProcessorType.MARKER_PDF],
                operations=[
                    ProcessorOperation.LAYOUT_ANALYSIS,
                    ProcessorOperation.READING_ORDER,
                ],
                routing_reason="Structured legal agreement; requires clause hierarchy, signatory isolation, and exhibit extraction",
                estimated_memory_mb=400,
                estimated_duration_ms=90.0,
                escalation_policy="legal_clause_hierarchy",
            )

        # ---------------------------------------------------------------------
        # Case A — Clean Digital PDF (Default)
        # ---------------------------------------------------------------------
        return RoutingDecision(
            page_number=p_num,
            case_type="Case A: Clean Digital PDF",
            primary_processor=ProcessorType.NATIVE_PDFIUM,
            secondary_processors=[],
            operations=[
                ProcessorOperation.FULL_PAGE_EXTRACTION,
                ProcessorOperation.LAYOUT_ANALYSIS,
            ],
            routing_reason="High-quality native digital text stream; zero OCR or VLM overhead required",
            estimated_memory_mb=64,
            estimated_duration_ms=25.0,
            escalation_policy="deterministic_native_only",
        )
