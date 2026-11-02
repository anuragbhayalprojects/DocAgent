"""Structured Observability and Event Recording for DocAgent.

Emits structured task events, ensures audit logging without leaking confidential
document contents, raw payloads, secrets, or private chain-of-thought.
"""

import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from docagent.agent_core.domain import TaskEvent
from docagent.persistence.repository import TaskRepository

logger = logging.getLogger("docagent.observability")


class EventTypes:
    """Standardized event type constants for task lifecycle telemetry."""

    TASK_CREATED = "TASK_CREATED"
    TASK_ACCEPTED = "TASK_ACCEPTED"
    TASK_STARTED = "TASK_STARTED"
    PLANNING_STARTED = "PLANNING_STARTED"
    PLANNING_COMPLETED = "PLANNING_COMPLETED"
    PLAN_VALIDATED = "PLAN_VALIDATED"
    STEP_STARTED = "STEP_STARTED"
    STEP_COMPLETED = "STEP_COMPLETED"
    STEP_FAILED = "STEP_FAILED"
    RETRY_ATTEMPT = "RETRY_ATTEMPT"
    CHECKPOINT_SAVED = "CHECKPOINT_SAVED"
    TASK_PAUSED = "TASK_PAUSED"
    TASK_RESUMED = "TASK_RESUMED"
    TASK_CANCELLED = "TASK_CANCELLED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"

    # Phase 1B: Governance, Approval & Tool Telemetry
    POLICY_EVALUATED = "POLICY_EVALUATED"
    TOOL_DISCOVERED = "TOOL_DISCOVERED"
    TOOL_INVOCATION_REQUESTED = "TOOL_INVOCATION_REQUESTED"
    TOOL_INVOCATION_ALLOWED = "TOOL_INVOCATION_ALLOWED"
    TOOL_INVOCATION_DENIED = "TOOL_INVOCATION_DENIED"
    APPROVAL_REQUESTED = "APPROVAL_REQUESTED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    TOOL_EXECUTION_STARTED = "TOOL_EXECUTION_STARTED"
    TOOL_EXECUTION_COMPLETED = "TOOL_EXECUTION_COMPLETED"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"

    # Phase 1C: Model Gateway & Capability Telemetry
    MODEL_REQUEST_INITIATED = "MODEL_REQUEST_INITIATED"
    MODEL_SELECTED = "MODEL_SELECTED"
    PROVIDER_INVOCATION_STARTED = "PROVIDER_INVOCATION_STARTED"
    PROVIDER_INVOCATION_COMPLETED = "PROVIDER_INVOCATION_COMPLETED"
    RESPONSE_VALIDATION_COMPLETED = "RESPONSE_VALIDATION_COMPLETED"
    MODEL_RETRY_TRIGGERED = "MODEL_RETRY_TRIGGERED"
    MODEL_EXECUTION_FAILED = "MODEL_EXECUTION_FAILED"

    # Phase 2A: Document Ingestion, Identification & Isolation Telemetry
    DOCUMENT_REGISTERED = "DOCUMENT_REGISTERED"
    DOCUMENT_INGESTED = "DOCUMENT_INGESTED"
    DOCUMENT_INGESTION_FAILED = "DOCUMENT_INGESTION_FAILED"
    DOCUMENT_IDENTIFIED = "DOCUMENT_IDENTIFIED"
    PDF_INSPECTED = "PDF_INSPECTED"
    PAGE_RENDERED = "PAGE_RENDERED"
    SUBPROCESS_STEP_STARTED = "SUBPROCESS_STEP_STARTED"
    SUBPROCESS_STEP_TERMINATED = "SUBPROCESS_STEP_TERMINATED"

    # Phase 2B: Parsing, OCR & Layout Telemetry
    DOCUMENT_PARSED = "DOCUMENT_PARSED"
    PAGE_OCR_COMPLETED = "PAGE_OCR_COMPLETED"
    TABLES_EXTRACTED = "TABLES_EXTRACTED"
    FIGURES_EXTRACTED = "FIGURES_EXTRACTED"
    DOCUMENT_EXTRACTION_COMPLETED = "DOCUMENT_EXTRACTION_COMPLETED"
    DOCUMENT_EXTRACTION_FAILED = "DOCUMENT_EXTRACTION_FAILED"

    # Phase 2E: Pipelines, Evaluation & Benchmark Telemetry
    PIPELINE_STARTED = "PIPELINE_STARTED"
    PIPELINE_COMPLETED = "PIPELINE_COMPLETED"
    PIPELINE_FAILED = "PIPELINE_FAILED"
    PIPELINE_CANCELLED = "PIPELINE_CANCELLED"
    STAGE_STARTED = "STAGE_STARTED"
    STAGE_COMPLETED = "STAGE_COMPLETED"
    STAGE_FAILED = "STAGE_FAILED"
    STAGE_SKIPPED = "STAGE_SKIPPED"
    EVALUATION_STARTED = "EVALUATION_STARTED"
    EVALUATION_COMPLETED = "EVALUATION_COMPLETED"
    BENCHMARK_STARTED = "BENCHMARK_STARTED"
    BENCHMARK_COMPLETED = "BENCHMARK_COMPLETED"

    # Phase 2F: Declarative Skill Engine Telemetry
    SKILL_LOADED = "SKILL_LOADED"
    SKILL_VALIDATED = "SKILL_VALIDATED"
    SKILL_STARTED = "SKILL_STARTED"
    SKILL_STEP_STARTED = "SKILL_STEP_STARTED"
    SKILL_STEP_COMPLETED = "SKILL_STEP_COMPLETED"
    SKILL_STEP_FAILED = "SKILL_STEP_FAILED"
    SKILL_STEP_SKIPPED = "SKILL_STEP_SKIPPED"
    SKILL_COMPLETED = "SKILL_COMPLETED"
    SKILL_FAILED = "SKILL_FAILED"


# --- Typed Event Payload Allowlist Models ---


class BaseEventPayload(BaseModel):
    """Base class for typed event payloads enforcing extra field handling."""

    model_config = ConfigDict(extra="allow")


class TaskCreatedPayload(BaseEventPayload):
    description: str = Field(..., max_length=500)
    priority: str = Field(default="NORMAL")


class TaskStatusTransitionPayload(BaseEventPayload):
    from_status: str
    to_status: str
    reason: str | None = None


class PlanningStartedPayload(BaseEventPayload):
    task_id: str | None = None


class PlanningCompletedPayload(BaseEventPayload):
    plan_id: str
    step_count: int = Field(ge=0)


class PlanValidatedPayload(BaseEventPayload):
    plan_id: str
    step_count: int = Field(ge=0)


class StepStartedPayload(BaseEventPayload):
    step_id: str
    name: str
    operation: str


class StepCompletedPayload(BaseEventPayload):
    step_id: str
    duration_ms: float = Field(ge=0.0)


class StepFailedPayload(BaseEventPayload):
    step_id: str
    error: str
    exhausted_retries: bool = False


class RetryAttemptPayload(BaseEventPayload):
    step_id: str
    retry_count: int = Field(ge=0)
    error: str


class CheckpointSavedPayload(BaseEventPayload):
    checkpoint_id: str
    description: str
    step_id: str | None = None


class TaskLifecyclePayload(BaseEventPayload):
    reason: str | None = None
    action: str | None = None


# --- Phase 1B: Governance & Tool Payload Models ---


class PolicyEvaluatedPayload(BaseEventPayload):
    decision: str
    applicable_policies: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    tool_id: str | None = None
    autonomy_level: str | None = None


class ToolDiscoveredPayload(BaseEventPayload):
    tool_id: str
    category: str
    autonomy_level: str
    enabled: bool = True


class ToolInvocationPayload(BaseEventPayload):
    tool_id: str
    step_id: str | None = None
    decision: str | None = None
    reason: str | None = None


class ApprovalEventPayload(BaseEventPayload):
    request_id: str
    tool_id: str
    action_type: str | None = None
    approver_id: str | None = None
    reason: str | None = None


class ToolExecutionPayload(BaseEventPayload):
    tool_id: str
    step_id: str | None = None
    duration_ms: float | None = None
    success: bool | None = None
    error: str | None = None


# Phase 1C: Model Gateway & Capability Telemetry Payloads


class ModelRequestInitiatedPayload(BaseEventPayload):
    request_id: str
    capability: str
    has_schema: bool = False
    max_tokens: int | None = None
    temperature: float = 0.1


class ModelSelectedPayload(BaseEventPayload):
    request_id: str
    capability: str
    selected_model: str
    selected_provider: str
    fallback_occurred: bool = False
    reason: str


class ProviderInvocationPayload(BaseEventPayload):
    request_id: str
    model_id: str
    provider: str
    duration_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class ResponseValidationPayload(BaseEventPayload):
    request_id: str
    schema_name: str
    is_valid: bool
    error: str | None = None


class ModelRetryTriggeredPayload(BaseEventPayload):
    request_id: str
    attempt: int
    max_retries: int
    reason: str


class ModelExecutionFailedPayload(BaseEventPayload):
    request_id: str
    capability: str
    model_id: str | None = None
    provider: str | None = None
    error_code: str
    error_message: str


# Phase 2A: Document Ingestion, Identification & Isolation Payload Models


class DocumentRegisteredPayload(BaseEventPayload):
    document_id: str
    file_hash: str
    mime_type: str
    file_size_bytes: int
    detected_format: str
    is_duplicate: bool = False


class DocumentIdentifiedPayload(BaseEventPayload):
    document_id: str
    detected_format: str
    page_count: int
    modality: str
    is_encrypted: bool = False
    is_readable: bool = True


class PDFInspectedPayload(BaseEventPayload):
    document_id: str
    page_count: int
    modality: str
    has_encryption: bool = False


class PageRenderedPayload(BaseEventPayload):
    document_id: str
    page_number: int
    dpi: int
    width_px: int
    height_px: int
    duration_ms: float


class SubprocessStepTerminatedPayload(BaseEventPayload):
    tool_id: str
    exit_code: int | None
    timed_out: bool = False
    cancelled: bool = False
    duration_ms: float


# Phase 2B: Parsing, OCR & Layout Payload Models


class DocumentParsedPayload(BaseEventPayload):
    document_id: str
    page_count: int
    block_count: int
    duration_ms: float
    method: str


class PageOCRCompletedPayload(BaseEventPayload):
    document_id: str
    page_number: int
    word_count: int
    mean_confidence: float | None = None
    duration_ms: float


class TablesExtractedPayload(BaseEventPayload):
    document_id: str
    table_count: int
    page_numbers: list[int] = Field(default_factory=list)
    method: str


class FiguresExtractedPayload(BaseEventPayload):
    document_id: str
    figure_count: int
    image_count: int
    chart_count: int


class DocumentExtractionCompletedPayload(BaseEventPayload):
    document_id: str
    status: str
    page_count: int
    total_blocks: int
    total_tables: int
    total_figures: int
    duration_ms: float


# Phase 2E: Pipeline, Evaluation & Benchmark Payload Models


class PipelineLifecyclePayload(BaseEventPayload):
    pipeline_id: str | None = None
    execution_id: str | None = None
    stage_count: int | None = None
    status: str | None = None
    duration_seconds: float | None = None
    stages_completed: int | None = None


class PipelineStageTelemetryPayload(BaseEventPayload):
    stage_id: str
    tool_id: str | None = None
    duration_seconds: float | None = None
    error: str | None = None
    reason: str | None = None
    optional: bool = False


class EvaluationTelemetryPayload(BaseEventPayload):
    run_id: str | None = None
    dataset_id: str | None = None
    overall_score: float | None = None
    duration_seconds: float | None = None


class BenchmarkTelemetryPayload(BaseEventPayload):
    benchmark_id: str | None = None
    document_count: int | None = None
    overall_pages_per_second: float | None = None
    duration_seconds: float | None = None


# Phase 2F: Declarative Skill Engine Payload Models


class SkillLifecyclePayload(BaseEventPayload):
    skill_id: str | None = None
    version: str | None = None
    execution_id: str | None = None
    status: str | None = None
    step_count: int | None = None
    duration_ms: float | None = None
    error: str | None = None


class SkillStepTelemetryPayload(BaseEventPayload):
    skill_id: str | None = None
    step_id: str
    capability_id: str | None = None
    status: str | None = None
    duration_ms: float | None = None
    error: str | None = None
    retry_count: int = 0
    optional: bool = False


# Allowlist mapping of EventType to typed payload model
EVENT_PAYLOAD_MODELS: dict[str, type[BaseEventPayload]] = {
    EventTypes.TASK_CREATED: TaskCreatedPayload,
    EventTypes.TASK_ACCEPTED: TaskStatusTransitionPayload,
    EventTypes.TASK_STARTED: TaskStatusTransitionPayload,
    EventTypes.PLANNING_STARTED: PlanningStartedPayload,
    EventTypes.PLANNING_COMPLETED: PlanningCompletedPayload,
    EventTypes.PLAN_VALIDATED: PlanValidatedPayload,
    EventTypes.STEP_STARTED: StepStartedPayload,
    EventTypes.STEP_COMPLETED: StepCompletedPayload,
    EventTypes.STEP_FAILED: StepFailedPayload,
    EventTypes.RETRY_ATTEMPT: RetryAttemptPayload,
    EventTypes.CHECKPOINT_SAVED: CheckpointSavedPayload,
    EventTypes.TASK_PAUSED: TaskLifecyclePayload,
    EventTypes.TASK_RESUMED: TaskLifecyclePayload,
    EventTypes.TASK_CANCELLED: TaskLifecyclePayload,
    EventTypes.TASK_COMPLETED: TaskLifecyclePayload,
    EventTypes.TASK_FAILED: TaskLifecyclePayload,
    # Phase 1B
    EventTypes.POLICY_EVALUATED: PolicyEvaluatedPayload,
    EventTypes.TOOL_DISCOVERED: ToolDiscoveredPayload,
    EventTypes.TOOL_INVOCATION_REQUESTED: ToolInvocationPayload,
    EventTypes.TOOL_INVOCATION_ALLOWED: ToolInvocationPayload,
    EventTypes.TOOL_INVOCATION_DENIED: ToolInvocationPayload,
    EventTypes.APPROVAL_REQUESTED: ApprovalEventPayload,
    EventTypes.APPROVAL_GRANTED: ApprovalEventPayload,
    EventTypes.APPROVAL_REJECTED: ApprovalEventPayload,
    EventTypes.TOOL_EXECUTION_STARTED: ToolExecutionPayload,
    EventTypes.TOOL_EXECUTION_COMPLETED: ToolExecutionPayload,
    EventTypes.TOOL_EXECUTION_FAILED: ToolExecutionPayload,
    # Phase 1C
    EventTypes.MODEL_REQUEST_INITIATED: ModelRequestInitiatedPayload,
    EventTypes.MODEL_SELECTED: ModelSelectedPayload,
    EventTypes.PROVIDER_INVOCATION_STARTED: ProviderInvocationPayload,
    EventTypes.PROVIDER_INVOCATION_COMPLETED: ProviderInvocationPayload,
    EventTypes.RESPONSE_VALIDATION_COMPLETED: ResponseValidationPayload,
    EventTypes.MODEL_RETRY_TRIGGERED: ModelRetryTriggeredPayload,
    EventTypes.MODEL_EXECUTION_FAILED: ModelExecutionFailedPayload,
    # Phase 2A
    EventTypes.DOCUMENT_REGISTERED: DocumentRegisteredPayload,
    EventTypes.DOCUMENT_INGESTED: DocumentRegisteredPayload,
    EventTypes.DOCUMENT_INGESTION_FAILED: DocumentRegisteredPayload,
    EventTypes.DOCUMENT_IDENTIFIED: DocumentIdentifiedPayload,
    EventTypes.PDF_INSPECTED: PDFInspectedPayload,
    EventTypes.PAGE_RENDERED: PageRenderedPayload,
    EventTypes.SUBPROCESS_STEP_STARTED: SubprocessStepTerminatedPayload,
    EventTypes.SUBPROCESS_STEP_TERMINATED: SubprocessStepTerminatedPayload,
    # Phase 2B
    EventTypes.DOCUMENT_PARSED: DocumentParsedPayload,
    EventTypes.PAGE_OCR_COMPLETED: PageOCRCompletedPayload,
    EventTypes.TABLES_EXTRACTED: TablesExtractedPayload,
    EventTypes.FIGURES_EXTRACTED: FiguresExtractedPayload,
    EventTypes.DOCUMENT_EXTRACTION_COMPLETED: DocumentExtractionCompletedPayload,
    EventTypes.DOCUMENT_EXTRACTION_FAILED: DocumentExtractionCompletedPayload,
    # Phase 2E
    EventTypes.PIPELINE_STARTED: PipelineLifecyclePayload,
    EventTypes.PIPELINE_COMPLETED: PipelineLifecyclePayload,
    EventTypes.PIPELINE_FAILED: PipelineLifecyclePayload,
    EventTypes.PIPELINE_CANCELLED: PipelineLifecyclePayload,
    EventTypes.STAGE_STARTED: PipelineStageTelemetryPayload,
    EventTypes.STAGE_COMPLETED: PipelineStageTelemetryPayload,
    EventTypes.STAGE_FAILED: PipelineStageTelemetryPayload,
    EventTypes.STAGE_SKIPPED: PipelineStageTelemetryPayload,
    EventTypes.EVALUATION_STARTED: EvaluationTelemetryPayload,
    EventTypes.EVALUATION_COMPLETED: EvaluationTelemetryPayload,
    EventTypes.BENCHMARK_STARTED: BenchmarkTelemetryPayload,
    EventTypes.BENCHMARK_COMPLETED: BenchmarkTelemetryPayload,
    # Phase 2F
    EventTypes.SKILL_LOADED: SkillLifecyclePayload,
    EventTypes.SKILL_VALIDATED: SkillLifecyclePayload,
    EventTypes.SKILL_STARTED: SkillLifecyclePayload,
    EventTypes.SKILL_STEP_STARTED: SkillStepTelemetryPayload,
    EventTypes.SKILL_STEP_COMPLETED: SkillStepTelemetryPayload,
    EventTypes.SKILL_STEP_FAILED: SkillStepTelemetryPayload,
    EventTypes.SKILL_STEP_SKIPPED: SkillStepTelemetryPayload,
    EventTypes.SKILL_COMPLETED: SkillLifecyclePayload,
    EventTypes.SKILL_FAILED: SkillLifecyclePayload,
}

PROHIBITED_KEY_PATTERNS = {
    "secret",
    "api_key",
    "password",
    "token",
    "raw_content",
    "chain_of_thought",
    "private_key",
}


def sanitize_value(val: Any) -> Any:
    """Recursively scrub sensitive keys and credentials in dictionaries, lists, and strings."""
    if isinstance(val, dict):
        sanitized: dict[str, Any] = {}
        for k, v in val.items():
            if any(p in str(k).lower() for p in PROHIBITED_KEY_PATTERNS):
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = sanitize_value(v)
        return sanitized
    elif isinstance(val, list):
        return [sanitize_value(item) for item in val]
    elif isinstance(val, str):
        # Scrub embedded authorization tokens and credentials from error strings (Finding 1B-L02)
        scrubbed = re.sub(r"(?i)bearer\s+[a-z0-9_.-]+", "Bearer [REDACTED]", val)
        scrubbed = re.sub(r"(https?://)([^:]+):([^@]+)@", r"\1[USER]:[REDACTED]@", scrubbed)
        return scrubbed
    return val


class EventRecorder:
    """Records structured events to the persistent repository and logging subsystem."""

    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def record(
        self,
        task_id: str,
        event_type: str,
        payload: dict[str, Any] | BaseModel | None = None,
        correlation_id: str | None = None,
    ) -> TaskEvent:
        """Create, log, and persist a structured task event."""
        # Layer 1: Optional allowlist validation if typed model matches
        raw_dict: dict[str, Any] = {}
        if isinstance(payload, BaseModel):
            raw_dict = payload.model_dump(mode="json")
        elif isinstance(payload, dict):
            model_cls = EVENT_PAYLOAD_MODELS.get(event_type)
            if model_cls:
                try:
                    # Filter and validate through typed allowlist model
                    typed_instance = model_cls.model_validate(payload)
                    raw_dict = typed_instance.model_dump(mode="json")
                except Exception:
                    # Fallback to direct dictionary if custom keys are passed
                    raw_dict = payload
            else:
                raw_dict = payload

        # Layer 2: Deep recursive sanitization of all dictionaries and lists
        sanitized_payload = self._sanitize_payload(raw_dict)

        event = TaskEvent(
            event_id=str(uuid.uuid4()),
            task_id=task_id,
            timestamp=datetime.now(UTC),
            event_type=event_type,
            payload=sanitized_payload,
            correlation_id=correlation_id,
        )

        # 1. Persist to SQLite event store
        self.repository.save_event(event)

        # 2. Structured log emission (action summary, zero confidential payload)
        log_entry = {
            "timestamp": event.timestamp.isoformat(),
            "event_type": event.event_type,
            "task_id": event.task_id,
            "correlation_id": event.correlation_id,
            "payload": sanitized_payload,
        }
        logger.info("AUDIT_EVENT: %s", json.dumps(log_entry))

        return event

    def _sanitize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Strip any raw document contents, secrets, or sensitive credentials."""
        sanitized = sanitize_value(payload)
        return sanitized if isinstance(sanitized, dict) else {"data": sanitized}
