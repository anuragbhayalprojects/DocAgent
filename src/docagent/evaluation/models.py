"""Domain Models for Evaluation Harness and Metric Scoring (Phase 2E).

Defines evaluation datasets, ground-truth schemas, metric results, confusion matrices,
and evaluation execution reports.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class GroundTruthTable(BaseModel):
    """Ground-truth tabular structure."""

    model_config = ConfigDict(frozen=True)

    table_id: str = Field(default="tbl_gt_01")
    page_number: int = Field(ge=1, default=1)
    headers: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)


class GroundTruthEntity(BaseModel):
    """Ground-truth extracted entity."""

    model_config = ConfigDict(frozen=True)

    name: str
    entity_type: str
    page_number: int = Field(ge=1, default=1)


class GroundTruthValue(BaseModel):
    """Ground-truth extracted structured value."""

    model_config = ConfigDict(frozen=True)

    raw_text: str
    normalized_value: float | int | str
    unit: str | None = None
    currency: str | None = None
    page_number: int = Field(ge=1, default=1)


class GroundTruth(BaseModel):
    """Grounded reference benchmark data for evaluating document intelligence capabilities."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_count: int = Field(ge=1, default=1)
    modality: str = Field(default="digital")  # digital, scanned, mixed
    primary_classification: str = Field(default="financial.annual_report")
    secondary_classifications: list[str] = Field(default_factory=list)
    full_text: str = Field(default="")
    sections: list[str] = Field(default_factory=list)
    tables: list[GroundTruthTable] = Field(default_factory=list)
    entities: list[GroundTruthEntity] = Field(default_factory=list)
    values: list[GroundTruthValue] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DatasetEntry(BaseModel):
    """Individual document entry in an evaluation dataset."""

    model_config = ConfigDict(frozen=True)

    entry_id: str
    filename: str
    file_path: str
    file_hash: str
    category: str  # financial, legal, audit, corporate, scanned, multi_page
    modality: str  # digital, scanned, mixed
    ground_truth: GroundTruth
    description: str = ""
    license: str = "Synthetic/Public Domain"
    limitations: list[str] = Field(default_factory=list)


class EvaluationDataset(BaseModel):
    """Versioned collection of evaluation document entries."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    version: str = "1.0.0"
    name: str
    description: str
    category: str
    entries: list[DatasetEntry] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EvaluationMetricResult(BaseModel):
    """Individual calculated metric score and supporting details."""

    model_config = ConfigDict(frozen=True)

    metric_name: str
    category: str  # identification, classification, text, table, structured, evidence, reliability
    score: float = Field(ge=0.0, le=1.0, description="Normalized score between 0.0 and 1.0")
    raw_value: float = Field(description="Unnormalized raw metric e.g. CER value or error count")
    interpretation: str
    sample_count: int = Field(ge=0, default=1)
    details: dict[str, Any] = Field(default_factory=dict)


class ConfusionMatrix(BaseModel):
    """Multiclass confusion matrix for document classification evaluation."""

    model_config = ConfigDict(frozen=True)

    labels: list[str]
    matrix: list[list[int]]  # matrix[actual_idx][predicted_idx]
    precision_per_class: dict[str, float] = Field(default_factory=dict)
    recall_per_class: dict[str, float] = Field(default_factory=dict)
    f1_per_class: dict[str, float] = Field(default_factory=dict)


class EvaluationResult(BaseModel):
    """Aggregate evaluation report across a dataset or capability test."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    dataset_id: str
    dataset_version: str
    pipeline_id: str | None = None
    pipeline_version: str | None = None
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    duration_seconds: float = Field(ge=0.0, default=0.0)
    document_count: int = Field(ge=0, default=0)
    overall_score: float = Field(ge=0.0, le=1.0, default=0.0)
    metric_results: dict[str, EvaluationMetricResult] = Field(default_factory=dict)
    confusion_matrix: ConfusionMatrix | None = None
    entry_scores: dict[str, dict[str, float]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    environment: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
