"""Task Repository Interface for DocAgent Persistence.

Defines the abstract contract for persisting and retrieving tasks, plans,
step executions, checkpoints, and append-only task events.
"""

from abc import ABC, abstractmethod
from typing import Any


class CDOIntegrityError(Exception):
    """Raised when a Canonical Document Object fails cryptographic or structural integrity verification."""

    def __init__(
        self,
        message: str,
        document_id: str,
        revision_number: int | None = None,
        expected_hash: str | None = None,
        actual_hash: str | None = None,
    ) -> None:
        super().__init__(message)
        self.document_id = document_id
        self.revision_number = revision_number
        self.expected_hash = expected_hash
        self.actual_hash = actual_hash

from docagent.agent_core.domain import (
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskEvent,
    TaskPlan,
    TaskStatus,
)


class TaskRepository(ABC):
    """Abstract repository contract for task state persistence."""

    @abstractmethod
    def save_task(self, task: Task) -> None:
        """Persist or update task state."""
        ...

    @abstractmethod
    def get_task(self, task_id: str) -> Task | None:
        """Retrieve task by its ID."""
        ...

    @abstractmethod
    def list_tasks(
        self,
        status: TaskStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Task]:
        """List tasks with optional status filtering and pagination."""
        ...

    @abstractmethod
    def save_plan(self, plan: TaskPlan) -> None:
        """Persist or update an entire task plan and its steps."""
        ...

    @abstractmethod
    def get_plan_by_task_id(self, task_id: str) -> TaskPlan | None:
        """Retrieve the plan associated with a task."""
        ...

    @abstractmethod
    def update_step_status(
        self,
        step_id: str,
        status: StepStatus,
        retry_count: int = 0,
    ) -> None:
        """Update step execution status and retry counter."""
        ...

    @abstractmethod
    def save_step_execution(self, execution: StepExecution) -> None:
        """Record an individual step execution attempt."""
        ...

    @abstractmethod
    def save_step_completion(
        self,
        execution: StepExecution,
        step: PlanStep,
        event: TaskEvent | None = None,
    ) -> None:
        """Atomically persist step execution result, transition step to COMPLETED,

        and append completion event.
        """
        ...

    @abstractmethod
    def get_step_executions(self, step_id: str) -> list[StepExecution]:
        """Retrieve all execution history for a step."""
        ...

    @abstractmethod
    def save_event(self, event: TaskEvent) -> None:
        """Record an append-only task event."""
        ...

    @abstractmethod
    def get_events(self, task_id: str) -> list[TaskEvent]:
        """Retrieve all events recorded for a task, ordered by timestamp."""
        ...

    @abstractmethod
    def save_checkpoint(self, checkpoint: TaskCheckpoint) -> None:
        """Save a task execution checkpoint."""
        ...

    @abstractmethod
    def get_checkpoints(self, task_id: str) -> list[TaskCheckpoint]:
        """Retrieve all checkpoints for a task, ordered by timestamp."""
        ...

    @abstractmethod
    def get_latest_checkpoint(self, task_id: str) -> TaskCheckpoint | None:
        """Retrieve the most recent checkpoint for a task."""
        ...


class DocumentJobRecord:
    """Tracking record for an asynchronous or multi-stage document processing job."""

    def __init__(
        self,
        job_id: str,
        document_id: str,
        stage: str,
        status: str,
        started_at: str,
        task_id: str | None = None,
        completed_at: str | None = None,
        error_json: str | None = None,
        retry_count: int = 0,
        config_version: str = "1.0",
        result_json: str | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> None:
        self.job_id = job_id
        self.document_id = document_id
        self.stage = stage
        self.status = status
        self.started_at = started_at
        self.task_id = task_id
        self.completed_at = completed_at
        self.error_json = error_json
        self.retry_count = retry_count
        self.config_version = config_version
        self.result_json = result_json
        self.created_at = created_at or started_at
        self.updated_at = updated_at or started_at


class DocumentRepository(ABC):
    """Abstract repository contract for document metadata and job lifecycle persistence."""

    @abstractmethod
    def save_document(self, document: Any) -> None:
        """Persist or update document registration metadata."""
        ...

    @abstractmethod
    def get_document(self, document_id: str) -> Any | None:
        """Retrieve document metadata by document_id."""
        ...

    @abstractmethod
    def get_document_by_hash(self, file_hash: str) -> Any | None:
        """Retrieve document metadata by its SHA-256 file hash."""
        ...

    @abstractmethod
    def list_documents(self, limit: int = 100, offset: int = 0) -> list[Any]:
        """List documents with pagination."""
        ...

    @abstractmethod
    def save_document_job(self, job: DocumentJobRecord) -> None:
        """Record or update a document processing job."""
        ...

    @abstractmethod
    def get_document_job(self, job_id: str) -> DocumentJobRecord | None:
        """Retrieve a document processing job by job_id."""
        ...

    @abstractmethod
    def get_document_jobs(self, document_id: str) -> list[DocumentJobRecord]:
        """Retrieve all document processing jobs for a document_id."""
        ...

    @abstractmethod
    def update_document_job_status(
        self,
        job_id: str,
        status: str,
        stage: str | None = None,
        error_json: str | None = None,
        result_json: str | None = None,
    ) -> None:
        """Update status and stage of a document processing job."""
        ...

    @abstractmethod
    def save_document_extraction(self, extraction: "DocumentExtractionRecord") -> None:
        """Persist or update document extraction summary record."""
        ...

    @abstractmethod
    def get_document_extraction(self, extraction_id: str) -> "DocumentExtractionRecord | None":
        """Retrieve extraction record by extraction_id."""
        ...

    @abstractmethod
    def get_document_extraction_by_doc_id(
        self, document_id: str
    ) -> "DocumentExtractionRecord | None":
        """Retrieve extraction record by document_id."""
        ...

    @abstractmethod
    def save_canonical_document(self, record: "CanonicalDocumentRecord") -> None:
        """Persist or update canonical document metadata record."""
        ...

    @abstractmethod
    def get_canonical_document(self, cdo_id: str) -> "CanonicalDocumentRecord | None":
        """Retrieve canonical document record by cdo_id."""
        ...

    @abstractmethod
    def get_canonical_document_by_doc_id(
        self, document_id: str, revision_number: int | None = None
    ) -> "CanonicalDocumentRecord | None":
        """Retrieve canonical document record by document_id and optional revision number."""
        ...

    @abstractmethod
    def list_canonical_document_revisions(
        self, document_id: str
    ) -> list["CanonicalDocumentRecord"]:
        """Retrieve all canonical document revision records for a document in ascending order."""
        ...

    @abstractmethod
    def save_cdo_artifact(
        self, cdo: Any, artifact_path: str | None = None
    ) -> "CanonicalDocumentRecord":
        """Serialize and persist a CDO to disk and record revision metadata in database."""
        ...

    @abstractmethod
    def load_cdo_artifact(
        self, document_id: str, revision_number: int | None = None
    ) -> Any | None:
        """Load, deserialize, and validate a CDO artifact by document_id and optional revision."""
        ...

    @abstractmethod
    def verify_cdo_integrity(
        self,
        cdo: Any,
        record: "CanonicalDocumentRecord | None",
        document_id: str,
        expected_revision: int | None = None,
    ) -> None:
        """Verify cryptographic and structural integrity of a loaded CDO."""
        ...

    @abstractmethod
    def reconcile_orphans(self, directory: str | None = None, max_age_seconds: int = 300) -> int:
        """Scan and clean up incomplete or uncommitted temporary/staged artifact files."""
        ...


class DocumentExtractionRecord:
    """Record linking a document extraction artifact with its summary metadata."""

    def __init__(
        self,
        extraction_id: str,
        document_id: str,
        file_hash: str,
        schema_version: str,
        status: str,
        page_count: int,
        total_blocks: int,
        total_tables: int,
        total_figures: int,
        artifact_path: str,
        metadata_json: str = "{}",
        created_at: str | None = None,
    ) -> None:
        self.extraction_id = extraction_id
        self.document_id = document_id
        self.file_hash = file_hash
        self.schema_version = schema_version
        self.status = status
        self.page_count = page_count
        self.total_blocks = total_blocks
        self.total_tables = total_tables
        self.total_figures = total_figures
        self.artifact_path = artifact_path
        self.metadata_json = metadata_json
        self.created_at = created_at


class CanonicalDocumentRecord:
    """Record linking a Canonical Document Object (CDO) artifact with relational index metadata."""

    def __init__(
        self,
        cdo_id: str,
        document_id: str,
        file_hash: str,
        schema_version: str,
        status: str,
        domain: str,
        document_type: str,
        subtype: str | None,
        page_count: int,
        section_count: int,
        entity_count: int,
        value_count: int,
        artifact_path: str,
        metadata_json: str = "{}",
        created_at: str | None = None,
        updated_at: str | None = None,
        revision_number: int = 1,
        parent_cdo_hash: str | None = None,
    ) -> None:
        self.cdo_id = cdo_id
        self.document_id = document_id
        self.revision_number = revision_number
        self.parent_cdo_hash = parent_cdo_hash
        self.file_hash = file_hash
        self.schema_version = schema_version
        self.status = status
        self.domain = domain
        self.document_type = document_type
        self.subtype = subtype
        self.page_count = page_count
        self.section_count = section_count
        self.entity_count = entity_count
        self.value_count = value_count
        self.artifact_path = artifact_path
        self.metadata_json = metadata_json
        self.created_at = created_at
        self.updated_at = updated_at or created_at
