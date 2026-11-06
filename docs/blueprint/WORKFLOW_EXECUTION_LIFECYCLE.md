# DocAgent — Workflow Execution Lifecycle & Runtime Governance (Phase 2A)

**Document Reference:** `docs/blueprint/WORKFLOW_EXECUTION_LIFECYCLE.md`  
**Author:** DocAgent Architecture Team  
**Date:** November 6, 2026  
**Status:** Canonical Lifecycle Specification  
**Implementation Target:** `src/docagent/workflows/execution.py`

---

## 1. Lifecycle State Machine

The Workflow Engine operates within the governed lifecycle infrastructure of `AgentCore`:

```mermaid
stateDiagram-v2
    [*] --> CREATED: Workflow Compiled
    CREATED --> VALIDATING: Inspect Inputs
    VALIDATING --> READY: Validation Passed
    VALIDATING --> FAILED: Invalid Inputs
    READY --> RUNNING: Engine Dispatched
    READY --> PAUSED: Manually Suspended
    READY --> CANCELLED: External Abort
    
    RUNNING --> COMPLETED: All Steps Done
    RUNNING --> FAILED: Step Failure / Deadlock
    RUNNING --> PAUSED: Resource Contention / Human Gate
    RUNNING --> CANCELLED: Cancellation Request
    
    PAUSED --> RUNNING: Resumed
    PAUSED --> CANCELLED: Cancelled
    
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

---

## 2. Step Lifecycle State Transitions

Each step follows a strictly validated progression:

```
PENDING ──> READY ──> RUNNING ──┬──> COMPLETED
  │           │          │      │
  │           │          │      └──> FAILED ──> RETRYING ──> RUNNING
  │           │          │
  └───────────┴──────────┴─────────> SKIPPED / CANCELLED
```

### Transition Invariants
- `PENDING -> READY`: A step transitions to `READY` when all prerequisite dependencies have reached `COMPLETED` or `SKIPPED`.
- `READY -> RUNNING`: The step is actively dispatched to `GovernedWorkflowStepExecutor`.
- `RUNNING -> COMPLETED`: Execution handler succeeds within the allotted deadline.
- `RUNNING -> SKIPPED`: When a step's declarative condition evaluates to `False`, the step transitions directly to `SKIPPED`.
- `RUNNING -> FAILED`: Handler raises an unhandled exception or exceeds step deadline.
- `FAILED -> RETRYING`: If the error is retryable and `attempt_number <= max_retries`, the step is retried.
- Terminal States: `COMPLETED`, `SKIPPED`, and `CANCELLED`. Once reached, no further transitions are permitted.

---

## 3. Checkpointing and Crash Recovery

### State Snapshots in SQLite
After every individual step transition:
1. `StepExecution` record is written to SQLite (`save_step_completion`).
2. `TaskCheckpoint` is recorded with current progress and cumulative context.
3. An append-only `TaskEvent` is recorded in `task_events`.

### Crash Resumption Protocol
When `engine.resume_workflow(task_id)` is invoked:
1. Retrieves task and plan from `SQLiteTaskRepository`.
2. Inspects steps: any step that was interrupted mid-flight (`status == RUNNING`) is safely reset to `READY`.
3. Preserves outputs of all already `COMPLETED` steps in the execution context.
4. Resumes the bounded execution loop from the first uncompleted step.

---

## 4. CDO Immutability and Revision Traceability

When a workflow interacts with the Canonical Document Object (CDO v1.2):
1. **Traceability:** Workflow execution records the `document_id`, `revision_number`, and cryptographic `content_hash` of every CDO accessed or created.
2. **Immutability Protection:** Steps never mutate existing CDO objects. Any modification creates a new versioned snapshot (`revision_number + 1`, `parent_cdo_hash: str`).
3. **Dual-Write Safety:** Persisting the new CDO utilizes the Phase 1B.1 failure-safe staged-write protocol, guaranteeing that unpromoted staging files are protected and recovered.
