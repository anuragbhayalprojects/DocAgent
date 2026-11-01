"""Pydantic Request and Response Schemas for DocAgent REST API (Phase 2E).

Provides strongly-typed schemas for pipeline execution, definitions, stage results,
cancellation, evaluation runs, benchmarks, and two-pane workspace viewer payloads.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SubmitPipelineRequest(BaseModel):
    """Payload for submitting a document intelligence pipeline execution."""

    model_config = ConfigDict(frozen=True)

    pipeline_id: str = Field(
        default="standard_document_pipeline", description="ID of pipeline definition"
    )
    source_path: str = Field(
        description="Relative or absolute path within workspace to input document"
    )
    recipe_id: str | None = Field(default=None, description="Optional task recipe identifier")
    task_id: str | None = Field(default=None, description="Optional Agent Core task correlation ID")
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Custom execution parameters"
    )


class StageResultResponse(BaseModel):
    """Stage-level execution outcome and telemetry."""

    model_config = ConfigDict(frozen=True)

    stage_id: str
    stage_name: str
    status: str
    duration_seconds: float
    tool_id: str | None = None
    output_keys: list[str] = Field(default_factory=list)
    error_message: str | None = None


class PipelineExecutionResponse(BaseModel):
    """Status and summary payload for an executed or running pipeline."""

    model_config = ConfigDict(frozen=True)

    execution_id: str
    pipeline_id: str
    pipeline_version: str
    status: str
    document_id: str | None = None
    duration_seconds: float = 0.0
    stages: list[StageResultResponse] = Field(default_factory=list)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CancelExecutionRequest(BaseModel):
    """Payload for cancelling a running pipeline execution."""

    model_config = ConfigDict(frozen=True)

    execution_id: str
    reason: str | None = Field(default="User requested cancellation")


class CancelExecutionResponse(BaseModel):
    """Outcome of cancellation request."""

    model_config = ConfigDict(frozen=True)

    execution_id: str
    cancelled: bool
    message: str


class ListPipelinesResponse(BaseModel):
    """Catalog listing of registered pipeline definitions."""

    model_config = ConfigDict(frozen=True)

    pipelines: list[dict[str, Any]]
    total_count: int


class SubmitEvaluationRequest(BaseModel):
    """Payload for launching an evaluation run against a benchmark dataset."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str = Field(
        description="Target dataset identifier e.g. 'dataset_financial_filings'"
    )
    pipeline_id: str | None = Field(default=None, description="Optional pipeline to evaluate")


class EvaluationResponse(BaseModel):
    """Summary of completed evaluation run."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    dataset_id: str
    overall_score: float
    duration_seconds: float
    document_count: int
    metric_results: dict[str, Any]
    confusion_matrix: dict[str, Any] | None = None


class SubmitBenchmarkRequest(BaseModel):
    """Payload for running a throughput and latency benchmark."""

    model_config = ConfigDict(frozen=True)

    pipeline_id: str = Field(default="pdf_extraction_pipeline")
    iterations: int = Field(ge=1, default=1)
    profiles: list[str] = Field(default_factory=lambda: ["digital", "scanned", "table_heavy"])


class BenchmarkResponse(BaseModel):
    """Summary of benchmark timing and resource performance."""

    model_config = ConfigDict(frozen=True)

    benchmark_id: str
    pipeline_id: str
    overall_pages_per_second: float
    total_duration_seconds: float
    latency_distribution: dict[str, Any]
    per_document_results: list[dict[str, Any]]


# --- Two-Pane Workspace View Models ---


class WorkspaceLeftPane(BaseModel):
    """Original document visual presentation in the left pane."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    filename: str
    page_count: int
    modality: str
    pages: list[dict[str, Any]] = Field(
        default_factory=list, description="Page dimensions and preview paths"
    )


class WorkspaceRightPane(BaseModel):
    """Extracted text, tables, numbers, and findings in the right pane."""

    model_config = ConfigDict(frozen=True)

    sections: list[dict[str, Any]] = Field(default_factory=list)
    tables: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class WorkspaceViewResponse(BaseModel):
    """Consolidated payload driving the two-pane DocAgent workspace UI."""

    model_config = ConfigDict(frozen=True)

    execution_id: str
    status: str
    stage_statuses: dict[str, str] = Field(default_factory=dict)
    left_pane: WorkspaceLeftPane
    right_pane: WorkspaceRightPane
    available_deliverables: list[str] = Field(default_factory=list)
