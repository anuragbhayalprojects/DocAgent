"""Targeted Regression and Acceptance Coverage Suite for Phase 2E Remediation.

Closes coverage gaps across Evaluation Scorers, Pipeline Factory, Stage Executor,
Evaluation Runner, and Exception hierarchies to guarantee >= 90% module coverage.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from docagent.document_intelligence.pipeline.exceptions import (
    MissingInputError,
)
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import (
    PipelineStageDefinition,
    StageCategory,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.exceptions import (
    DatasetNotFoundError,
    GroundTruthError,
    IncompatibleDatasetError,
    MetricCalculationError,
)
from docagent.evaluation.models import (
    DatasetEntry,
    EvaluationDataset,
    EvaluationMetricResult,
    GroundTruth,
    GroundTruthTable,
    GroundTruthValue,
)
from docagent.evaluation.scorers import (
    ClassificationScorer,
    CompositeScorer,
    EvidenceIntegrityScorer,
    StructuredValueScorer,
    TextExtractionScorer,
)
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolCategory, ToolMetadata
from docagent.tools.registry import ToolRegistry


class DummyCoverageTool(BaseTool):
    """Mock tool for testing retry, backoff, and timeouts."""

    def __init__(self, tool_id: str, side_effect: Any = None, result: dict[str, Any] | None = None):
        super().__init__(
            metadata=ToolMetadata(
                tool_id=tool_id,
                name=tool_id,
                category=ToolCategory.DOCUMENT_TOOLS,
                description="Dummy tool for testing",
            )
        )
        self.side_effect = side_effect
        self.result = result or {"success": True}
        self.invocation_count = 0

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        self.invocation_count += 1
        if isinstance(self.side_effect, list):
            effect = self.side_effect.pop(0)
            if isinstance(effect, Exception):
                raise effect
            return effect
        if isinstance(self.side_effect, Exception):
            raise self.side_effect
        return self.result


def test_scorers_candidate_formats_coverage() -> None:
    """Exercise dictionary and object candidate formats for all evaluation scorers."""
    entry = DatasetEntry(
        entry_id="e_cov_1",
        filename="test.pdf",
        category="financial",
        modality="digital",
        file_path="test.pdf",
        file_hash="hash1",
        ground_truth=GroundTruth(
            document_id="doc_cov_1",
            primary_classification="financial.annual_report",
            full_text="Sample report full text.",
            tables=[GroundTruthTable(table_id="tbl_1", rows=[["Col1", "Col2"]])],
            values=[GroundTruthValue(raw_text="500 Cr", normalized_value=500.0)],
            evidence_refs=["page:1#tbl_1", "page:1#sec_1"],
        ),
    )

    # 1. TextExtractionScorer candidate formats
    text_scorer = TextExtractionScorer()
    assert text_scorer.name == "text_extraction_scorer"
    assert text_scorer.category == "text"
    # dict with text_blocks
    r1 = text_scorer.score(entry, {"text_blocks": [{"text": "Sample"}, {"text": "report"}]})
    assert len(r1) == 3
    # dict with pages
    r2 = text_scorer.score(entry, {"pages": [{"text": "Sample report full text."}]})
    assert any(r.metric_name == "character_error_rate" and r.score == 1.0 for r in r2)
    # object with full_text
    obj_candidate = MagicMock()
    obj_candidate.full_text = "Sample report full text."
    r3 = text_scorer.score(entry, obj_candidate)
    assert any(r.metric_name == "character_error_rate" and r.score == 1.0 for r in r3)

    # 2. ClassificationScorer candidate formats
    class_scorer = ClassificationScorer()
    assert class_scorer.name == "classification_scorer"
    assert class_scorer.category == "classification"
    # dict with document_type
    assert class_scorer.score(entry, {"document_type": "annual_report"})[0].score == 0.0
    # dict with classification.primary_label
    assert (
        class_scorer.score(
            entry, {"classification": {"primary_label": {"taxonomy_id": "financial.annual_report"}}}
        )[0].score
        == 1.0
    )
    # object with primary_classification
    obj_class = MagicMock()
    obj_class.primary_classification = "financial.annual_report"
    assert class_scorer.score(entry, obj_class)[0].score == 1.0

    # 3. StructuredValueScorer candidate formats
    val_scorer = StructuredValueScorer()
    assert val_scorer.name == "structured_value_scorer"
    assert val_scorer.category == "structured"
    # dict with extracted_values
    val_res = val_scorer.score(
        entry, {"extracted_values": [{"raw_text": "500 Cr", "normalized_value": 500.0}]}
    )
    assert any(r.metric_name == "value_extraction_f1" and r.score == 1.0 for r in val_res)

    # 4. EvidenceIntegrityScorer with structure and figures
    ev_scorer = EvidenceIntegrityScorer()
    assert ev_scorer.name == "evidence_integrity_scorer"
    assert ev_scorer.category == "evidence"
    # Candidate with nested structure
    struct_candidate = {
        "structure": {
            "sections": [{"evidence_ref": "page:1#sec_1"}],
            "headings": [{"evidence_ref": "page:1#head_1"}],
            "clauses": [{"evidence_ref": "page:1#cl_1"}],
        },
        "figures": [{"evidence_ref": "page:1#fig_1"}],
    }
    ev_res = ev_scorer.score(entry, struct_candidate)
    assert ev_res[0].score == 1.0  # 4/4 valid evidence refs


def test_composite_scorer_edge_cases() -> None:
    """Verify CompositeScorer handles empty result lists and custom weight overrides."""
    comp = CompositeScorer(weights={"text": 0.5, "classification": 0.5})
    # Empty results
    assert comp.compute_overall_score([]) == 0.0

    # Non-empty results
    results = [
        EvaluationMetricResult(
            metric_name="cer",
            category="text",
            score=0.8,
            raw_value=0.8,
            interpretation="CER: 80.00%",
        ),
        EvaluationMetricResult(
            metric_name="acc",
            category="classification",
            score=1.0,
            raw_value=1.0,
            interpretation="Accuracy: 100.00%",
        ),
    ]
    score = comp.compute_overall_score(results)
    assert score == pytest.approx(0.9)


def test_pipeline_factory_coverage() -> None:
    """Verify PipelineFactory error handling for missing and invalid pipeline definitions."""
    factory = PipelineFactory()
    # Missing pipeline ID raises KeyError
    with pytest.raises(KeyError, match="not found"):
        factory.get_pipeline("completely_non_existent_pipeline_id")

    # Missing directory returns 0
    assert factory.load_from_directory("completely_non_existent_directory_xyz") == 0

    # Non-existent file raises FileNotFoundError
    with pytest.raises(FileNotFoundError):
        factory.load_from_file("completely_non_existent_file_xyz.yaml")


def test_stage_executor_retries_and_exponential_backoff() -> None:
    """Verify StageExecutor retries transient errors with backoff before succeeding."""
    registry = ToolRegistry()
    dummy_tool = DummyCoverageTool(
        "flaky_tool",
        side_effect=[
            RuntimeError("Transient network failure"),
            {"result": "success_after_retry"},
        ],
    )
    registry.register(dummy_tool)
    engine = ToolExecutionEngine(registry)

    executor = StageExecutor(engine, stage_registry=StageRegistry())
    stage_def = PipelineStageDefinition(
        stage_id="flaky_stage",
        name="Flaky Stage",
        stage_category=StageCategory.LAYOUT,
        tool_id="flaky_tool",
        retry_limit=2,
    )
    ctx = PipelineContext()
    exec_res = executor.execute_stage(stage_def, ctx)

    assert exec_res.status == StageStatus.COMPLETED
    assert exec_res.retry_count == 1
    assert dummy_tool.invocation_count == 2


def test_stage_executor_missing_input_error() -> None:
    """Verify StageExecutor fails immediately when required input is missing."""
    registry = ToolRegistry()
    registry.register(DummyCoverageTool("tool_req"))
    engine = ToolExecutionEngine(registry)

    executor = StageExecutor(engine, stage_registry=StageRegistry())
    stage_def = PipelineStageDefinition(
        stage_id="stg_req",
        name="Required Input Stage",
        stage_category=StageCategory.INGESTION,
        tool_id="tool_req",
        required_inputs=["mandatory_document_path"],
    )
    ctx = PipelineContext()  # Empty context missing mandatory_document_path
    with pytest.raises(MissingInputError, match="missing required inputs"):
        executor.execute_stage(stage_def, ctx)


def test_evaluation_runner_candidate_fn_and_pipeline() -> None:
    """Verify EvaluationRunner supports candidate functions and handles execution exceptions."""
    entry = DatasetEntry(
        entry_id="e_run_1",
        filename="test.pdf",
        category="financial",
        modality="digital",
        file_path="test.pdf",
        file_hash="hash1",
        ground_truth=GroundTruth(
            document_id="doc_1",
            primary_classification="financial.annual_report",
            full_text="Annual report text",
        ),
    )
    dataset = EvaluationDataset(
        dataset_id="ds_test",
        version="1.0.0",
        name="Test DS",
        description="Test",
        category="financial",
        entries=[entry],
    )

    runner = EvaluationRunner()

    # 1. Candidate function returning ground truth
    res1 = runner.evaluate_dataset(dataset, candidate_fn=lambda e: e.ground_truth)
    assert res1.overall_score == 1.0

    # 2. Candidate function raising an exception
    def failing_fn(e: DatasetEntry) -> Any:
        raise ValueError("Simulated candidate failure")

    res2 = runner.evaluate_dataset(dataset, candidate_fn=failing_fn)
    assert len(res2.warnings) > 0
    assert "Simulated candidate failure" in res2.warnings[0]


def test_evaluation_exceptions_string_representation() -> None:
    """Verify exception classes in docagent.evaluation.exceptions."""
    e1 = DatasetNotFoundError("dataset_123")
    assert "dataset_123" in str(e1)

    e2 = IncompatibleDatasetError("dataset_123", {"reason": "mismatch"})
    assert "dataset_123" in str(e2)

    e3 = MetricCalculationError("Computation error", "cer")
    assert "Computation error" in str(e3)
    assert e3.metric_name == "cer"

    e4 = GroundTruthError("Ground truth corrupt")
    assert "Ground truth corrupt" in str(e4)
