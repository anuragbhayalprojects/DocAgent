# ADR-0016: TaskStatus.FAILED as an Immutable Terminal State

## Context
In DocAgent, the task lifecycle transitions across multiple states: `CREATED`, `ACCEPTED`, `PLANNING`, `READY`, `RUNNING`, `WAITING_FOR_APPROVAL`, `PAUSED`, `COMPLETED`, `FAILED`, and `CANCELLED`.
During Phase 1A development, `VALID_TASK_TRANSITIONS[TaskStatus.FAILED]` initially included `{TaskStatus.RUNNING, TaskStatus.CANCELLED}` to permit task-level retries. However, allowing a task aggregate to transition out of `FAILED` back into `RUNNING` creates several critical architectural and audit issues:
1. **Audit Integrity:** Financial, legal, and regulatory compliance requires immutable audit logs. If a task that recorded fatal errors and transitioned to `FAILED` is subsequently resumed and set to `COMPLETED`, its history becomes ambiguous and difficult to audit.
2. **Step vs. Task Granularity:** DocAgent already supports retries at the step level (`PlanStep` retries from `StepStatus.FAILED -> StepStatus.READY` up to `max_retries`). A task only fails when step retries are exhausted, timeout bounds are breached, or an unrecoverable failure occurs.
3. **Reproducibility:** A failed task represents an execution snapshot that should be preserved for debugging, post-mortem analysis, and governance reporting.

## Decision
`TaskStatus.FAILED` is declared an **immutable terminal state**:
- Once a `Task` reaches `TaskStatus.FAILED`, no further state transitions are permitted (`VALID_TASK_TRANSITIONS[TaskStatus.FAILED] = set()`).
- Step-level retries continue to operate within the execution loop (`StepStatus.FAILED -> StepStatus.READY`), bounded by `max_retries`.
- If a user or orchestrator wishes to retry or re-run a task that reached terminal `FAILED` status, they must create a new task attempt (or clone the task definition) with a new `task_id`, referencing the prior task ID for lineage.
- The `AgentRuntime.run_task` and `AgentRuntime.resume_task` methods will refuse to resume or re-run any task whose status is `TaskStatus.FAILED`.

## Consequences
- **Positive:** Guarantees strict determinism, tamper-evident audit logs, and clean state machine semantics.
- **Positive:** Avoids state corruption where an already-failed task aggregate is partially re-executed.
- **Negative:** Re-running a failed task requires instantiating a new task aggregate rather than re-using an existing `task_id`.
