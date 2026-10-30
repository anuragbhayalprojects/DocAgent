# ADR-0001: Modular Monolith Architecture and Python Package Organization

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: The DocAgent system must support complex autonomous workflows across parsing, classification, planning, calculation, persistence, and UI streaming while remaining local-first, maintainable by a small team, and efficient on Apple Silicon (16 GB unified memory).
- **Decision**: Adopt a modular monolith architecture organized as a single Python package under `src/docagent/`, with strict internal package boundaries, editable external resource folders (`config/`, `knowledge_base/`, `skills_registry/`), and a separated React/TypeScript frontend. Microservices, distributed message brokers, and separate service containers are rejected for the initial POC.
- **Consequences**:
  - Positive: Eliminates network latency, serialization overhead, distributed failure modes, and deployment complexity. Keeps memory footprint within local machine limits.
  - Negative: Requires disciplined internal import boundaries to avoid circular dependencies and tight coupling.
