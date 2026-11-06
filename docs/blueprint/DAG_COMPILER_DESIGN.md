# DocAgent — Governed DAG Compiler & Validator Design (Phase 2A)

**Document Reference:** `docs/blueprint/DAG_COMPILER_DESIGN.md`  
**Author:** DocAgent Architecture Team  
**Date:** November 6, 2026  
**Status:** Canonical Compiler Specification  
**Implementation Target:** `src/docagent/workflows/compiler.py`

---

## 1. Architectural Philosophy

The DAG Compiler bridges high-level declarative workflow schemas (`WorkflowDefinition`) and low-level governed execution graphs (`AgentCore` `TaskPlan`).

In accordance with [ADR-0028](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags):
1. **Compilation is Decoupled from Execution:** The compiler performs pure, deterministic validation and graph analysis. It produces an immutable `CompiledWorkflow` artifact without side-effects or network calls.
2. **Deterministic Topological Sorting:** Uses Kahn's algorithm combined with a min-heap priority queue for lexicographical tie-breaking among ready nodes. Two identical workflow definitions will always yield the exact same step execution sequence.
3. **Fail-Fast Validation:** All graph structural errors, cycle detections, and unregistered step references are rejected prior to execution.

---

## 2. Compilation Pipeline

```mermaid
flowchart TD
    WD["WorkflowDefinition (YAML / Pydantic)"] --> V1["1. Schema & Step ID Uniqueness Validation"]
    V1 --> V2["2. StepRegistry Capability Resolution"]
    V2 --> V3["3. Dependency & Contract Verification"]
    V3 --> V4["4. Parameter Path Reference Validation"]
    V4 --> V5["5. Kahn's Topological Sort & Cycle Detection"]
    V5 --> V6["6. TaskPlan & PlanStep Assembly"]
    V6 --> CW["CompiledWorkflow (TaskPlan, Execution Order, Hash)"]
```

### Stage 1: Schema and ID Validation
- Verifies that `workflow.steps` is non-empty.
- Verifies that all `step_id`s within the workflow are unique.
- Verifies that step IDs conform to alphanumeric patterns (`^[a-zA-Z0-9_-]+$`).

### Stage 2: Capability Resolution
- Queries `StepRegistry.is_registered(step.step_type)`.
- If a step type is not registered, compilation halts with an explicit error naming the missing capability.

### Stage 3: Dependency Verification
- Rejects self-dependencies (`step.dependencies.contains(step.step_id)`).
- Rejects non-existent dependencies (steps depending on an ID not in the workflow).

### Stage 4: Contract and Parameter Path Checking
- Inspects `${inputs.param}` references against `workflow.input_schema`.
- Inspects `${steps.step_a.outputs.field}` references:
  - Asserts `step_a` exists in the workflow.
  - Asserts `step_a` is declared in the referencing step's `dependencies`.

### Stage 5: Kahn's Algorithm with Stable Tie-Breaking
1. Computes `in_degree` for every step in the DAG.
2. Initializes a min-heap with all nodes having `in_degree == 0`.
3. Pops the lexicographically smallest ready step `curr`.
4. Appends `curr` to `execution_order`.
5. Decrements `in_degree` of downstream dependents; if an in-degree reaches 0, pushes it onto the heap.
6. If `len(execution_order) != len(workflow.steps)`, a cycle is detected and compilation fails.

### Stage 6: AgentCore TaskPlan Generation
Translates each step in `execution_order` to an `AgentCore` `PlanStep`:
- `step_id`: Unique step identifier.
- `name`: Human-readable name.
- `operation`: Registered `step_type`.
- `parameters`: Resolved input/output mapping expressions, policies, and conditions.
- `dependencies`: List of prerequisite step IDs.
- `max_retries`: Step-level or workflow-level retry policy.
