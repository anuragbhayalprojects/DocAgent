"""Unit tests for PageClassifier and PageProcessingPlanBuilder (Stage 2).

Tests multi-label page classification, evidence snippet extraction,
structural sequence relationships, and dynamic composable page processing plans.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.classification.page_classifier import PageClassifier
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedPage,
)
from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine
from docagent.document_intelligence.planning.page_processing_planner import PageProcessingPlanBuilder


@pytest.fixture
def classifier() -> PageClassifier:
    return PageClassifier()


@pytest.fixture
def planner() -> PageProcessingPlanBuilder:
    return PageProcessingPlanBuilder()


@pytest.fixture
def layout_engine() -> VisualLayoutEngine:
    return VisualLayoutEngine()


def test_classify_financial_balance_sheet(classifier: PageClassifier) -> None:
    """Verify classification of Balance Sheet with financial statement evidence."""
    blocks = [
        ExtractedBlock(
            block_id="b1",
            page_number=12,
            block_type=BlockType.HEADING,
            text="STANDALONE BALANCE SHEET AS AT MARCH 31, 2026",
            bbox=BoundingBox(l=60.0, b=700.0, r=540.0, t=730.0),
        ),
        ExtractedBlock(
            block_id="b2",
            page_number=12,
            block_type=BlockType.PARAGRAPH,
            text="Total Assets: Rs. 2,18,763 crore. Total Equity and Liabilities.",
            bbox=BoundingBox(l=60.0, b=600.0, r=540.0, t=630.0),
        ),
    ]
    page = ExtractedPage(page_number=12, width_pts=595.28, height_pts=841.89, blocks=blocks)

    result = classifier.classify_page(page)
    assert result.primary_type == "balance_sheet"
    assert result.confidence >= 0.90
    assert any(label.label == "balance_sheet" for label in result.content_labels)

    # Check evidence snippet
    bs_label = next(l for l in result.content_labels if l.label == "balance_sheet")
    assert bs_label.evidence != ""
    assert "balance sheet" in bs_label.evidence.lower()


def test_classify_legal_signature_page(classifier: PageClassifier) -> None:
    """Verify classification of legal contract signature block."""
    blocks = [
        ExtractedBlock(
            block_id="b1",
            page_number=8,
            block_type=BlockType.PARAGRAPH,
            text="IN WITNESS WHEREOF the Parties have executed this Shareholders Agreement",
            bbox=BoundingBox(l=60.0, b=700.0, r=540.0, t=730.0),
        ),
        ExtractedBlock(
            block_id="b2",
            page_number=8,
            block_type=BlockType.PARAGRAPH,
            text="SIGNED AND DELIVERED by the Founders: Director DIN: 02345678",
            bbox=BoundingBox(l=60.0, b=400.0, r=300.0, t=500.0),
        ),
    ]
    page = ExtractedPage(page_number=8, width_pts=595.28, height_pts=841.89, blocks=blocks)

    result = classifier.classify_page(page)
    assert result.primary_type == "signature_page"
    assert any(l.label == "signature_page" for l in result.content_labels)


def test_page_processing_plan_builder(
    classifier: PageClassifier,
    planner: PageProcessingPlanBuilder,
    layout_engine: VisualLayoutEngine,
) -> None:
    """Verify plan construction distinguishes available vs unavailable operations truthfully."""
    blocks = [
        ExtractedBlock(
            block_id="b1",
            page_number=12,
            block_type=BlockType.HEADING,
            text="STANDALONE BALANCE SHEET",
            bbox=BoundingBox(l=60.0, b=700.0, r=540.0, t=730.0),
        ),
        ExtractedBlock(
            block_id="b2",
            page_number=12,
            block_type=BlockType.PARAGRAPH,
            text="Assets and Liabilities with vector ruling lines and spanning sub-headers",
            bbox=BoundingBox(l=60.0, b=600.0, r=540.0, t=630.0),
        ),
    ]
    page = ExtractedPage(page_number=12, width_pts=595.28, height_pts=841.89, blocks=blocks)
    layout = layout_engine.analyze_page_layout(page)
    understanding = classifier.classify_page(page, regions=layout.regions)

    plan = planner.build_page_plan(understanding, layout)

    assert plan.page_number == 12
    assert plan.primary_type == "balance_sheet"
    assert len(plan.operations) >= 4

    # Verify executed operations
    executed_ops = [op for op in plan.operations if op.status == "executed"]
    assert len(executed_ops) >= 1
    assert any("parse" in op.operation_id for op in executed_ops)

    # Verify available operations
    available_ops = [op for op in plan.operations if op.is_capability_available]
    assert len(available_ops) >= 2

    # Verify heavy neural models are marked unavailable due to 16GB memory constraint
    unavailable_ops = [op for op in plan.operations if op.status == "unavailable"]
    assert len(unavailable_ops) >= 1
    chandra_or_surya = next(
        op for op in unavailable_ops if "chandra" in op.operation_id or "surya" in op.operation_id or "marker" in op.operation_id
    )
    assert not chandra_or_surya.is_capability_available
    assert chandra_or_surya.status == "unavailable"
    assert chandra_or_surya.resource_requirements.get("compute") == "gpu_inference"
