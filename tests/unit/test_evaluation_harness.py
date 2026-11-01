"""Unit tests for Phase 2E Evaluation Harness, Scorers, Registry, Runner, and Tracker."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from docagent.evaluation.comparison import EvaluationComparator
from docagent.evaluation.dataset_registry import DatasetRegistry
from docagent.evaluation.evaluation_report import EvaluationReportGenerator
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.exceptions import DatasetNotFoundError, IncompatibleDatasetError
from docagent.evaluation.metrics import (
    calculate_cer,
    calculate_classification_metrics,
    calculate_structured_value_accuracy,
    calculate_table_cell_accuracy,
    calculate_text_completeness,
    calculate_wer,
    levenshtein_distance,
    validate_evidence_reference_format,
)
from docagent.evaluation.models import (
    DatasetEntry,
    EvaluationMetricResult,
    EvaluationResult,
    GroundTruth,
    GroundTruthTable,
    GroundTruthValue,
)
from docagent.evaluation.scorers import (
    ClassificationScorer,
    CompositeScorer,
    EvidenceIntegrityScorer,
    StructuredValueScorer,
    TableExtractionScorer,
    TextExtractionScorer,
)
from docagent.evaluation.tracking import RunTracker


# -----------------------------------------------------------------------------
# Metric Calculations Tests
# -----------------------------------------------------------------------------


def test_levenshtein_distance() -> None:
    """Verify minimum edit distance calculation."""
    assert levenshtein_distance("", "") == 0
    assert levenshtein_distance("apple", "apple") == 0
    assert levenshtein_distance("", "apple") == 5
    assert levenshtein_distance("apple", "") == 5
    assert levenshtein_distance("kitten", "sitting") == 3


def test_cer_and_wer_calculations() -> None:
    """Verify CER and WER metrics under identical, modified, and empty cases."""
    # Identical
    cer, cer_score = calculate_cer("Total Revenue: 500 Cr", "Total Revenue: 500 Cr")
    assert cer == 0.0
    assert cer_score == 1.0

    wer, wer_score = calculate_wer("Total Revenue: 500 Cr", "Total Revenue: 500 Cr")
    assert wer == 0.0
    assert wer_score == 1.0

    # Modified
    cer, cer_score = calculate_cer("Total Revenue: 500 Cr", "Total Revenue: 600 Cr")
    assert cer > 0.0
    assert cer_score < 1.0

    # Empty inputs
    assert calculate_cer("", "") == (0.0, 1.0)
    assert calculate_cer("abc", "") == (1.0, 0.0)
    assert calculate_wer("", "") == (0.0, 1.0)
    assert calculate_wer("abc def", "") == (1.0, 0.0)


def test_text_completeness() -> None:
    """Verify token overlap completeness."""
    ref = "Reliance Industries reported net profit of 15000 crore"
    hyp = "Reliance Industries reported net profit of 15000 crore and higher EBITDA"
    # All ref tokens present in hyp
    assert calculate_text_completeness(ref, hyp) == 1.0

    # Partial overlap
    hyp_partial = "Reliance Industries reported profit"
    comp = calculate_text_completeness(ref, hyp_partial)
    assert 0.0 < comp < 1.0

    # Empty reference
    assert calculate_text_completeness("", "some text") == 1.0


def test_classification_metrics() -> None:
    """Verify classification accuracy, macro F1, and confusion matrix."""
    refs = ["financial.annual_report", "financial.annual_report", "legal.contract"]
    hyps = ["financial.annual_report", "legal.contract", "legal.contract"]

    acc, prec, rec, f1, cm = calculate_classification_metrics(refs, hyps)
    assert acc == pytest.approx(2 / 3)
    assert 0.0 < prec <= 1.0
    assert 0.0 < rec <= 1.0
    assert 0.0 < f1 <= 1.0

    assert cm.labels == ["financial.annual_report", "legal.contract"]
    assert cm.matrix[0][0] == 1  # TP for annual report
    assert cm.matrix[0][1] == 1  # FN for annual report (predicted contract)
    assert cm.matrix[1][1] == 1  # TP for contract

    # Empty edge case
    acc_e, prec_e, rec_e, f1_e, cm_e = calculate_classification_metrics([], [])
    assert acc_e == 0.0
    assert cm_e.labels == []


def test_table_cell_accuracy() -> None:
    """Verify table cell accuracy with exact match and numeric formatting."""
    ref_rows = [
        ["Revenue", "1,500.00", "(250)"],
        ["Net Profit", "₹500.00", "12.5%"],
    ]
    hyp_rows = [
        ["Revenue", "1500", "-250.00"],
        ["Net profit", "500.0", "12.5%"],
    ]

    acc = calculate_table_cell_accuracy(ref_rows, hyp_rows)
    # All 6 cells match numerically or case-insensitively
    assert acc == 1.0

    # Mismatched rows
    bad_hyp = [["Revenue", "999.00", "0"]]
    acc_bad = calculate_table_cell_accuracy(ref_rows, bad_hyp)
    assert 0.0 < acc_bad < 1.0

    # Empty cases
    assert calculate_table_cell_accuracy([], []) == 1.0
    assert calculate_table_cell_accuracy(ref_rows, []) == 0.0


def test_structured_value_accuracy() -> None:
    """Verify precision, recall, and F1 on extracted structured values."""
    ref_values = [
        {"raw_text": "₹1,500 Cr", "normalized_value": 1500.0},
        {"raw_text": "Net Profit", "normalized_value": 450.0},
    ]
    hyp_values = [
        {"raw_text": "1500 Cr", "normalized_value": 1500.0},
        {"raw_text": "Net Profit", "normalized_value": 450.0},
        {"raw_text": "Extra Val", "normalized_value": 99.0},
    ]

    prec, rec, f1 = calculate_structured_value_accuracy(ref_values, hyp_values)
    assert prec == pytest.approx(2 / 3)
    assert rec == pytest.approx(1.0)
    assert f1 == pytest.approx(0.8)

    # Empty cases
    assert calculate_structured_value_accuracy([], []) == (1.0, 1.0, 1.0)
    assert calculate_structured_value_accuracy(ref_values, []) == (1.0, 0.0, 0.0)
    assert calculate_structured_value_accuracy([], hyp_values) == (0.0, 1.0, 0.0)


def test_validate_evidence_reference_format() -> None:
    """Verify ADR-0013 evidence citation format validation."""
    assert validate_evidence_reference_format("page:1#tbl_01") is True
    assert validate_evidence_reference_format("page:2#block_5") is True
    assert validate_evidence_reference_format("page:10#section-summary") is True
    assert validate_evidence_reference_format("page:3") is True

    # Invalid patterns
    assert validate_evidence_reference_format("") is False
    assert validate_evidence_reference_format("page:0#tbl_01") is False  # 1-indexed
    assert validate_evidence_reference_format("page:-1#tbl_01") is False
    assert validate_evidence_reference_format("invalid_format") is False
    assert validate_evidence_reference_format("page:abc#def") is False


# -----------------------------------------------------------------------------
# Scorers Tests
# -----------------------------------------------------------------------------


def test_domain_scorers_and_composite() -> None:
    """Verify individual domain scorers and CompositeScorer weighted aggregation."""
    entry = DatasetEntry(
        entry_id="test_entry_01",
        filename="test.pdf",
        category="financial",
        modality="digital",
        file_path="data/raw/test.pdf",
        file_hash="dummy_hash",
        ground_truth=GroundTruth(
            document_id="doc_01",
            primary_classification="financial.annual_report",
            full_text="Financial performance report for Fiscal Year 2025. Total revenue ₹500 Cr.",
            tables=[
                GroundTruthTable(
                    table_id="tbl_1",
                    headers=["Metric", "Value"],
                    rows=[["Revenue", "500 Cr"], ["Profit", "100 Cr"]],
                )
            ],
            values=[
                GroundTruthValue(
                    raw_text="500 Cr",
                    normalized_value=500.0,
                )
            ],
            evidence_refs=["page:1#tbl_1"],
        ),
    )

    candidate = {
        "primary_classification": "financial.annual_report",
        "full_text": "Financial performance report for Fiscal Year 2025. Total revenue ₹500 Cr.",
        "tables": [
            {
                "headers": ["Metric", "Value"],
                "rows": [["Revenue", "500 Cr"], ["Profit", "100 Cr"]],
            }
        ],
        "values": [
            {
                "field_name": "revenue",
                "raw_text": "500 Cr",
                "normalized_value": 500.0,
                "evidence_ref": "page:1#tbl_1",
            }
        ],
        "evidence_refs": ["page:1#tbl_1"],
    }

    text_scorer = TextExtractionScorer()
    class_scorer = ClassificationScorer()
    table_scorer = TableExtractionScorer()
    value_scorer = StructuredValueScorer()
    ev_scorer = EvidenceIntegrityScorer()

    text_results = text_scorer.score(entry, candidate)
    assert any(r.metric_name == "character_error_rate" and r.score == 1.0 for r in text_results)

    class_results = class_scorer.score(entry, candidate)
    assert class_results[0].score == 1.0

    table_results = table_scorer.score(entry, candidate)
    assert any(r.metric_name == "table_cell_accuracy" and r.score == 1.0 for r in table_results)

    value_results = value_scorer.score(entry, candidate)
    assert any(r.metric_name == "value_extraction_f1" and r.score == 1.0 for r in value_results)

    ev_results = ev_scorer.score(entry, candidate)
    assert ev_results[0].score == 1.0

    composite = CompositeScorer()
    all_results = composite.score_entry(entry, candidate)
    overall = composite.compute_overall_score(all_results)
    assert overall == pytest.approx(1.0)


# -----------------------------------------------------------------------------
# Dataset Registry Tests
# -----------------------------------------------------------------------------


def test_dataset_registry_loads_financial_filings() -> None:
    """Verify DatasetRegistry successfully loads tests/evaluation/datasets/."""
    registry = DatasetRegistry()
    datasets = registry.list_datasets()
    assert len(datasets) >= 1

    ds = registry.get_dataset("dataset_financial_filings")
    assert ds.dataset_id == "dataset_financial_filings"
    assert len(ds.entries) >= 2

    # Check first entry
    e1 = ds.entries[0]
    assert e1.entry_id == "doc_fin_001"
    assert Path(e1.file_path).exists()
    assert len(e1.file_hash) == 64  # valid SHA-256

    # Test not found
    with pytest.raises(DatasetNotFoundError):
        registry.get_dataset("non_existent_dataset")


# -----------------------------------------------------------------------------
# Evaluation Runner & Comparator Tests
# -----------------------------------------------------------------------------


def test_evaluation_runner_and_report_generator(tmp_path: Path) -> None:
    """Verify EvaluationRunner executes on registered dataset and produces EvaluationResult."""
    registry = DatasetRegistry()
    dataset = registry.get_dataset("dataset_financial_filings")

    runner = EvaluationRunner()
    # Using deterministic self-consistency evaluation (ground truth pass-through)
    result = runner.evaluate_dataset(dataset, run_id="test_run_01")

    assert result.run_id == "test_run_01"
    assert result.dataset_id == "dataset_financial_filings"
    assert result.document_count == len(dataset.entries)
    assert result.overall_score > 0.85
    assert result.confusion_matrix is not None
    assert "character_error_rate" in result.metric_results

    # Report Generator
    gen = EvaluationReportGenerator()
    result_with_warnings = result.model_copy(update={"warnings": ["Sample warning 1"]})
    md_report = gen.render_markdown(result_with_warnings)
    assert "# DocAgent Evaluation Report" in md_report
    assert "dataset_financial_filings" in md_report
    assert "Classification Confusion Matrix" in md_report
    assert "Warnings and Anomalies" in md_report
    assert "Sample warning 1" in md_report

    json_path = tmp_path / "eval_report.json"
    gen.export_json(result, json_path)
    assert json_path.exists()
    assert "overall_score" in json_path.read_text(encoding="utf-8")


def test_evaluation_comparator_and_regressions() -> None:
    """Verify EvaluationComparator detects improvements, regressions, and dataset compatibility."""
    metric_res_base = {
        "cer": EvaluationMetricResult(
            metric_name="cer",
            category="text",
            score=0.90,
            raw_value=0.10,
            interpretation="CER 90%",
        ),
        "f1": EvaluationMetricResult(
            metric_name="f1",
            category="structured",
            score=0.85,
            raw_value=0.85,
            interpretation="F1 85%",
        ),
    }
    metric_res_cand = {
        "cer": EvaluationMetricResult(
            metric_name="cer",
            category="text",
            score=0.95,
            raw_value=0.05,
            interpretation="CER 95%",
        ),  # improved (+0.05)
        "f1": EvaluationMetricResult(
            metric_name="f1",
            category="structured",
            score=0.80,
            raw_value=0.80,
            interpretation="F1 80%",
        ),  # regressed (-0.05)
    }

    base_result = EvaluationResult(
        run_id="run_base",
        dataset_id="test_ds",
        dataset_version="1.0.0",
        evaluated_at=datetime.now(UTC),
        duration_seconds=1.0,
        document_count=2,
        overall_score=0.875,
        metric_results=metric_res_base,
    )

    cand_result = EvaluationResult(
        run_id="run_cand",
        dataset_id="test_ds",
        dataset_version="1.0.0",
        evaluated_at=datetime.now(UTC),
        duration_seconds=1.1,
        document_count=2,
        overall_score=0.875,
        metric_results=metric_res_cand,
    )

    comparator = EvaluationComparator(regression_threshold=-0.02, improvement_threshold=0.02)
    comparison = comparator.compare(base_result, cand_result)

    assert len(comparison.improvements) == 1
    assert "cer: +5.00%" in comparison.improvements[0]
    assert len(comparison.regressions) == 1
    assert "f1: -5.00%" in comparison.regressions[0]

    # Test comparison markdown report
    gen = EvaluationReportGenerator()
    comp_md = gen.render_comparison_markdown(comparison)
    assert "# DocAgent Evaluation Comparison Report" in comp_md
    assert "REGRESSED" in comp_md
    assert "IMPROVED" in comp_md

    # Incompatible dataset error
    diff_dataset_result = cand_result.model_copy(update={"dataset_id": "other_ds"})
    with pytest.raises(IncompatibleDatasetError):
        comparator.compare(base_result, diff_dataset_result)


# -----------------------------------------------------------------------------
# Run Tracker Tests
# -----------------------------------------------------------------------------


def test_run_tracker_persistence(tmp_path: Path) -> None:
    """Verify RunTracker persists and retrieves evaluation runs with git commit hash."""
    tracker = RunTracker(store_dir=tmp_path)
    result = EvaluationResult(
        run_id="run_persist_01",
        dataset_id="test_ds",
        dataset_version="1.0.0",
        evaluated_at=datetime.now(UTC),
        duration_seconds=0.5,
        document_count=1,
        overall_score=0.95,
        metric_results={},
    )

    saved_path = tracker.save_evaluation_run(result)
    assert saved_path.exists()

    loaded = tracker.get_evaluation_run("run_persist_01")
    assert loaded is not None
    assert loaded.run_id == "run_persist_01"
    assert loaded.overall_score == 0.95

    # Check non-existent run
    assert tracker.get_evaluation_run("non_existent_run") is None

    # List runs
    runs = tracker.list_runs()
    assert "run_persist_01" in runs
