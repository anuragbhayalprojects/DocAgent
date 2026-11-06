"""DocAgent Persistence.

Responsibilities:
- Task state storage, append-only event logs, checkpoints, and artifacts
- SQLite WAL-mode repository adapters with single-writer concurrency
- Idempotency handling and safe task recovery/resumption
"""

from docagent.persistence.repository import (
    CDOIntegrityError,
    DocumentJobRecord,
    DocumentRepository,
    TaskRepository,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository

__all__ = [
    "CDOIntegrityError",
    "DocumentJobRecord",
    "DocumentRepository",
    "SQLiteTaskRepository",
    "TaskRepository",
]
