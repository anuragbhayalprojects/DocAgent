# ADR-0002: Agent Core as Sole Autonomous Orchestrator

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Autonomous task execution requires intent decomposition, dynamic tool selection, bounded looping, evaluation, and replanning. Subsystems (such as Document Intelligence or Memory) could attempt to autonomously drive tasks.
- **Decision**: `agent_core` is the sole autonomous orchestrator in DocAgent. All other subsystems (Document Intelligence, Knowledge, Memory, Tools, Persistence) are reactive providers invoked by or mediated through Agent Core. Agent Core remains domain-agnostic and relies on external skills and taxonomies for domain logic.
- **Consequences**:
  - Positive: Single locus of control, simplified state machines, transparent debugging, and no uncoordinated autonomous subagents running wild.
  - Negative: Agent Core must be carefully designed to prevent becoming a bloated god-object.
