"""DocAgent Persistence.

Responsibilities:
- Task state storage, append-only event logs, checkpoints, and artifacts
- SQLite WAL-mode repository adapters with single-writer concurrency
- Idempotency handling and safe task recovery/resumption
"""
