# ADR-0006: Three-Store Memory Architecture

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: The agent requires contextual memory across steps within a task, across historical task executions, and across persistent domain knowledge.
- **Decision**: Partition memory into three distinct stores:
  1. *Working/Task Memory*: Ephemeral state for the active task (current plan, intermediate tool outputs, active context).
  2. *Episodic Memory*: Persisted execution traces, outcomes, errors, and task histories.
  3. *Curated Memory*: Separately tagged user preferences, organization policies, validated facts, and curated domain learnings. Raw confidential documents and unverified inferences are strictly forbidden from automatic promotion to curated memory.
- **Consequences**:
  - Positive: Strong privacy boundaries; prevents memory corruption and context poisoning.
  - Negative: Requires explicit promotion workflows for curated memory.
