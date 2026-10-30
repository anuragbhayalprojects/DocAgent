# ADR-0009: SQLite WAL with Single-Writer Concurrency for Initial Persistence

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: DocAgent requires reliable local persistence for task state, append-only events, checkpoints, artifacts, and full-text search. Running external database servers (PostgreSQL, Redis) adds operational overhead incompatible with a lightweight local POC.
- **Decision**: Use SQLite in Write-Ahead Logging (`WAL`) mode with a single backend writer, short transactions, and an explicit busy timeout (30s). Full-text indexing is provided via SQLite FTS5 extension.
- **Consequences**:
  - Positive: Zero configuration, zero external daemon dependencies, highly robust atomic transactions, and fast concurrent read performance.
  - Negative: Write operations must be serialized through a single writer process.
