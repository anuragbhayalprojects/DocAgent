# DocAgent — Agent Core & Task Lifecycle Architecture
**Status:** Approved & Implemented (Phase 1A Baseline)  
**Author:** Lead Software Architect & Founding Engineer  
**Date:** 2026-10-30  
**Repository Branch:** `feature/agent-core-task-lifecycle`  

---

## 1. System Overview & Core Purpose

DocAgent is an autonomous, persistent, local-first, general-purpose document intelligence agent. Unlike conventional OCR wrappers or stateless chatbot pipelines, DocAgent is driven by an autonomous **Agent Core** that orchestrates durable, multi-step document understanding and analytical tasks.

The Agent Core provides:
- **Durable Task Lifecycle:** Explicit, strongly typed task lifecycle and plan step state machines.
- **DAG Dependency Planning:** Validated execution plans modeled as Directed Acyclic Graphs (DAG) with Kahn's algorithm cycle detection.
- **Bounded Execution Engine:** Controlled execution loops with strict timeouts, retry policies, consecutive failure caps, and step iteration bounds.
- **Crash Recovery & Resumption:** State persistence and checkpoint snapshots enabling interrupted tasks to resume from the point of interruption without re-executing completed work.
- **Transactional Persistence:** SQLite storage configured with Write-Ahead Logging (WAL) and foreign key constraints for ACID safety.
- **Structured Observability:** Audit trails and append-only event logging with strict zero-leakage redaction of confidential document contents and secrets.

---

## 2. Domain Models & Subsystem Architecture

The Agent Core domain models are implemented in [`src/docagent/agent_core/domain.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py) using Pydantic v2 schemas:

```
src/docagent/
├── agent_core/
│   ├── domain.py                     # Strongly typed task models and state machines
│   ├── task_manager/
│   │   ├── __init__.py
│   │   └── manager.py                # TaskManager: lifecycle orchestration & validation
│   ├── planning/
│   │   ├── __init__.py
│   │   └── planner.py                # Planner interface, PlanValidator, DeterministicPlanner
│   ├── execution_loop/
│   │   ├── __init__.py
│   │   └── executor.py               # StepExecutor interface, DeterministicStepExecutor
│   └── runtime/
│       ├── __init__.py
│       └── runtime.py                # AgentRuntime: bounded execution loop & recovery
├── persistence/
│   ├── repository.py                 # Abstract TaskRepository interface
│   └── sqlite_repository.py          # SQLiteTaskRepository (WAL mode, transactions, JSON)
└── observability/
    └── events.py                     # EventRecorder & secret sanitization
```

### Core Domain Entities

1. **`Task`**: Root aggregate entity representing an objective, execution plan, progress, errors, status, and result.
2. **`TaskObjective`**: User-defined goal, domain hints, expected deliverables, and success criteria.
3. **`TaskContext`**: Runtime state holding input document references, metadata, and cumulative variables.
4. **`TaskPlan`**: Execution specification consisting of an ordered collection of interdependent `PlanStep` units.
5. **`PlanStep`**: Granular unit of execution with assigned operation, input parameters, retry rules, and explicit dependencies.
6. **`StepExecution`**: Immutable record of an individual execution attempt (timing, outputs, errors, status).
7. **`TaskCheckpoint`**: Point-in-time state snapshot allowing durable task recovery and rollback.
8. **`TaskEvent`**: Append-only telemetry and audit event.
9. **`TaskResult`**: Verified deliverables, summaries, and output artifacts produced by completed tasks.

---

## 3. Finite State Machines & State Transitions

### Task State Machine

Task transitions are enforced by `Task.transition_to(new_status)`:

```
[ CREATED ] ──────> [ ACCEPTED ] ──────> [ PLANNING ]
                         │                    │
                         │                    ▼
                         │               [ READY ]
                         │                    │
                         │                    ▼
                         └──────────────> [ RUNNING ] <─────────────┐
                                              │   ▲                 │
                                              │   │ (resume)        │ (resume)
                                              ├───┴─────────> [ PAUSED ]
                                              ├───┴─────────> [ WAITING_FOR_APPROVAL ]
                                              │
                                              ├─────────────> [ COMPLETED ] (terminal)
                                              └─────────────> [ FAILED ]    (terminal - ADR-0016)
                                                      
* CANCELLED (terminal) can be reached from: CREATED, ACCEPTED, PLANNING, READY, RUNNING, PAUSED, WAITING_FOR_APPROVAL

> **Lifecycle Governance (ADR-0016):**
> - **Task-Level Failure (`TaskStatus.FAILED`):** Strictly terminal. No further transitions or resumptions are permitted once a task aggregate reaches `FAILED`. To retry a failed task, a new task instance must be initialized, preserving immutable compliance history.
> - **Step-Level Retries (`StepStatus.FAILED`):** Transient. Individual plan steps may transition `RUNNING -> FAILED -> READY` for re-execution within the bounded loop until `max_retries` is exhausted.
> - **Resumption:** Permitted exclusively for non-terminal states (`PAUSED`, `WAITING_FOR_APPROVAL`, or crash-interrupted `RUNNING` tasks). Terminal states (`COMPLETED`, `CANCELLED`, `FAILED`) refuse resumption.
```

### Step State Machine

Plan steps follow a strict state machine validated in `PlanStep.transition_to(new_status)`:

```
[ PENDING ] ──────> [ READY ] ──────> [ RUNNING ] ──────> [ COMPLETED ] (terminal)
    │                  │                   │
    │                  │                   ├───> [ FAILED ] (retry exhausted / terminal)
    │                  │                   │         │
    │                  │                   │         ▼ (retry)
    │                  │                   └────> [ READY ]
    │                  │                             │
    └──────────────────┴─────────────────────────────┴──> [ SKIPPED ] / [ CANCELLED ] (terminal)
```

---

## 4. Directed Acyclic Graph (DAG) Planning & Cycle Detection

Plans are validated by `PlanValidator.validate_or_raise()` using **Kahn's Algorithm for Topological Sorting**:
1. Compute in-degree counts for all steps based on declared `dependencies`.
2. Verify all dependency identifiers exist in the plan (rejecting missing dependencies).
3. Detect self-dependencies ($A \to A$).
4. Queue steps with zero in-degree dependencies.
5. Dequeue steps, decrement neighbor in-degrees, and collect visited count.
6. If `visited_count < total_steps`, a dependency cycle exists and `PlanValidationError` is raised.

---

## 5. Bounded Agent Runtime & Execution Loop

The `AgentRuntime` enforces deterministic task progression with configurable boundary limits:

```python
class RuntimeLimits(BaseModel):
    max_execution_steps: int = 50
    max_retries_per_step: int = 3
    task_timeout_seconds: float = 300.0
    step_timeout_seconds: float = 60.0
    max_consecutive_failures: int = 3
```

Execution Loop Cycle:
1. Load task aggregate and verify task is not cancelled.
2. Resolve eligible steps: all prerequisite steps in `dependencies` must be in `COMPLETED` status.
3. Transition eligible step from `PENDING` $\to$ `READY` $\to$ `RUNNING`.
4. Execute operation via `StepExecutor.execute()`.
5. On success: record `StepExecution`, transition step to `COMPLETED`, persist checkpoint, update task progress.
6. On retryable failure: increment retry count, record failure in execution history, transition step to `READY` if retries remain.
7. On non-retryable failure or retry exhaustion: transition step to `FAILED`, record task error, and transition task to `FAILED`.
8. Check termination conditions: all steps `COMPLETED`, step iteration budget exceeded, or timeout elapsed.

---

## 6. End-to-End Task Execution Flow (Mermaid Sequence Diagram)

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant TM as TaskManager
    participant AR as AgentRuntime
    participant PL as DeterministicPlanner
    participant PV as PlanValidator
    participant SE as DeterministicStepExecutor
    participant DB as SQLiteTaskRepository
    participant EV as EventRecorder

    Client->>TM: create_task(objective, context)
    TM->>DB: save_task(Task[CREATED])
    TM->>EV: record(TASK_CREATED)
    TM-->>Client: Task instance

    Client->>AR: run_task(task_id)
    AR->>TM: accept_task(task_id)
    TM->>DB: update_task_status(ACCEPTED)
    TM->>EV: record(TASK_ACCEPTED)

    AR->>TM: update_status(PLANNING)
    AR->>PL: create_plan(task)
    PL-->>AR: TaskPlan
    AR->>PV: validate_or_raise(TaskPlan)
    PV-->>AR: Plan Valid (No DAG Cycles)
    AR->>DB: save_plan(TaskPlan)
    AR->>TM: update_status(READY)

    AR->>TM: update_status(RUNNING)
    TM->>DB: update_task_status(RUNNING)

    loop Bounded Execution Loop
        AR->>AR: _get_eligible_steps() [Prerequisites COMPLETED]
        AR->>DB: update_step_status(step_id, READY)
        AR->>DB: update_step_status(step_id, RUNNING)
        AR->>EV: record(STEP_STARTED)
        
        AR->>SE: execute(step, cumulative_context)
        alt Step Succeeded
            SE-->>AR: step_output
            AR->>DB: save_step_execution(StepExecution[COMPLETED])
            AR->>DB: update_step_status(step_id, COMPLETED)
            AR->>EV: record(STEP_COMPLETED)
            AR->>TM: update_progress(task_id, percentage)
            AR->>TM: save_checkpoint(task_id, step_id, snapshot)
            AR->>DB: save_checkpoint(TaskCheckpoint)
        else Step Failed (Retryable)
            SE-->>AR: raise StepExecutionError(retryable=True)
            AR->>DB: save_step_execution(StepExecution[FAILED])
            AR->>DB: update_step_status(step_id, READY)
            AR->>EV: record(RETRY_ATTEMPT)
        end
    end

    AR->>AR: _complete_task()
    AR->>DB: save_task_result(TaskResult[COMPLETED])
    AR->>TM: update_status(COMPLETED)
    AR->>EV: record(TASK_COMPLETED)
    AR-->>Client: Completed Task with Result
```

---

## 7. Crash Recovery & Resumption Design

If the DocAgent process terminates unexpectedly during task execution:
1. `SQLiteTaskRepository` guarantees no database corruption due to SQLite WAL mode and atomic transactions.
2. The latest valid task progress and completed steps are safely persisted.
3. Upon calling `AgentRuntime.resume_task(task_id)`:
   - The task and its plan are reloaded from disk.
   - Any step left in `RUNNING` status (interrupted mid-execution) is identified and safely reset to `READY`.
   - Steps that already attained `COMPLETED` status retain their outputs and are **never re-executed**.
   - Context is reconstructed by accumulating outputs from all completed steps.
   - The execution loop resumes from the first incomplete eligible step.

---

## 8. Observability & Data Protection

All lifecycle operations emit structured events via `EventRecorder`:
- **Redaction Protocol:** Payloads undergo recursive sanitization before persistence or log emission. Keys matching `token`, `secret`, `api_key`, `authorization`, `password`, or `raw_content` are automatically scrubbed and replaced with `"[REDACTED]"`.
- **Audit Separation:** Event payloads capture structural metadata (step IDs, durations, status codes) rather than proprietary document text.
- **Correlation ID Tracking:** Each event maintains a correlation ID for traceability across execution sessions.
