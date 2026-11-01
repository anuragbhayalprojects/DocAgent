"""Strongly-typed Domain Models for Document Intelligence Pipelines (Phase 2E).

Defines lifecycle statuses, stage definitions, pipeline topologies, execution
contexts, artifacts, error metadata, and metrics.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PipelineStatus(StrEnum):
    """Execution status of an overall document intelligence pipeline."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class StageStatus(StrEnum):
    """Execution status of an individual pipeline stage."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class StageCategory(StrEnum):
    """Functional categorization of logical pipeline stages."""

    INGESTION = "ingestion"
    IDENTIFICATION = "identification"
    MODALITY = "modality"
    PARSING = "parsing"
    OCR = "ocr"
    LAYOUT = "layout"
    UNDERSTANDING = "understanding"
    CLASSIFICATION = "classification"
    CANONICALIZATION = "canonicalization"
    VALIDATION = "validation"
    TRANSFORMATION = "transformation"
    REPORTING = "reporting"
    EXPORT = "export"


class StageCondition(BaseModel):
    """Declarative conditional evaluation rule for dynamic stage activation."""

    model_config = ConfigDict(frozen=True)

    field: str = Field(description="Context key to evaluate, e.g. 'modality', 'detected_format'")
    operator: str = Field(
        default="equals",
        description="Operator: 'equals', 'not_equals', 'in', 'not_in', 'is_true', 'is_false'",
    )
    value: Any = Field(default=None, description="Expected value or set of values")

    def evaluate(self, context_values: dict[str, Any]) -> bool:
        """Evaluate condition against current pipeline context dictionary."""
        actual = context_values.get(self.field)
        op = self.operator.lower()
        if op == "equals":
            return bool(actual == self.value)
        if op == "not_equals":
            return bool(actual != self.value)
        if op == "in":
            return actual in self.value if self.value is not None else False
        if op == "not_in":
            return actual not in self.value if self.value is not None else True
        if op == "is_true":
            return bool(actual) is True
        if op == "is_false":
            return bool(actual) is False
        return True


class PipelineStageDefinition(BaseModel):
    """Specification of an individual pipeline stage."""

    model_config = ConfigDict(frozen=True)

    stage_id: str = Field(description="Unique identifier for the stage within the pipeline")
    name: str = Field(description="Human-readable stage title")
    stage_category: StageCategory = Field(description="Functional category")
    tool_id: str = Field(description="Governed tool identifier registered in ToolRegistry")
    required_inputs: list[str] = Field(
        default_factory=list, description="Keys that must exist in PipelineContext"
    )
    optional_inputs: list[str] = Field(
        default_factory=list, description="Optional keys read from PipelineContext"
    )
    output_keys: list[str] = Field(
        default_factory=list, description="Keys populated into PipelineContext upon completion"
    )
    dependencies: list[str] = Field(
        default_factory=list, description="Stage IDs that must succeed prior to execution"
    )
    timeout_seconds: float = Field(default=60.0, gt=0.0, description="Stage execution timeout")
    retry_limit: int = Field(default=2, ge=0, description="Maximum retry attempts on failure")
    optional: bool = Field(
        default=False,
        description="Whether failure allows pipeline to continue as PARTIALLY_COMPLETED",
    )
    condition: StageCondition | None = Field(
        default=None, description="Optional dynamic execution condition"
    )
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Default parameter overrides passed to the tool"
    )


class PipelineDefinition(BaseModel):
    """Declarative specification of a complete document intelligence pipeline."""

    model_config = ConfigDict(frozen=True)

    pipeline_id: str = Field(
        description="Unique pipeline identifier, e.g. 'standard_document_pipeline'"
    )
    version: str = Field(default="1.0.0", description="Semantic version string")
    name: str = Field(description="Display title of pipeline")
    description: str = Field(description="Scope and purpose of this pipeline")
    applicable_modalities: list[str] = Field(
        default_factory=lambda: ["digital", "scanned", "mixed"],
        description="Document modalities supported by this pipeline",
    )
    applicable_doc_types: list[str] = Field(
        default_factory=list,
        description="Specific document types supported, or empty for all",
    )
    stages: list[PipelineStageDefinition] = Field(
        description="Ordered or DAG-connected stages forming the pipeline"
    )
    required_inputs: list[str] = Field(
        default_factory=lambda: ["source_path"],
        description="Initial inputs required to execute the pipeline",
    )
    expected_outputs: list[str] = Field(
        default_factory=list, description="Primary deliverable keys produced"
    )
    failure_policy: str = Field(
        default="fail_fast",
        description="Policy on stage failure: 'fail_fast' or 'continue_on_optional'",
    )


class PipelineArtifact(BaseModel):
    """Metadata representing an artifact produced during pipeline execution."""

    model_config = ConfigDict(frozen=True)

    artifact_id: str = Field(description="Unique artifact ID")
    artifact_type: str = Field(description="Type: cdo, report, csv, xlsx, json, image")
    storage_path: str = Field(description="Workspace-relative or normalized storage path")
    content_hash: str = Field(description="SHA-256 hash of artifact content")
    file_size_bytes: int = Field(ge=0, default=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class StageExecution(BaseModel):
    """Execution telemetry and outcome for a single pipeline stage."""

    model_config = ConfigDict(frozen=True)

    stage_id: str = Field(description="Stage ID executed")
    stage_name: str = Field(description="Stage display name")
    status: StageStatus = Field(default=StageStatus.PENDING)
    start_time: datetime | None = Field(default=None)
    end_time: datetime | None = Field(default=None)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    retry_count: int = Field(default=0, ge=0)
    tool_id: str | None = Field(default=None)
    input_keys: list[str] = Field(default_factory=list)
    output_keys: list[str] = Field(default_factory=list)
    error_message: str | None = Field(default=None)
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PipelineMetrics(BaseModel):
    """Aggregate performance and resource metrics for a pipeline run."""

    model_config = ConfigDict(frozen=True)

    total_duration_seconds: float = Field(default=0.0, ge=0.0)
    stage_durations: dict[str, float] = Field(default_factory=dict)
    stages_completed: int = Field(default=0, ge=0)
    stages_skipped: int = Field(default=0, ge=0)
    stages_failed: int = Field(default=0, ge=0)
    peak_memory_mb: float | None = Field(default=None)


class PipelineExecution(BaseModel):
    """Comprehensive result artifact of a pipeline execution."""

    model_config = ConfigDict(frozen=True)

    execution_id: str = Field(description="Unique execution ID e.g. 'pipe_exec_12345'")
    pipeline_id: str = Field(description="Pipeline definition ID")
    pipeline_version: str = Field(description="Pipeline definition version")
    task_id: str | None = Field(default=None, description="Optional Agent Core task ID")
    document_id: str | None = Field(default=None, description="Primary document ID")
    input_file_hash: str | None = Field(default=None, description="Source document SHA-256")
    status: PipelineStatus = Field(default=PipelineStatus.PENDING)
    start_time: datetime | None = Field(default=None)
    end_time: datetime | None = Field(default=None)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    stages: list[StageExecution] = Field(default_factory=list)
    artifacts: dict[str, PipelineArtifact] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metrics: PipelineMetrics = Field(default_factory=PipelineMetrics)
    metadata: dict[str, Any] = Field(default_factory=dict)
