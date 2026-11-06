"""SQLite Implementation of TaskRepository.

Uses SQLite with Write-Ahead Logging (WAL) mode, explicit transactions,
indexes, and UTC ISO-8601 timestamps for robust local persistence.
"""

import json
import logging
import os
import sqlite3
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docagent.agent_core.domain import (
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskContext,
    TaskError,
    TaskEvent,
    TaskObjective,
    TaskPlan,
    TaskPriority,
    TaskResult,
    TaskStatus,
)
from docagent.persistence.repository import (
    CDOIntegrityError,
    CanonicalDocumentRecord,
    DocumentExtractionRecord,
    DocumentJobRecord,
    DocumentRepository,
    TaskRepository,
)

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=30000;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    objective_json TEXT NOT NULL,
    context_json TEXT NOT NULL,
    progress_percent REAL NOT NULL DEFAULT 0.0,
    result_json TEXT,
    errors_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_created_at ON tasks(created_at);

CREATE TABLE IF NOT EXISTS task_plans (
    plan_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    completion_criteria_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_plans_task_id ON task_plans(task_id);

CREATE TABLE IF NOT EXISTS plan_steps (
    step_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES task_plans(plan_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    operation TEXT NOT NULL,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    dependencies_json TEXT NOT NULL DEFAULT '[]',
    expected_output TEXT,
    status TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 2
);

CREATE INDEX IF NOT EXISTS idx_plan_steps_plan_id ON plan_steps(plan_id);
CREATE INDEX IF NOT EXISTS idx_plan_steps_status ON plan_steps(status);

CREATE TABLE IF NOT EXISTS step_executions (
    execution_id TEXT PRIMARY KEY,
    step_id TEXT NOT NULL REFERENCES plan_steps(step_id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,
    output_json TEXT,
    error_json TEXT,
    duration_ms REAL
);

CREATE INDEX IF NOT EXISTS idx_step_executions_step_id ON step_executions(step_id);

CREATE TABLE IF NOT EXISTS task_events (
    event_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    correlation_id TEXT,
    UNIQUE(task_id, sequence)
);

CREATE INDEX IF NOT EXISTS idx_task_events_task_id ON task_events(task_id);
CREATE INDEX IF NOT EXISTS idx_task_events_sequence ON task_events(task_id, sequence);
CREATE INDEX IF NOT EXISTS idx_task_events_timestamp ON task_events(timestamp);

CREATE TABLE IF NOT EXISTS task_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    timestamp TEXT NOT NULL,
    step_id TEXT,
    state_snapshot_json TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_checkpoints_task_id ON task_checkpoints(task_id);

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    file_hash TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    mime_type TEXT NOT NULL,
    detected_format TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    status TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(file_hash);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);

CREATE TABLE IF NOT EXISTS document_jobs (
    job_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(task_id) ON DELETE SET NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error_json TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    config_version TEXT NOT NULL DEFAULT '1.0',
    result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_jobs_doc_id ON document_jobs(document_id);
CREATE INDEX IF NOT EXISTS idx_document_jobs_status ON document_jobs(status);

CREATE TABLE IF NOT EXISTS document_extractions (
    extraction_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1.0.0',
    status TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    total_blocks INTEGER NOT NULL,
    total_tables INTEGER NOT NULL,
    total_figures INTEGER NOT NULL,
    artifact_path TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_extractions_doc_id ON document_extractions(document_id);
CREATE INDEX IF NOT EXISTS idx_document_extractions_hash ON document_extractions(file_hash);

CREATE TABLE IF NOT EXISTS canonical_documents (
    cdo_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    revision_number INTEGER NOT NULL DEFAULT 1,
    parent_cdo_hash TEXT,
    file_hash TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1.2.0',
    status TEXT NOT NULL,
    domain TEXT NOT NULL,
    document_type TEXT NOT NULL,
    subtype TEXT,
    page_count INTEGER NOT NULL,
    section_count INTEGER NOT NULL,
    entity_count INTEGER NOT NULL,
    value_count INTEGER NOT NULL,
    artifact_path TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_canonical_docs_doc_id ON canonical_documents(document_id);
CREATE INDEX IF NOT EXISTS idx_canonical_docs_hash ON canonical_documents(file_hash);
CREATE INDEX IF NOT EXISTS idx_canonical_docs_type ON canonical_documents(domain, document_type);
"""


def format_dt(dt: datetime) -> str:
    """Format datetime into ISO 8601 string."""
    return dt.isoformat()


def parse_dt(dt_str: str) -> datetime:
    """Parse ISO 8601 string into datetime object."""
    return datetime.fromisoformat(dt_str)


class SQLiteTaskRepository(TaskRepository, DocumentRepository):
    """SQLite implementation of TaskRepository and DocumentRepository contracts."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection]:
        """Provide an isolated SQLite connection that is always closed upon exit."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=30000;")
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connection() as conn:
            conn.executescript(SCHEMA_SQL)
            self._migrate_schema(conn)
        try:
            self.reconcile_orphans()
        except Exception as e:
            logger.debug("Startup orphan reconciliation skipped: %s", e)

    def _migrate_schema(self, conn: sqlite3.Connection) -> None:
        """Safe non-destructive SQLite schema migration for revision support."""
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(canonical_documents)")
        columns = {row["name"] for row in cursor.fetchall()}
        if not columns:
            return

        if "revision_number" not in columns:
            cursor.execute(
                "ALTER TABLE canonical_documents ADD COLUMN revision_number INTEGER NOT NULL DEFAULT 1"
            )
        if "parent_cdo_hash" not in columns:
            cursor.execute(
                "ALTER TABLE canonical_documents ADD COLUMN parent_cdo_hash TEXT"
            )
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical_docs_doc_revision "
            "ON canonical_documents(document_id, revision_number)"
        )

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection]:
        """Provide a transactional scope with automatic commit/rollback and connection closure."""
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def save_task(self, task: Task) -> None:
        with self.transaction() as conn:
            errors_data = [err.model_dump(mode="json") for err in task.errors]
            result_data = task.result.model_dump(mode="json") if task.result else None

            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, status, priority, objective_json, context_json,
                    progress_percent, result_json, errors_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status=excluded.status,
                    priority=excluded.priority,
                    objective_json=excluded.objective_json,
                    context_json=excluded.context_json,
                    progress_percent=excluded.progress_percent,
                    result_json=excluded.result_json,
                    errors_json=excluded.errors_json,
                    updated_at=excluded.updated_at;
                """,
                (
                    task.task_id,
                    task.status.value,
                    task.priority.value,
                    json.dumps(task.objective.model_dump(mode="json")),
                    json.dumps(task.context.model_dump(mode="json")),
                    task.progress_percent,
                    json.dumps(result_data) if result_data else None,
                    json.dumps(errors_data),
                    format_dt(task.created_at),
                    format_dt(task.updated_at),
                ),
            )

        if task.plan:
            self.save_plan(task.plan)

    def get_task(self, task_id: str) -> Task | None:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
            row = cursor.fetchone()
            if not row:
                return None

            objective_data = json.loads(row["objective_json"])
            context_data = json.loads(row["context_json"])
            errors_data = json.loads(row["errors_json"])
            result_data = json.loads(row["result_json"]) if row["result_json"] else None
            t_id = row["task_id"]
            status = TaskStatus(row["status"])
            priority = TaskPriority(row["priority"])
            created_at = parse_dt(row["created_at"])
            updated_at = parse_dt(row["updated_at"])
            progress_percent = row["progress_percent"]

        plan = self.get_plan_by_task_id(task_id)

        return Task(
            task_id=t_id,
            objective=TaskObjective.model_validate(objective_data),
            context=TaskContext.model_validate(context_data),
            status=status,
            priority=priority,
            created_at=created_at,
            updated_at=updated_at,
            plan=plan,
            result=TaskResult.model_validate(result_data) if result_data else None,
            errors=[TaskError.model_validate(e) for e in errors_data],
            progress_percent=progress_percent,
        )

    def list_tasks(
        self,
        status: TaskStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Task]:
        with self.connection() as conn:
            cursor = conn.cursor()
            if status:
                query = (
                    "SELECT task_id FROM tasks WHERE status = ? "
                    "ORDER BY created_at DESC LIMIT ? OFFSET ?"
                )
                cursor.execute(query, (status.value, limit, offset))
            else:
                cursor.execute(
                    "SELECT task_id FROM tasks ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            rows = cursor.fetchall()
            task_ids = [r["task_id"] for r in rows]

        tasks: list[Task] = []
        for tid in task_ids:
            t = self.get_task(tid)
            if t:
                tasks.append(t)
        return tasks

    def save_plan(self, plan: TaskPlan) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO task_plans (
                    plan_id, task_id, completion_criteria_json, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    completion_criteria_json=excluded.completion_criteria_json,
                    metadata_json=excluded.metadata_json;
                """,
                (
                    plan.plan_id,
                    plan.task_id,
                    json.dumps(plan.completion_criteria),
                    json.dumps(plan.metadata),
                    format_dt(plan.created_at),
                ),
            )

            for step in plan.steps:
                conn.execute(
                    """
                    INSERT INTO plan_steps (
                        step_id, plan_id, name, operation, parameters_json,
                        dependencies_json, expected_output, status, retry_count, max_retries
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(step_id) DO UPDATE SET
                        name=excluded.name,
                        operation=excluded.operation,
                        parameters_json=excluded.parameters_json,
                        dependencies_json=excluded.dependencies_json,
                        expected_output=excluded.expected_output,
                        status=excluded.status,
                        retry_count=excluded.retry_count,
                        max_retries=excluded.max_retries;
                    """,
                    (
                        step.step_id,
                        plan.plan_id,
                        step.name,
                        step.operation,
                        json.dumps(step.parameters),
                        json.dumps(step.dependencies),
                        step.expected_output,
                        step.status.value,
                        step.retry_count,
                        step.max_retries,
                    ),
                )

                for execution in step.execution_history:
                    err_data = execution.error.model_dump(mode="json") if execution.error else None
                    conn.execute(
                        """
                        INSERT INTO step_executions (
                            execution_id, step_id, attempt_number, started_at,
                            completed_at, status, output_json, error_json, duration_ms
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(execution_id) DO UPDATE SET
                            completed_at=excluded.completed_at,
                            status=excluded.status,
                            output_json=excluded.output_json,
                            error_json=excluded.error_json,
                            duration_ms=excluded.duration_ms;
                        """,
                        (
                            execution.execution_id,
                            execution.step_id,
                            execution.attempt_number,
                            format_dt(execution.started_at),
                            format_dt(execution.completed_at) if execution.completed_at else None,
                            execution.status.value,
                            json.dumps(execution.output) if execution.output else None,
                            json.dumps(err_data) if err_data else None,
                            execution.duration_ms,
                        ),
                    )

    def get_plan_by_task_id(self, task_id: str) -> TaskPlan | None:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_plans WHERE task_id = ?", (task_id,))
            plan_row = cursor.fetchone()
            if not plan_row:
                return None

            plan_id = plan_row["plan_id"]
            cursor.execute(
                "SELECT * FROM plan_steps WHERE plan_id = ? ORDER BY rowid ASC",
                (plan_id,),
            )
            step_rows = cursor.fetchall()
            steps: list[PlanStep] = []

            for s_row in step_rows:
                step_id = s_row["step_id"]
                cursor.execute(
                    "SELECT * FROM step_executions WHERE step_id = ? ORDER BY started_at ASC",
                    (step_id,),
                )
                exec_rows = cursor.fetchall()
                history: list[StepExecution] = []
                for e_row in exec_rows:
                    err_data = json.loads(e_row["error_json"]) if e_row["error_json"] else None
                    history.append(
                        StepExecution(
                            execution_id=e_row["execution_id"],
                            step_id=e_row["step_id"],
                            attempt_number=e_row["attempt_number"],
                            started_at=parse_dt(e_row["started_at"]),
                            completed_at=parse_dt(e_row["completed_at"])
                            if e_row["completed_at"]
                            else None,
                            status=StepStatus(e_row["status"]),
                            output=json.loads(e_row["output_json"])
                            if e_row["output_json"]
                            else None,
                            error=TaskError.model_validate(err_data) if err_data else None,
                            duration_ms=e_row["duration_ms"],
                        )
                    )

                steps.append(
                    PlanStep(
                        step_id=s_row["step_id"],
                        name=s_row["name"],
                        operation=s_row["operation"],
                        parameters=json.loads(s_row["parameters_json"]),
                        dependencies=json.loads(s_row["dependencies_json"]),
                        expected_output=s_row["expected_output"],
                        status=StepStatus(s_row["status"]),
                        retry_count=s_row["retry_count"],
                        max_retries=s_row["max_retries"],
                        execution_history=history,
                    )
                )

            return TaskPlan(
                plan_id=plan_id,
                task_id=task_id,
                created_at=parse_dt(plan_row["created_at"]),
                steps=steps,
                completion_criteria=json.loads(plan_row["completion_criteria_json"]),
                metadata=json.loads(plan_row["metadata_json"]),
            )

    def update_step_status(
        self,
        step_id: str,
        status: StepStatus,
        retry_count: int = 0,
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE plan_steps SET status = ?, retry_count = ? WHERE step_id = ?",
                (status.value, retry_count, step_id),
            )

    def save_step_execution(self, execution: StepExecution) -> None:
        with self.transaction() as conn:
            err_data = execution.error.model_dump(mode="json") if execution.error else None
            conn.execute(
                """
                INSERT INTO step_executions (
                    execution_id, step_id, attempt_number, started_at,
                    completed_at, status, output_json, error_json, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(execution_id) DO UPDATE SET
                    completed_at=excluded.completed_at,
                    status=excluded.status,
                    output_json=excluded.output_json,
                    error_json=excluded.error_json,
                    duration_ms=excluded.duration_ms;
                """,
                (
                    execution.execution_id,
                    execution.step_id,
                    execution.attempt_number,
                    format_dt(execution.started_at),
                    format_dt(execution.completed_at) if execution.completed_at else None,
                    execution.status.value,
                    json.dumps(execution.output) if execution.output else None,
                    json.dumps(err_data) if err_data else None,
                    execution.duration_ms,
                ),
            )

    def get_step_executions(self, step_id: str) -> list[StepExecution]:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM step_executions WHERE step_id = ? ORDER BY started_at ASC",
                (step_id,),
            )
            rows = cursor.fetchall()
            history: list[StepExecution] = []
            for row in rows:
                err_data = json.loads(row["error_json"]) if row["error_json"] else None
                history.append(
                    StepExecution(
                        execution_id=row["execution_id"],
                        step_id=row["step_id"],
                        attempt_number=row["attempt_number"],
                        started_at=parse_dt(row["started_at"]),
                        completed_at=parse_dt(row["completed_at"]) if row["completed_at"] else None,
                        status=StepStatus(row["status"]),
                        output=json.loads(row["output_json"]) if row["output_json"] else None,
                        error=TaskError.model_validate(err_data) if err_data else None,
                        duration_ms=row["duration_ms"],
                    )
                )
            return history

    def save_step_completion(
        self,
        execution: StepExecution,
        step: PlanStep,
        event: TaskEvent | None = None,
    ) -> None:
        """Atomically persist step execution result, transition step to COMPLETED,

        and append completion event.
        """
        with self.transaction() as conn:
            err_data = execution.error.model_dump(mode="json") if execution.error else None
            conn.execute(
                """
                INSERT INTO step_executions (
                    execution_id, step_id, attempt_number, started_at, completed_at,
                    status, output_json, error_json, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(execution_id) DO UPDATE SET
                    completed_at=excluded.completed_at,
                    status=excluded.status,
                    output_json=excluded.output_json,
                    error_json=excluded.error_json,
                    duration_ms=excluded.duration_ms;
                """,
                (
                    execution.execution_id,
                    execution.step_id,
                    execution.attempt_number,
                    format_dt(execution.started_at),
                    format_dt(execution.completed_at) if execution.completed_at else None,
                    execution.status.value,
                    json.dumps(execution.output) if execution.output else None,
                    json.dumps(err_data) if err_data else None,
                    execution.duration_ms,
                ),
            )

            conn.execute(
                "UPDATE plan_steps SET status = ?, retry_count = ? WHERE step_id = ?",
                (step.status.value, step.retry_count, step.step_id),
            )

            if event:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COALESCE(MAX(sequence), 0) + 1 FROM task_events WHERE task_id = ?",
                    (event.task_id,),
                )
                seq_row = cursor.fetchone()
                next_seq = seq_row[0] if seq_row else 1
                if event.sequence <= 1 and next_seq > 1:
                    event.sequence = next_seq

                conn.execute(
                    """
                    INSERT INTO task_events (
                        event_id, task_id, sequence, timestamp,
                        event_type, payload_json, correlation_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id) DO NOTHING;
                    """,
                    (
                        event.event_id,
                        event.task_id,
                        event.sequence,
                        format_dt(event.timestamp),
                        event.event_type,
                        json.dumps(event.payload),
                        event.correlation_id,
                    ),
                )

    def save_event(self, event: TaskEvent) -> None:
        with self.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM task_events WHERE task_id = ?",
                (event.task_id,),
            )
            seq_row = cursor.fetchone()
            next_seq = seq_row[0] if seq_row else 1
            if event.sequence <= 1 and next_seq > 1:
                event.sequence = next_seq

            conn.execute(
                """
                INSERT INTO task_events (
                    event_id, task_id, sequence, timestamp, event_type, payload_json, correlation_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO NOTHING;
                """,
                (
                    event.event_id,
                    event.task_id,
                    event.sequence,
                    format_dt(event.timestamp),
                    event.event_type,
                    json.dumps(event.payload),
                    event.correlation_id,
                ),
            )

    def get_events(self, task_id: str) -> list[TaskEvent]:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM task_events WHERE task_id = ? ORDER BY sequence ASC, timestamp ASC",
                (task_id,),
            )
            rows = cursor.fetchall()
            events: list[TaskEvent] = []
            for row in rows:
                events.append(
                    TaskEvent(
                        event_id=row["event_id"],
                        task_id=row["task_id"],
                        sequence=row["sequence"],
                        timestamp=parse_dt(row["timestamp"]),
                        event_type=row["event_type"],
                        payload=json.loads(row["payload_json"]),
                        correlation_id=row["correlation_id"],
                    )
                )
            return events

    def save_checkpoint(self, checkpoint: TaskCheckpoint) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO task_checkpoints (
                    checkpoint_id, task_id, timestamp, step_id, state_snapshot_json, description
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(checkpoint_id) DO UPDATE SET
                    timestamp=excluded.timestamp,
                    step_id=excluded.step_id,
                    state_snapshot_json=excluded.state_snapshot_json,
                    description=excluded.description;
                """,
                (
                    checkpoint.checkpoint_id,
                    checkpoint.task_id,
                    format_dt(checkpoint.timestamp),
                    checkpoint.step_id,
                    json.dumps(checkpoint.state_snapshot),
                    checkpoint.description,
                ),
            )

    def get_checkpoints(self, task_id: str) -> list[TaskCheckpoint]:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM task_checkpoints WHERE task_id = ? ORDER BY timestamp ASC",
                (task_id,),
            )
            rows = cursor.fetchall()
            checkpoints: list[TaskCheckpoint] = []
            for row in rows:
                checkpoints.append(
                    TaskCheckpoint(
                        checkpoint_id=row["checkpoint_id"],
                        task_id=row["task_id"],
                        timestamp=parse_dt(row["timestamp"]),
                        step_id=row["step_id"],
                        state_snapshot=json.loads(row["state_snapshot_json"]),
                        description=row["description"],
                    )
                )
            return checkpoints

    def get_latest_checkpoint(self, task_id: str) -> TaskCheckpoint | None:
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM task_checkpoints WHERE task_id = ? ORDER BY timestamp DESC LIMIT 1",
                (task_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return TaskCheckpoint(
                checkpoint_id=row["checkpoint_id"],
                task_id=row["task_id"],
                timestamp=parse_dt(row["timestamp"]),
                step_id=row["step_id"],
                state_snapshot=json.loads(row["state_snapshot_json"]),
                description=row["description"],
            )

    # =========================================================================
    # DocumentRepository Implementation
    # =========================================================================

    def save_document(self, document: Any) -> None:
        """Persist or update document registration metadata."""
        status_val = (
            document.status.value if hasattr(document.status, "value") else str(document.status)
        )
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    document_id, file_hash, original_filename, file_size_bytes,
                    mime_type, detected_format, storage_path, status,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    status=excluded.status,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at;
                """,
                (
                    document.document_id,
                    document.file_hash,
                    document.original_filename,
                    document.file_size_bytes,
                    document.mime_type,
                    document.detected_format,
                    str(document.storage_path),
                    status_val,
                    json.dumps(document.metadata),
                    document.created_at,
                    document.updated_at,
                ),
            )

    def get_document(self, document_id: str) -> Any | None:
        """Retrieve document metadata by document_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM documents WHERE document_id = ?", (document_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_document(row)

    def get_document_by_hash(self, file_hash: str) -> Any | None:
        """Retrieve document metadata by its SHA-256 file hash."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM documents WHERE file_hash = ?", (file_hash,))
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_document(row)

    def list_documents(self, limit: int = 100, offset: int = 0) -> list[Any]:
        """List documents with pagination."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            return [self._row_to_document(row) for row in cursor.fetchall()]

    def _row_to_document(self, row: sqlite3.Row) -> Any:
        from docagent.document_intelligence.ingestion.models import (
            DocumentRecord,
            DocumentStatus,
        )

        return DocumentRecord(
            document_id=row["document_id"],
            file_hash=row["file_hash"],
            original_filename=row["original_filename"],
            file_size_bytes=row["file_size_bytes"],
            mime_type=row["mime_type"],
            detected_format=row["detected_format"],
            storage_path=Path(row["storage_path"]),
            status=DocumentStatus(row["status"]),
            metadata=json.loads(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def save_document_job(self, job: DocumentJobRecord) -> None:
        """Record or update a document processing job."""
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO document_jobs (
                    job_id, document_id, task_id, stage, status,
                    started_at, completed_at, error_json, retry_count,
                    config_version, result_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    stage=excluded.stage,
                    status=excluded.status,
                    completed_at=excluded.completed_at,
                    error_json=excluded.error_json,
                    retry_count=excluded.retry_count,
                    result_json=excluded.result_json,
                    updated_at=excluded.updated_at;
                """,
                (
                    job.job_id,
                    job.document_id,
                    job.task_id,
                    job.stage,
                    job.status,
                    job.started_at,
                    job.completed_at,
                    job.error_json,
                    job.retry_count,
                    job.config_version,
                    job.result_json,
                    job.created_at,
                    job.updated_at,
                ),
            )

    def get_document_job(self, job_id: str) -> DocumentJobRecord | None:
        """Retrieve a document processing job by job_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM document_jobs WHERE job_id = ?", (job_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return DocumentJobRecord(
                job_id=row["job_id"],
                document_id=row["document_id"],
                task_id=row["task_id"],
                stage=row["stage"],
                status=row["status"],
                started_at=row["started_at"],
                completed_at=row["completed_at"],
                error_json=row["error_json"],
                retry_count=row["retry_count"],
                config_version=row["config_version"],
                result_json=row["result_json"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    def get_document_jobs(self, document_id: str) -> list[DocumentJobRecord]:
        """Retrieve all document processing jobs for a document_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM document_jobs WHERE document_id = ? ORDER BY started_at ASC",
                (document_id,),
            )
            rows = cursor.fetchall()
            return [
                DocumentJobRecord(
                    job_id=row["job_id"],
                    document_id=row["document_id"],
                    task_id=row["task_id"],
                    stage=row["stage"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_json=row["error_json"],
                    retry_count=row["retry_count"],
                    config_version=row["config_version"],
                    result_json=row["result_json"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]

    def update_document_job_status(
        self,
        job_id: str,
        status: str,
        stage: str | None = None,
        error_json: str | None = None,
        result_json: str | None = None,
    ) -> None:
        """Update status and stage of a document processing job."""
        with self.transaction() as conn:
            updates = ["status = ?", "updated_at = ?"]
            params: list[Any] = [status, datetime.now(UTC).isoformat()]
            if stage is not None:
                updates.append("stage = ?")
                params.append(stage)
            if error_json is not None:
                updates.append("error_json = ?")
                params.append(error_json)
            if result_json is not None:
                updates.append("result_json = ?")
                params.append(result_json)
            params.append(job_id)
            conn.execute(
                f"UPDATE document_jobs SET {', '.join(updates)} WHERE job_id = ?",
                params,
            )

    def save_document_extraction(self, extraction: DocumentExtractionRecord) -> None:
        """Persist or update document extraction summary record."""
        created = extraction.created_at or datetime.now(UTC).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO document_extractions (
                    extraction_id, document_id, file_hash, schema_version, status,
                    page_count, total_blocks, total_tables, total_figures,
                    artifact_path, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(extraction_id) DO UPDATE SET
                    status=excluded.status,
                    page_count=excluded.page_count,
                    total_blocks=excluded.total_blocks,
                    total_tables=excluded.total_tables,
                    total_figures=excluded.total_figures,
                    artifact_path=excluded.artifact_path,
                    metadata_json=excluded.metadata_json;
                """,
                (
                    extraction.extraction_id,
                    extraction.document_id,
                    extraction.file_hash,
                    extraction.schema_version,
                    extraction.status,
                    extraction.page_count,
                    extraction.total_blocks,
                    extraction.total_tables,
                    extraction.total_figures,
                    extraction.artifact_path,
                    extraction.metadata_json,
                    created,
                ),
            )

    def get_document_extraction(self, extraction_id: str) -> DocumentExtractionRecord | None:
        """Retrieve extraction record by extraction_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM document_extractions WHERE extraction_id = ?",
                (extraction_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return DocumentExtractionRecord(
                extraction_id=row["extraction_id"],
                document_id=row["document_id"],
                file_hash=row["file_hash"],
                schema_version=row["schema_version"],
                status=row["status"],
                page_count=row["page_count"],
                total_blocks=row["total_blocks"],
                total_tables=row["total_tables"],
                total_figures=row["total_figures"],
                artifact_path=row["artifact_path"],
                metadata_json=row["metadata_json"],
                created_at=row["created_at"],
            )

    def get_document_extraction_by_doc_id(
        self, document_id: str
    ) -> DocumentExtractionRecord | None:
        """Retrieve extraction record by document_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM document_extractions
                WHERE document_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (document_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return DocumentExtractionRecord(
                extraction_id=row["extraction_id"],
                document_id=row["document_id"],
                file_hash=row["file_hash"],
                schema_version=row["schema_version"],
                status=row["status"],
                page_count=row["page_count"],
                total_blocks=row["total_blocks"],
                total_tables=row["total_tables"],
                total_figures=row["total_figures"],
                artifact_path=row["artifact_path"],
                metadata_json=row["metadata_json"],
                created_at=row["created_at"],
            )

    def save_canonical_document(self, record: CanonicalDocumentRecord) -> None:
        """Persist or update canonical document metadata record with revision immutability governance."""
        now_iso = datetime.now(UTC).isoformat()
        created = record.created_at or now_iso
        updated = record.updated_at or now_iso
        with self.transaction() as conn:
            cursor = conn.cursor()
            # 1. Check if an immutable revision already exists for (document_id, revision_number)
            cursor.execute(
                """
                SELECT cdo_id, file_hash, artifact_path FROM canonical_documents
                WHERE document_id = ? AND revision_number = ?
                """,
                (record.document_id, record.revision_number),
            )
            existing = cursor.fetchone()
            if not existing and record.cdo_id:
                # Also check by primary key cdo_id
                cursor.execute(
                    "SELECT cdo_id, file_hash, artifact_path FROM canonical_documents WHERE cdo_id = ?",
                    (record.cdo_id,),
                )
                existing = cursor.fetchone()

            if existing:
                if existing["file_hash"] != record.file_hash:
                    raise ValueError(
                        f"Cannot overwrite immutable revision {record.revision_number} of document "
                        f"'{record.document_id}' with conflicting content hash '{record.file_hash}' "
                        f"(existing hash is '{existing['file_hash']}')"
                    )
                # Idempotent update: refresh metadata and updated_at without mutating immutable artifact
                cursor.execute(
                    """
                    UPDATE canonical_documents SET
                        status = ?,
                        domain = ?,
                        document_type = ?,
                        subtype = ?,
                        page_count = ?,
                        section_count = ?,
                        entity_count = ?,
                        value_count = ?,
                        artifact_path = ?,
                        metadata_json = ?,
                        updated_at = ?
                    WHERE cdo_id = ?
                    """,
                    (
                        record.status,
                        record.domain,
                        record.document_type,
                        record.subtype,
                        record.page_count,
                        record.section_count,
                        record.entity_count,
                        record.value_count,
                        record.artifact_path,
                        record.metadata_json,
                        updated,
                        existing["cdo_id"],
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO canonical_documents (
                        cdo_id, document_id, revision_number, parent_cdo_hash, file_hash,
                        schema_version, status, domain, document_type, subtype,
                        page_count, section_count, entity_count, value_count,
                        artifact_path, metadata_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.cdo_id,
                        record.document_id,
                        record.revision_number,
                        record.parent_cdo_hash,
                        record.file_hash,
                        record.schema_version,
                        record.status,
                        record.domain,
                        record.document_type,
                        record.subtype,
                        record.page_count,
                        record.section_count,
                        record.entity_count,
                        record.value_count,
                        record.artifact_path,
                        record.metadata_json,
                        created,
                        updated,
                    ),
                )

    def get_canonical_document(self, cdo_id: str) -> CanonicalDocumentRecord | None:
        """Retrieve canonical document record by cdo_id."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM canonical_documents WHERE cdo_id = ?",
                (cdo_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            rev_num = row["revision_number"] if "revision_number" in row.keys() else 1
            parent_hash = row["parent_cdo_hash"] if "parent_cdo_hash" in row.keys() else None
            return CanonicalDocumentRecord(
                cdo_id=row["cdo_id"],
                document_id=row["document_id"],
                file_hash=row["file_hash"],
                schema_version=row["schema_version"],
                status=row["status"],
                domain=row["domain"],
                document_type=row["document_type"],
                subtype=row["subtype"],
                page_count=row["page_count"],
                section_count=row["section_count"],
                entity_count=row["entity_count"],
                value_count=row["value_count"],
                artifact_path=row["artifact_path"],
                metadata_json=row["metadata_json"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                revision_number=rev_num,
                parent_cdo_hash=parent_hash,
            )

    def get_canonical_document_by_doc_id(
        self, document_id: str, revision_number: int | None = None
    ) -> CanonicalDocumentRecord | None:
        """Retrieve canonical document record by document_id and optional revision number."""
        with self.connection() as conn:
            cursor = conn.cursor()
            if revision_number is not None:
                cursor.execute(
                    """
                    SELECT * FROM canonical_documents
                    WHERE document_id = ? AND revision_number = ?
                    """,
                    (document_id, revision_number),
                )
                row = cursor.fetchone()
                if not row and revision_number == 1:
                    # Fallback check for legacy record without revision_number or keyed as cdo_{document_id}
                    cursor.execute(
                        "SELECT * FROM canonical_documents WHERE cdo_id = ?",
                        (f"cdo_{document_id}",),
                    )
                    row = cursor.fetchone()
            else:
                cursor.execute(
                    """
                    SELECT * FROM canonical_documents
                    WHERE document_id = ?
                    ORDER BY revision_number DESC, updated_at DESC LIMIT 1
                    """,
                    (document_id,),
                )
                row = cursor.fetchone()

            if not row:
                return None
            rev_num = row["revision_number"] if "revision_number" in row.keys() else 1
            parent_hash = row["parent_cdo_hash"] if "parent_cdo_hash" in row.keys() else None
            return CanonicalDocumentRecord(
                cdo_id=row["cdo_id"],
                document_id=row["document_id"],
                file_hash=row["file_hash"],
                schema_version=row["schema_version"],
                status=row["status"],
                domain=row["domain"],
                document_type=row["document_type"],
                subtype=row["subtype"],
                page_count=row["page_count"],
                section_count=row["section_count"],
                entity_count=row["entity_count"],
                value_count=row["value_count"],
                artifact_path=row["artifact_path"],
                metadata_json=row["metadata_json"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                revision_number=rev_num,
                parent_cdo_hash=parent_hash,
            )

    def list_canonical_document_revisions(
        self, document_id: str
    ) -> list[CanonicalDocumentRecord]:
        """Retrieve all canonical document revision records for a document in ascending order."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM canonical_documents
                WHERE document_id = ?
                ORDER BY revision_number ASC, created_at ASC
                """,
                (document_id,),
            )
            rows = cursor.fetchall()
            recs: list[CanonicalDocumentRecord] = []
            for row in rows:
                rev_num = row["revision_number"] if "revision_number" in row.keys() else 1
                parent_hash = row["parent_cdo_hash"] if "parent_cdo_hash" in row.keys() else None
                recs.append(
                    CanonicalDocumentRecord(
                        cdo_id=row["cdo_id"],
                        document_id=row["document_id"],
                        file_hash=row["file_hash"],
                        schema_version=row["schema_version"],
                        status=row["status"],
                        domain=row["domain"],
                        document_type=row["document_type"],
                        subtype=row["subtype"],
                        page_count=row["page_count"],
                        section_count=row["section_count"],
                        entity_count=row["entity_count"],
                        value_count=row["value_count"],
                        artifact_path=row["artifact_path"],
                        metadata_json=row["metadata_json"],
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        revision_number=rev_num,
                        parent_cdo_hash=parent_hash,
                    )
                )
            return recs

    def verify_cdo_integrity(
        self,
        cdo: Any,
        record: CanonicalDocumentRecord | None,
        document_id: str,
        expected_revision: int | None = None,
    ) -> None:
        """
        Verify cryptographic and structural integrity of a loaded CDO.
        Raises CDOIntegrityError on any mismatch.
        """
        actual_rev = getattr(cdo, "revision_number", 1)
        if expected_revision is not None and actual_rev != expected_revision:
            raise CDOIntegrityError(
                f"Revision mismatch for document '{document_id}': expected revision {expected_revision}, "
                f"loaded artifact contains revision {actual_rev}",
                document_id=document_id,
                revision_number=actual_rev,
            )

        if not record or not record.file_hash:
            # Documented legacy compatibility policy: records without an integrity hash
            # are permitted with an audit log to support non-destructive backward compatibility.
            logger.debug(
                "CDO integrity check skipped for document %s revision %s: no recorded file_hash in database",
                document_id,
                actual_rev,
            )
            return

        actual_hash = (
            cdo.compute_content_hash()
            if hasattr(cdo, "compute_content_hash")
            else getattr(getattr(cdo, "identity", None), "content_hash", "")
        )

        if actual_hash == record.file_hash:
            return

        # Legacy backward-compatibility check: pre-Phase-1B records stored source document hash
        source_hash = getattr(getattr(cdo, "identity", None), "content_hash", "")
        if source_hash and source_hash == record.file_hash:
            return

        raise CDOIntegrityError(
            f"Integrity verification failed for document '{document_id}' revision {actual_rev}: "
            f"expected hash '{record.file_hash}', got '{actual_hash}'",
            document_id=document_id,
            revision_number=actual_rev,
            expected_hash=record.file_hash,
            actual_hash=actual_hash,
        )

    def reconcile_orphans(self, directory: str | None = None, max_age_seconds: int = 300) -> int:
        """
        Scan and clean up incomplete or uncommitted temporary/staged artifact files.
        Never removes committed revision files. Safe to run repeatedly.
        Recovers and promotes staged files that belong to a committed database record whose final artifact is missing.
        """
        target_dir = Path(directory) if directory else Path("data/artifacts/cdos")
        if not target_dir.exists():
            return 0

        pruned_count = 0
        now = time.time()
        for f in target_dir.iterdir():
            if not f.is_file():
                continue
            # Only inspect temporary and staged files
            if f.name.startswith(".stage_") or f.name.startswith(".tmp_"):
                try:
                    # Before deleting any staged file, verify if it corresponds to a committed DB record
                    is_committed_staging = False
                    if f.name.startswith(".stage_"):
                        r_idx = f.name.rfind("_")
                        if r_idx > len(".stage_"):
                            target_name = f.name[len(".stage_") : r_idx]
                            target_path = f.parent / target_name
                            if not target_path.exists():
                                try:
                                    with self.connection() as conn:
                                        cursor = conn.cursor()
                                        cursor.execute(
                                            """
                                            SELECT file_hash, schema_version FROM canonical_documents
                                            WHERE artifact_path = ? OR artifact_path = ?
                                            """,
                                            (str(target_path), str(target_path.resolve())),
                                        )
                                        row = cursor.fetchone()
                                        if row:
                                            raw_data = json.loads(f.read_text(encoding="utf-8"))
                                            schema_ver = row["schema_version"] if "schema_version" in row.keys() else "1.2.0"
                                            exp_hash = row["file_hash"] if "file_hash" in row.keys() else ""
                                            if schema_ver == "1.1.0":
                                                from docagent.document_intelligence.canonical_document.migration import CDOMigrationAdapter
                                                candidate_cdo = CDOMigrationAdapter.migrate_v1_1_to_v1_2(raw_data)
                                            else:
                                                from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
                                                candidate_cdo = CanonicalDocumentObject.model_validate(raw_data)

                                            if candidate_cdo.compute_content_hash() == exp_hash:
                                                is_committed_staging = True
                                                f.replace(target_path)
                                                logger.info(
                                                    "reconcile_orphans recovered and promoted committed artifact %s to %s",
                                                    f,
                                                    target_path,
                                                )
                                except Exception as rec_err:
                                    logger.debug("Failed checking committed staging file %s: %s", f, rec_err)

                    if is_committed_staging:
                        continue

                    file_age = now - f.stat().st_mtime
                    if file_age >= max_age_seconds:
                        f.unlink(missing_ok=True)
                        pruned_count += 1
                except Exception as e:
                    logger.debug("Could not inspect/prune orphan candidate %s: %s", f, e)
        return pruned_count

    def save_cdo_artifact(
        self,
        cdo: Any,
        artifact_path: str | None = None,
    ) -> CanonicalDocumentRecord:
        """
        Serialize and persist an immutable CDO revision to JSON at artifact_path,
        and update the canonical_documents SQLite table using a failure-safe staged-write protocol.
        Rejects conflicting content for the same (document_id, revision_number).
        """
        rev = getattr(cdo, "revision_number", 1)
        parent_hash = getattr(cdo, "parent_cdo_hash", None)
        cdo_content_hash = (
            cdo.compute_content_hash()
            if hasattr(cdo, "compute_content_hash")
            else getattr(cdo.identity, "content_hash", "")
        )

        if artifact_path is None:
            artifact_path = f"data/artifacts/cdos/{cdo.document_id}_r{rev}.json"

        path = Path(artifact_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        # 1. Pre-validate immutability conflict against database
        existing = self.get_canonical_document_by_doc_id(cdo.document_id, revision_number=rev)
        if existing:
            if existing.file_hash != cdo_content_hash:
                raise ValueError(
                    f"Cannot overwrite immutable revision {rev} of document '{cdo.document_id}' "
                    f"with conflicting content hash '{cdo_content_hash}' "
                    f"(existing hash is '{existing.file_hash}')"
                )
            # Idempotent re-save: if artifact file already exists on disk and matches hash, return existing record
            if path.exists():
                return existing

        # 2. Stage artifact write to an isolated unique staging file
        staging_path = path.with_name(f".stage_{path.name}_{uuid.uuid4().hex}")
        json_content = cdo.model_dump_json(indent=2)
        try:
            with staging_path.open("w", encoding="utf-8") as f:
                f.write(json_content)
                f.flush()
                os.fsync(f.fileno())
        except Exception:
            staging_path.unlink(missing_ok=True)
            raise

        status_str = (
            cdo.identity.overall_status.value
            if hasattr(cdo.identity.overall_status, "value")
            else str(cdo.identity.overall_status)
        )
        val_status = (
            cdo.validation_report.overall_status.value
            if cdo.validation_report and hasattr(cdo.validation_report.overall_status, "value")
            else "VALID"
        )
        primary_domain = (
            cdo.interpretation.primary_domain
            if hasattr(cdo, "interpretation") and cdo.interpretation
            else getattr(cdo.metadata, "domain", "general")
        )
        doc_type = (
            cdo.interpretation.document_type
            if hasattr(cdo, "interpretation") and cdo.interpretation
            else getattr(cdo.metadata, "document_type", "document")
        )
        subtype = (
            cdo.interpretation.subtype
            if hasattr(cdo, "interpretation") and cdo.interpretation
            else getattr(cdo.metadata, "subtype", None)
        )

        cdo_id = f"cdo_{cdo.document_id}_r{rev}"
        record = CanonicalDocumentRecord(
            cdo_id=cdo_id,
            document_id=cdo.document_id,
            file_hash=cdo_content_hash,
            schema_version=cdo.schema_version,
            status=status_str,
            domain=primary_domain,
            document_type=doc_type,
            subtype=subtype,
            page_count=cdo.total_pages,
            section_count=len(cdo.reconstruction.sections) if hasattr(cdo, "reconstruction") else len(cdo.structure.sections),
            entity_count=len(cdo.entities),
            value_count=len(cdo.values),
            artifact_path=str(path),
            metadata_json=json.dumps(
                {
                    "revision_number": rev,
                    "parent_cdo_hash": parent_hash,
                    "validation_status": val_status,
                }
            ),
            revision_number=rev,
            parent_cdo_hash=parent_hash,
        )

        # 3. Commit to database inside transaction
        try:
            self.save_canonical_document(record)
        except Exception:
            # Clean up staging file immediately if database save fails or is rejected
            staging_path.unlink(missing_ok=True)
            raise

        # 4. Finalize: atomically promote staging file to final artifact path
        try:
            staging_path.replace(path)
        except Exception as e:
            logger.error("Failed to atomically rename staged artifact %s to %s: %s", staging_path, path, e)
            raise

        return record

    def load_cdo_artifact(
        self, document_id: str, revision_number: int | None = None
    ) -> Any | None:
        """
        Load, deserialize, and authoritatively validate a CDO artifact from SQLite record and JSON disk cache.
        Supports revision-specific loading, crash recovery for staged files, automatic migration for v1.1.0 payloads,
        and cryptographic integrity verification against the database record.
        """
        record = self.get_canonical_document_by_doc_id(document_id, revision_number=revision_number)
        path: Path | None = None
        schema_ver: str | None = None

        if record and record.artifact_path:
            p = Path(record.artifact_path)
            if p.exists():
                path = p
                schema_ver = record.schema_version
            else:
                # Crash recovery: check if a matching staged file exists in the directory
                if p.parent.exists():
                    staged_candidates = list(p.parent.glob(f".stage_{p.name}_*"))
                    for candidate in staged_candidates:
                        try:
                            candidate_data = json.loads(candidate.read_text(encoding="utf-8"))
                            if candidate_data.get("schema_version") == "1.1.0":
                                from docagent.document_intelligence.canonical_document.migration import CDOMigrationAdapter
                                candidate_cdo = CDOMigrationAdapter.migrate_v1_1_to_v1_2(candidate_data)
                            else:
                                from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
                                candidate_cdo = CanonicalDocumentObject.model_validate(candidate_data)

                            c_hash = candidate_cdo.compute_content_hash()
                            if c_hash == record.file_hash:
                                candidate.replace(p)
                                path = p
                                schema_ver = record.schema_version
                                logger.info("Recovered committed CDO artifact from staged file %s to %s", candidate, p)
                                break
                        except Exception:
                            continue

        # Fallback to standard artifact locations if no DB record found
        if path is None and revision_number in (None, 1):
            candidates = [
                Path(f"data/artifacts/cdos/{document_id}.json"),
                Path(f"data/artifacts/cdos/doc_{document_id}.json"),
                Path(f"data/processed/{document_id}_cdo.json"),
                Path(f"data/processed/doc_{document_id}_cdo.json"),
            ]
            for c in candidates:
                if c.exists():
                    path = c
                    break

        if not path or not path.exists():
            return None

        try:
            with path.open("r", encoding="utf-8") as f:
                raw_data = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"Corrupted CDO JSON for document '{document_id}': {e}") from e

        if not isinstance(raw_data, dict):
            raise ValueError(f"Invalid CDO structure for document '{document_id}': expected JSON object")

        actual_ver = str(raw_data.get("schema_version") or schema_ver or "")
        if actual_ver and actual_ver.split(".")[0] not in ("1", ""):
            raise ValueError(
                f"Unsupported CDO schema version '{actual_ver}' for document '{document_id}'"
            )

        is_legacy = (
            actual_ver == "1.1.0"
            or ("pages" in raw_data and "reconstruction" not in raw_data)
        )

        if is_legacy:
            from docagent.document_intelligence.canonical_document.migration import (
                CDOMigrationAdapter,
            )

            cdo = CDOMigrationAdapter.migrate_v1_1_to_v1_2(raw_data)
        else:
            from docagent.document_intelligence.canonical_document.models import (
                CanonicalDocumentObject,
            )

            cdo = CanonicalDocumentObject.model_validate(raw_data)

        # Authoritative cryptographic integrity verification (AUD-01)
        self.verify_cdo_integrity(cdo, record, document_id, expected_revision=revision_number)

        return cdo
