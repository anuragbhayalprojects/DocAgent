"""Unit tests for PageFidelityValidator (Stage 3)."""

from __future__ import annotations

import pytest

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedTable,
    ExtractionMethod,
    TableCell,
)
from docagent.document_intelligence.processors.reconciliation import SequenceElement
from docagent.document_intelligence.validation.fidelity_validator import (
    PageFidelityValidator,
)


def test_fidelity_validator_empty_page():
    validator = PageFidelityValidator()
    report = validator.validate(
        page_number=1,
        sequence_elements=[],
        native_blocks=[],
        native_tables=[],
    )
    assert report.page_number == 1
    assert report.overall_score == 1.0
    assert not report.requires_human_review


def test_fidelity_validator_high_fidelity():
    validator = PageFidelityValidator()

    bbox1 = BoundingBox(l=50.0, b=700.0, r=300.0, t=750.0)
    bbox2 = BoundingBox(l=50.0, b=650.0, r=500.0, t=690.0)

    native_blocks = [
        ExtractedBlock(
            block_id="b1",
            page_number=1,
            block_type=BlockType.HEADING,
            text="Executive Summary",
            bbox=bbox1,
            reading_order=1,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=0.98,
        ),
        ExtractedBlock(
            block_id="b2",
            page_number=1,
            block_type=BlockType.PARAGRAPH,
            text="The company achieved strong revenue growth across all key segments during the fiscal year.",
            bbox=bbox2,
            reading_order=2,
            extraction_method=ExtractionMethod.NATIVE_PDF,
            confidence=0.95,
        ),
    ]

    seq = [
        SequenceElement(
            element_id="seq_1",
            element_type="heading",
            reading_order=1,
            text="Executive Summary",
            bounding_box=bbox1.model_dump(),
            confidence=0.98,
        ),
        SequenceElement(
            element_id="seq_2",
            element_type="paragraph",
            reading_order=2,
            text="The company achieved strong revenue growth across all key segments during the fiscal year.",
            bounding_box=bbox2.model_dump(),
            confidence=0.95,
        ),
    ]

    report = validator.validate(
        page_number=1,
        sequence_elements=seq,
        native_blocks=native_blocks,
        native_tables=[],
    )

    assert report.overall_score >= 0.90
    assert report.content_completeness.score == 1.0
    assert report.reading_order.score == 1.0
    assert report.source_mapping.score == 1.0
    assert not report.requires_human_review


def test_fidelity_validator_with_table_discrepancy():
    validator = PageFidelityValidator()

    table = ExtractedTable(
        table_id="tbl_1",
        page_number=1,
        bbox=BoundingBox(l=50.0, b=400.0, r=550.0, t=600.0),
        row_count=10,
        col_count=4,
        cells=[],
    )

    report = validator.validate(
        page_number=1,
        sequence_elements=[],
        native_blocks=[],
        native_tables=[table],
    )

    assert report.table_reconstruction.score == 0.0
    assert len(report.missing_elements) > 0
    assert report.requires_human_review
