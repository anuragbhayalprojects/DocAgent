"""DocAgent Evaluation Harness and Benchmarking Module (Phase 2E).

Exports evaluation models, metrics, scorers, runners, comparisons, and tracking.
"""

from docagent.evaluation.comparison import EvaluationComparator, EvaluationComparisonReport
from docagent.evaluation.dataset_registry import DatasetRegistry
from docagent.evaluation.evaluation_report import EvaluationReportGenerator
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.exceptions import (
    DatasetNotFoundError,
    EvaluationError,
    GroundTruthError,
    IncompatibleDatasetError,
    MetricCalculationError,
)
from docagent.evaluation.metrics import (
    calculate_cer,
    calculate_classification_metrics,
    calculate_structured_value_accuracy,
    calculate_table_cell_accuracy,
    calculate_text_completeness,
    calculate_wer,
    validate_evidence_reference_format,
)
from docagent.evaluation.models import (
    ConfusionMatrix,
    DatasetEntry,
    EvaluationDataset,
    EvaluationMetricResult,
    EvaluationResult,
    GroundTruth,
    GroundTruthEntity,
    GroundTruthTable,
    GroundTruthValue,
)
from docagent.evaluation.scorers import (
    BaseScorer,
    ClassificationScorer,
    CompositeScorer,
    EvidenceIntegrityScorer,
    StructuredValueScorer,
    TableExtractionScorer,
    TextExtractionScorer,
)
from docagent.evaluation.tracking import RunTracker

__all__ = [
    "BaseScorer",
    "ClassificationScorer",
    "CompositeScorer",
    "ConfusionMatrix",
    "DatasetEntry",
    "DatasetNotFoundError",
    "DatasetRegistry",
    "EvaluationComparator",
    "EvaluationComparisonReport",
    "EvaluationDataset",
    "EvaluationError",
    "EvaluationMetricResult",
    "EvaluationReportGenerator",
    "EvaluationResult",
    "EvaluationRunner",
    "EvidenceIntegrityScorer",
    "GroundTruth",
    "GroundTruthEntity",
    "GroundTruthError",
    "GroundTruthTable",
    "GroundTruthValue",
    "IncompatibleDatasetError",
    "MetricCalculationError",
    "RunTracker",
    "StructuredValueScorer",
    "TableExtractionScorer",
    "TextExtractionScorer",
    "calculate_cer",
    "calculate_classification_metrics",
    "calculate_structured_value_accuracy",
    "calculate_table_cell_accuracy",
    "calculate_text_completeness",
    "calculate_wer",
    "validate_evidence_reference_format",
]
