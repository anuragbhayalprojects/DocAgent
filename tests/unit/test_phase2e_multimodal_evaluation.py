"""Physical Multimodal PDF Fixture and Evaluation Suite (Condition E).

Validates physical multimodal PDF files (raster scanned and mixed modality),
exact SHA-256 hashes, dataset registry integration, extraction service routing,
and end-to-end evaluation benchmark metrics.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from docagent.document_intelligence.extraction.models import ExtractionStatus
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.evaluation.dataset_registry import DatasetRegistry
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.scorers import (
    CompositeScorer,
    EvidenceIntegrityScorer,
    StructuredValueScorer,
    TableExtractionScorer,
)


@pytest.fixture
def dataset_dir() -> Path:
    return Path("tests/evaluation/datasets")


@pytest.fixture
def files_dir(dataset_dir: Path) -> Path:
    return dataset_dir / "files"


# =============================================================================
# 1. Dataset Manifest and Exact Hash Verification
# =============================================================================


def test_dataset_files_and_exact_sha256_hashes(dataset_dir: Path, files_dir: Path) -> None:
    """Verify that all files in dataset_financial_filings exist and match their SHA-256 hashes."""
    json_path = dataset_dir / "dataset_financial_filings.json"
    assert json_path.exists(), "Dataset manifest missing"

    data = json.loads(json_path.read_text(encoding="utf-8"))
    entries = data["entries"]
    assert len(entries) == 4, f"Expected 4 entries, found {len(entries)}"

    for entry in entries:
        file_path = dataset_dir / entry["file_path"]
        assert file_path.exists(), (
            f"Physical file missing for entry {entry['entry_id']}: {file_path}"
        )
        assert file_path.stat().st_size > 0, f"File is empty: {file_path}"

        computed_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
        assert entry["file_hash"] != "", f"file_hash is empty for entry {entry['entry_id']}"
        assert computed_hash == entry["file_hash"], (
            f"Hash mismatch for {entry['entry_id']} ({entry['filename']}): "
            f"computed {computed_hash} != manifest {entry['file_hash']}"
        )


# =============================================================================
# 2. Multimodal PDF Modality Detection
# =============================================================================


def test_physical_pdf_fixtures_modality_detection(files_dir: Path) -> None:
    """Verify PDFModalityDetector accurately classifies physical scanned and mixed PDFs."""
    scanned_pdf = files_dir / "scanned_balance_sheet_fy25.pdf"
    mixed_pdf = files_dir / "mixed_quarterly_filing_q3.pdf"

    assert scanned_pdf.exists()
    assert mixed_pdf.exists()

    # 1. Scanned Balance Sheet: 1 page, SCANNED modality
    scanned_res = PDFModalityDetector.inspect_pdf(scanned_pdf)
    assert scanned_res.is_valid_format is True
    assert scanned_res.is_readable is True
    assert scanned_res.page_count == 1
    assert scanned_res.modality == DocumentModality.SCANNED
    assert scanned_res.pages[0].modality == DocumentModality.SCANNED
    assert scanned_res.pages[0].has_images is True

    # 2. Mixed Quarterly Filing: 2 pages, MIXED modality
    mixed_res = PDFModalityDetector.inspect_pdf(mixed_pdf)
    assert mixed_res.is_valid_format is True
    assert mixed_res.is_readable is True
    assert mixed_res.page_count == 2
    assert mixed_res.modality == DocumentModality.MIXED
    assert mixed_res.pages[0].modality == DocumentModality.DIGITAL
    assert mixed_res.pages[1].modality == DocumentModality.SCANNED


# =============================================================================
# 3. Document Extraction Service Routing & Execution
# =============================================================================


def test_extraction_service_on_multimodal_fixtures(files_dir: Path, tmp_path: Path) -> None:
    """Verify DocumentExtractionService routes scanned and mixed PDFs to correct engines."""
    service = DocumentExtractionService()

    # 1. Extract pure scanned PDF
    scanned_pdf = files_dir / "scanned_balance_sheet_fy25.pdf"
    scanned_ext = service.extract_document(scanned_pdf, document_id="ext_scanned_001")
    assert scanned_ext.status == ExtractionStatus.SUCCESS
    assert scanned_ext.page_count == 1
    assert len(scanned_ext.pages) == 1
    page_s = scanned_ext.pages[0]
    assert page_s.modality == DocumentModality.SCANNED
    assert page_s.engine_name in ("tesseract", "mock_ocr", "MockOCRAdapter", "TesseractOCRAdapter")

    # 2. Extract mixed PDF (page 1 digital, page 2 scanned)
    mixed_pdf = files_dir / "mixed_quarterly_filing_q3.pdf"
    mixed_ext = service.extract_document(mixed_pdf, document_id="ext_mixed_001")
    assert mixed_ext.status == ExtractionStatus.SUCCESS
    assert mixed_ext.page_count == 2
    assert len(mixed_ext.pages) == 2
    page_m1 = mixed_ext.pages[0]
    assert page_m1.modality == DocumentModality.DIGITAL
    assert page_m1.engine_name in ("pypdfium2", "NativePDFParser", "native_pdf")
    page_m2 = mixed_ext.pages[1]
    assert page_m2.modality == DocumentModality.SCANNED
    assert page_m2.engine_name in ("tesseract", "mock_ocr", "MockOCRAdapter", "TesseractOCRAdapter")


# =============================================================================
# 4. End-to-End Dataset Evaluation with Ground Truth Scoring
# =============================================================================


def test_dataset_financial_filings_end_to_end_evaluation() -> None:
    """Run EvaluationRunner against dataset_financial_filings and verify scoring metrics."""
    registry = DatasetRegistry()
    dataset = registry.get_dataset("dataset_financial_filings")
    assert len(dataset.entries) == 4

    scorer = CompositeScorer(
        scorers=[
            TableExtractionScorer(),
            StructuredValueScorer(),
            EvidenceIntegrityScorer(),
        ],
        weights={"table": 0.35, "structured": 0.35, "evidence": 0.30},
    )
    runner = EvaluationRunner(scorer=scorer)

    # Evaluate dataset (self-consistency ground truth baseline)
    result = runner.evaluate_dataset(dataset)
    assert result.document_count == 4
    assert result.duration_seconds >= 0.0
    assert result.overall_score > 0.90, f"Expected >90% score, got {result.overall_score:.2%}"

    # Verify per-metric aggregations
    assert "table_detection_score" in result.metric_results
    assert result.metric_results["table_detection_score"].score >= 0.95
    assert "table_cell_accuracy" in result.metric_results
    assert result.metric_results["table_cell_accuracy"].score >= 0.95
    assert "value_extraction_f1" in result.metric_results
    assert result.metric_results["value_extraction_f1"].score >= 0.95
    assert "evidence_reference_validity" in result.metric_results
    assert result.metric_results["evidence_reference_validity"].score >= 0.95

    # Verify confusion matrix
    assert result.confusion_matrix is not None
    assert len(result.confusion_matrix.labels) >= 2
