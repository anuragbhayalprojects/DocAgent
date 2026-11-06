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


# --- End-to-End Application API Models ---


class DocumentUploadResponse(BaseModel):
    """Metadata response returned upon successful document upload and initial inspection."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    filename: str
    content_hash: str
    file_size_bytes: int
    page_count: int
    storage_path: str
    modality: str
    cdo_available: bool = False
    uploaded_at: str


class DocumentMetadataResponse(BaseModel):
    """Document record status and metadata."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    filename: str
    content_hash: str
    file_size_bytes: int
    page_count: int
    modality: str
    domain: str | None = None
    document_type: str | None = None
    has_cdo: bool = False


class DocumentListResponse(BaseModel):
    """List of registered and discovered documents in library."""

    model_config = ConfigDict(frozen=True)

    documents: list[DocumentMetadataResponse] = Field(default_factory=list)
    total: int = 0


class DocumentPageRenderResponse(BaseModel):
    """Rendered page visual metadata and base64 payload."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int
    width_pts: float
    height_pts: float
    dpi: int
    image_data_base64: str | None = None
    image_path: str | None = None


class ExtractedPageContent(BaseModel):
    """Detailed page-level content for synchronized page inspection."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    width_pts: float = 595.28
    height_pts: float = 841.89
    page_type: str = "body"
    sections: list[dict[str, Any]] = Field(default_factory=list)
    tables: list[dict[str, Any]] = Field(default_factory=list)
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    headings: list[str] = Field(default_factory=list)
    paragraphs: list[str] = Field(default_factory=list)
    headers: list[str] = Field(default_factory=list)
    footers: list[str] = Field(default_factory=list)
    figures: list[dict[str, Any]] = Field(default_factory=list)
    raw_text: str = ""
    raw_markdown: str = ""
    geometry: dict[str, Any] | None = None
    layout_regions: list[dict[str, Any]] = Field(default_factory=list)
    visual_hierarchy: dict[str, Any] | None = None
    page_classification: dict[str, Any] | None = None
    processing_plan: dict[str, Any] | None = None
    quality_assessment: dict[str, Any] | None = None
    ruling_lines: list[dict[str, Any]] = Field(default_factory=list)
    reconciled_sequence: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Strict sequential element list for structural reconstruction",
    )
    reconciliation_audit: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Multi-processor agreement scores and rationales",
    )
    routing_decision: dict[str, Any] | None = None
    processor_outputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Individual processor outputs for comparative inspection",
    )
    fidelity_report: dict[str, Any] | None = Field(
        default=None,
        description="Quantitative structural fidelity report for reconstructed page",
    )


class PageLayoutResponse(BaseModel):
    """Detailed visual layout analysis result for a page."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int
    geometry: dict[str, Any]
    regions: list[dict[str, Any]] = Field(default_factory=list)
    ruling_lines: list[dict[str, Any]] = Field(default_factory=list)
    visual_hierarchy: dict[str, Any] = Field(default_factory=dict)


class PagePlanResponse(BaseModel):
    """Detailed processing plan for a page based on layout and capability discovery."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int
    primary_type: str
    detected_characteristics: list[str] = Field(default_factory=list)
    quality_deficiencies: list[str] = Field(default_factory=list)
    operations: list[dict[str, Any]] = Field(default_factory=list)
    available_operations_count: int = 0
    unavailable_operations_count: int = 0
    plan_confidence: float = 1.0


class PageProcessorComparisonResponse(BaseModel):
    """Comparative multi-processor extraction results and reconciliation audit for a page."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int
    routing_decision: dict[str, Any]
    processors: dict[str, dict[str, Any]] = Field(default_factory=dict)
    reconciled_sequence: list[dict[str, Any]] = Field(default_factory=list)
    audit_entries: list[dict[str, Any]] = Field(default_factory=list)
    agreement_percentage: float = 1.0
    ruling_lines_count: int = 0


class ExtractedContentResponse(BaseModel):
    """Complete extracted document intelligence in both structured and raw modes."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    filename: str
    page_count: int
    sections: list[dict[str, Any]] = Field(default_factory=list)
    tables: list[dict[str, Any]] = Field(default_factory=list)
    pages: list[ExtractedPageContent] = Field(default_factory=list)
    raw_markdown: str = ""
    raw_json: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)


class AgentTaskSubmissionRequest(BaseModel):
    """User objective entry for submitting an autonomous agent task."""

    model_config = ConfigDict(frozen=True)

    objective_description: str = Field(..., min_length=1)
    document_ids: list[str] = Field(default_factory=list)
    deliverable_format: str | None = Field(default="json")
    parameters: dict[str, Any] = Field(default_factory=dict)


class AgentTaskSubmissionResponse(BaseModel):
    """Acknowledgment of task creation in Agent Core."""

    model_config = ConfigDict(frozen=True)

    task_id: str
    status: str
    objective: str
    document_ids: list[str] = Field(default_factory=list)
    created_at: str


class AgentTaskStatusResponse(BaseModel):
    """Status, progress, and execution milestones of an Agent Core task."""

    model_config = ConfigDict(frozen=True)

    task_id: str
    status: str
    progress_percent: float = 0.0
    steps: list[dict[str, Any]] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    errors: list[str] = Field(default_factory=list)


class DocumentChatCitation(BaseModel):
    """Verifiable source reference linking an agent answer to an exact document location."""

    model_config = ConfigDict(frozen=True)

    citation_id: str
    page_number: int
    bounding_box: dict[str, Any] | None = None  # {'l': float, 'b': float, 'r': float, 't': float}
    source_text: str
    element_type: str = "text_block"  # 'section', 'table', 'text_block'
    element_id: str | None = None
    confidence: float | None = None


class DocumentChatRequest(BaseModel):
    """Conversational question submitted against an ingested document."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    question: str = Field(..., min_length=1)
    history: list[dict[str, str]] = Field(default_factory=list)


class DocumentChatResponse(BaseModel):
    """Document-aware chatbot response grounded in full-document CDO context."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    question: str
    answer: str
    citations: list[DocumentChatCitation] = Field(default_factory=list)
    relevant_sections: list[str] = Field(default_factory=list)
    relevant_tables: list[str] = Field(default_factory=list)
    confidence: float = 1.0
    mode: str = "deterministic_grounded"


class DocumentResolveElementResponse(BaseModel):
    """Result of mapping a visual coordinate (page, x%, y%) back to a CDO element (Direction B)."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int
    x_pct: float
    y_pct: float
    resolved: bool
    element_type: str | None = None  # 'section', 'table', 'table_cell', 'text_block'
    element_id: str | None = None
    title_or_preview: str | None = None
    bounding_box: dict[str, Any] | None = None
    # {'row': int, 'col': int, 'text': str, 'cell_id': str | None}
    cell: dict[str, Any] | None = None
    candidates_count: int = 0
    is_ambiguous: bool = False


class ModelInfoItem(BaseModel):
    """Metadata for a registered AI model in the gateway."""

    model_config = ConfigDict(frozen=True)

    model_id: str
    provider: str
    capabilities: list[str] = Field(default_factory=list)
    context_window_tokens: int = 8192
    supports_vision: bool = False
    supports_structured_output: bool = True
    status: str = "AVAILABLE"
    installation_status: str = "INSTALLED"
    compatibility_status: str = "SUPPORTED"
    activation_status: str = "ENABLED"
    runtime_status: str = "UNLOADED"
    execution_status: str = "IDLE"
    is_active: bool = True
    lifecycle_state: str = "AVAILABLE"
    capability_evaluations: dict[str, str] = Field(default_factory=dict)
    aliases: list[str] = Field(default_factory=list)
    is_local: bool = True
    priority_rank: int = 100
    description: str = ""


class ModelListResponse(BaseModel):
    """List of registered models available through the DocAgent Model Gateway."""

    model_config = ConfigDict(frozen=True)

    models: list[ModelInfoItem]
    default_provider: str = "ollama"
    active_profile: str = "local_balanced"
    primary_llm: str = "qwen2.5:7b-instruct"
    available_profiles: list[str] = Field(default_factory=list)
    count: int = 0


class SwitchModelProfileRequest(BaseModel):
    """Request to switch active AI inference profile."""

    model_config = ConfigDict(frozen=True)

    profile_id: str


class SwitchModelProfileResponse(BaseModel):
    """Outcome of switching active AI inference profile."""

    model_config = ConfigDict(frozen=True)

    success: bool
    active_profile: str
    primary_llm: str
    active_models: list[str] = Field(default_factory=list)
    inactive_models: list[str] = Field(default_factory=list)
    message: str = ""


class ModelHealthItem(BaseModel):
    """Health status of an individual provider adapter."""

    model_config = ConfigDict(frozen=True)

    provider_name: str
    is_healthy: bool
    latency_ms: float = 0.0
    available_models: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ModelHealthResponse(BaseModel):
    """Aggregate health status of all registered model providers."""

    model_config = ConfigDict(frozen=True)

    providers: dict[str, ModelHealthItem]
    primary_server_status: str = "online"

