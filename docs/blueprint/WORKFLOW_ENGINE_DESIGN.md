# DocAgent — Reusable Workflow Engine Design & Agent Core Compilation Contract

**Document Reference:** `docs/blueprint/WORKFLOW_ENGINE_DESIGN.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Approved Architecture Contract  
**Date:** 2026-11-06  
**Context:** Declarative Workflow Compilation Targeting Agent Core TaskPlan DAGs

---

## 1. Architectural Philosophy & Non-Negotiable Boundaries

The DocAgent Workflow Engine provides the flexibility of an N8N-style workflow pipeline (sequential steps, conditional branching, page-level map-reduce, retries, checkpointing, and human approval) while strictly adhering to [ADR-0028](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags):

### Core Architectural Axioms
1. **Zero Runtime Duplication:** The Workflow Engine is strictly a **declarative DAG compiler**, not an independent execution daemon. It compiles workflow templates into `AgentCore` [`TaskPlan`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L183) instances.
2. **Single Governed Execution Loop:** Execution is delegated entirely to the existing [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L88), [`TaskManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py#L30), and [`PermissionBroker`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py).
3. **Deterministic Persistence:** State snapshots, step progress, audit events, and crash resumption use the existing [`SQLiteTaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py#L215).
4. **Reproducibility Guarantee:** Every workflow execution immutably logs the template version, configuration hash, document content hash, and execution timestamp.

---

## 2. Reused vs Extended Agent Core Infrastructure

To prevent duplicate abstractions, the exact boundary between existing and extended components is specified:

| Agent Core Component | Action | Reused Without Modification | Extended / Adapted |
| :--- | :---: | :--- | :--- |
| **`TaskManager`** | **REUSE** | Full task lifecycle state machine (`CREATED`, `ACCEPTED`, `RUNNING`, `PAUSED`, `WAITING_FOR_APPROVAL`, `COMPLETED`, `FAILED`, `CANCELLED`). | None needed. |
| **`AgentRuntime`** | **REUSE** | Bounded execution loop, step retry policies, timeout enforcement, consecutive failure limits, crash resumption logic. | None needed. |
| **`TaskPlan` & `PlanStep`** | **REUSE** | Strongly-typed step models, step dependencies, execution histories, DAG structure. | None needed. |
| **`PlanValidator`** | **REUSE** | Kahn's algorithm topological sorting, circular dependency rejection, missing dependency detection. | None needed. |
| **`PermissionBroker`** | **REUSE** | Level 1 / Level 2 permission checks before every step execution. | None needed. |
| **`TaskRepository` (SQLite)** | **REUSE** | Transactional step state updates, busy-timeout handling, checkpoint storage, audit events. | None needed. |
| **`WorkflowEngine`** | **NEW** | N/A | **NEW:** Consumes declarative YAML workflow templates and compiles them into valid `TaskPlan` DAGs. |
| **`WorkflowStepAdapter`** | **NEW** | N/A | **NEW:** Step executor adapter that bridges `PlanStep.operation` to registered tools or model gateway calls. |

---

## 3. Workflow Template Schema & Versioning

Workflow templates are declared in YAML under `config/workflows/` (e.g. `standard_extraction.yaml`, `financial_due_diligence.yaml`):

```yaml
# Schema: WorkflowDefinition v1.0.0
workflow_id: "financial_due_diligence"
version: "1.2.0"
name: "Financial Statement Due Diligence Workflow"
description: "Deterministic page extraction, table reconstruction, balance sheet reconciliation, and variance analysis."

inputs:
  source_path:
    type: "string"
    required: true
    description: "Path to raw document file"
  reporting_period:
    type: "string"
    required: false
    default: "annual"
  enable_specialized_ocr:
    type: "boolean"
    required: false
    default: false

policies:
  failure_policy: "fail_fast"          # fail_fast | continue_on_optional
  max_retries_per_step: 2
  step_timeout_seconds: 60.0
  max_concurrent_pages: 4             # CPU parallel map limit (subject to ResourceManager)

steps:
  # Step 1: Pre-flight format & modality detection
  - id: "detect_modality"
    name: "Detect Document Modality"
    operation: "document.detect_format"
    parameters:
      source_path: "${inputs.source_path}"
    dependencies: []

  # Step 2: Intelligent Strategy Planning
  - id: "plan_strategy"
    name: "Plan Document Processing Strategy"
    operation: "document.plan_strategy"
    parameters:
      source_path: "${inputs.source_path}"
      modality: "${steps.detect_modality.outputs.modality}"
    dependencies: ["detect_modality"]

  # Step 3: Page-Level Map-Reduce Extraction
  - id: "extract_pages"
    name: "Page Extraction Map-Reduce"
    type: "map_reduce"
    map_target: "pages"                # Expands per page at runtime
    concurrency_limit: "${policies.max_concurrent_pages}"
    step_template:
      operation: "document.extract_page_reconstruction"
      parameters:
        page_number: "${item.page_number}"
        strategy: "${steps.plan_strategy.outputs.page_strategies[item.page_number]}"
    dependencies: ["plan_strategy"]

  # Step 4: Active Quality Assurance Gate
  - id: "qa_gatekeeper"
    name: "Active Fidelity & QA Gate"
    operation: "document.validate_qa_gates"
    parameters:
      extraction_results: "${steps.extract_pages.outputs}"
    dependencies: ["extract_pages"]

  # Step 5: Conditional Branching: Escalation on Low Quality
  - id: "escalate_pages"
    name: "Specialized OCR Escalation"
    condition: "${steps.qa_gatekeeper.outputs.decision} == 'ESCALATE'"
    operation: "document.escalate_pages"
    parameters:
      pages_to_escalate: "${steps.qa_gatekeeper.outputs.escalate_page_numbers}"
      processor: "surya_ocr"
    dependencies: ["qa_gatekeeper"]

  # Step 6: CDO v1.2 Assembly
  - id: "assemble_cdo"
    name: "Assemble Canonical Document Object"
    operation: "document.assemble_cdo"
    parameters:
      source_path: "${inputs.source_path}"
      extraction_outputs: "${steps.extract_pages.outputs}"
      escalation_outputs: "${steps.escalate_pages.outputs}"
    dependencies: ["qa_gatekeeper", "escalate_pages"]

  # Step 7: Domain Reasoning: Financial Balance Sheet Equation Check
  - id: "verify_balance_sheet"
    name: "Financial Balance Sheet Verification"
    operation: "reasoning.verify_balance_sheet"
    parameters:
      cdo_ref: "${steps.assemble_cdo.outputs.cdo_id}"
    dependencies: ["assemble_cdo"]

  # Step 8: Optional Human Review Checkpoint if Inconsistency Detected
  - id: "human_review_checkpoint"
    name: "Human Review Checkpoint"
    type: "human_approval"
    condition: "${steps.verify_balance_sheet.outputs.has_unresolved_variance} == true"
    approval_prompt: "Balance sheet variance detected. Review required before report generation."
    dependencies: ["verify_balance_sheet"]

  # Step 9: Deliverable Report Generation
  - id: "generate_deliverable"
    name: "Generate Verified Deliverable"
    operation: "reporting.build_deliverable"
    parameters:
      cdo_ref: "${steps.assemble_cdo.outputs.cdo_id}"
      findings: "${steps.verify_balance_sheet.outputs}"
    dependencies: ["assemble_cdo", "human_review_checkpoint"]

outputs:
  cdo_id: "${steps.assemble_cdo.outputs.cdo_id}"
  report_path: "${steps.generate_deliverable.outputs.artifact_path}"
  qa_status: "${steps.qa_gatekeeper.outputs.decision}"
```

---

## 4. Compilation Contract: From Workflow Template to Agent Core TaskPlan

The `WorkflowEngine.compile()` method translates declarative workflow steps into an executable DAG of `PlanStep` instances:

```mermaid
flowchart TD
    YAML[Workflow YAML Template] --> WFE[WorkflowEngine Compiler]
    INPUTS[Caller Inputs + Config] --> WFE
    PRE[Pre-flight Document Inspection] --> WFE
    
    WFE --> EXP[1. Variable Expression Resolution]
    EXP --> COND[2. Static Condition Evaluation]
    COND --> MAP[3. Page Map-Reduce Expansion]
    MAP --> DAG[4. Dependency Graph Construction]
    DAG --> VAL[5. Kahn's Algorithm Cycle Validation]
    VAL --> TP[AgentCore TaskPlan]
```

### Compilation Rules
1. **Step Identification:** Every compiled step is assigned a unique, deterministic ID:
   - Standard step: `step.id` (e.g. `detect_modality`).
   - Map-expanded page step: `f"{step.id}_p{page_num}"` (e.g. `extract_pages_p1`, `extract_pages_p2`).
2. **Dependency Resolution:**
   - If Step C depends on Step B, `Step C.dependencies = ["Step B"]`.
   - If Step C depends on a map step `extract_pages`, Step C depends on all expanded page step IDs: `["extract_pages_p1", "extract_pages_p2", ...]`.
3. **Kahn's Algorithm Cycle Validation:** The compiled plan is passed through [`PlanValidator.validate(plan)`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/planning/planner.py#L32). If a cycle or dangling dependency is detected, compilation fails immediately with `PlanValidationError`.

---

## 5. Execution Semantics & Runtime Governance

### 5.1 Sequential Execution
Steps with a linear dependency chain (`A -> B -> C`) execute in strict order. Step B transitions from `PENDING` to `READY` only after Step A achieves `StepStatus.COMPLETED`.

### 5.2 Conditional Branching
- Step conditions are evaluated before execution:
  - If the condition evaluates to `True`, the step transitions `READY -> RUNNING`.
  - If the condition evaluates to `False`, the step transitions directly to `StepStatus.SKIPPED`.
- Downstream steps that depend on a skipped step proceed normally if the skipped step was marked `optional: true` or was part of an alternative branch.

### 5.3 Page-Level Map-Reduce & Concurrency Control
- **Map Phase (Page Extraction):** Page extraction steps (e.g. `extract_pages_p1`, `extract_pages_p2`) run independently.
  - Deterministic CPU tasks (PDFium vector parsing, layout geometry, table clustering) can execute concurrently up to `max_concurrent_pages` (constrained by available CPU cores).
  - Heavy AI tasks (Surya OCR, Gemma 3 4B, Qwen 2.5 7B) pass through [`ResourceManager.acquire_execution_slot()`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/resource_manager.py#L178), which strictly limits execution to **1 concurrent heavy inference** on Apple Silicon to prevent unified memory thrashing.
- **Reduce Phase (CDO Assembly):** The reduction step depends on all mapped page steps completing, aggregating page outputs into the final CDO v1.2 object.

### 5.4 Checkpointing, Failure Handling & Crash Recovery
- **Atomic State Snapshots:** After every completed step, [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L88) updates step status in SQLite and records an append-only [`TaskEvent`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L223).
- **Crash Recovery:** If the application restarts or crashes mid-execution:
  - `AgentRuntime.resume_task(task_id)` retrieves the task from `SQLiteTaskRepository`.
  - Any step marked `RUNNING` at crash time is safely reset to `READY` (idempotent retry).
  - Already `COMPLETED` steps are preserved; their cached outputs are loaded into cumulative execution context.
  - Execution resumes from the first uncompleted step without re-running prior work.
- **Retry Policy:** Transient failures (e.g. brief timeout) retry up to `max_retries_per_step` (default 2) with exponential backoff.
- **Fatal Failures:** Non-retryable errors transition the task to `TaskStatus.FAILED`.

### 5.5 Human Approval Checkpoints (`WAITING_FOR_APPROVAL`)
- When a workflow step specifies `type: "human_approval"` or when an active QA gate requires manual sign-off:
  - `AgentRuntime` transitions the task to `TaskStatus.WAITING_FOR_APPROVAL`.
  - The bounded execution loop exits safely without holding active compute or semaphore locks.
  - The user reviews the finding in the Document Workspace UI.
  - Upon user approval (`POST /api/v1/tasks/{id}/approve`), the task transitions back to `TaskStatus.RUNNING` and resumes execution.

### 5.6 Cancellation
- Calling `cancel_task(task_id)` transitions running and pending steps to `StepStatus.CANCELLED`, releases any held `ResourceManager` slots immediately, and sets the task status to `TaskStatus.CANCELLED`. Leaked locks are prevented via `finally` blocks.

---

## 6. Reproducibility & Audit Provenance

Every executed workflow records an immutable reproducibility manifest in the task's final [`TaskResult`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L201):

```json
{
  "workflow_id": "financial_due_diligence",
  "workflow_version": "1.2.0",
  "template_hash": "sha256:7f8a9b...",
  "config_hash": "sha256:3c8976...",
  "document_id": "doc_0e13ec139c01cccf",
  "document_content_hash": "sha256:0e13ec13...",
  "cdo_schema_version": "1.2.0",
  "execution_id": "exec_550e8400-e29b-41d4-a716-446655440000",
  "started_at": "2026-11-06T10:45:00Z",
  "completed_at": "2026-11-06T10:45:48Z",
  "total_duration_seconds": 48.2,
  "steps_completed": 12,
  "steps_skipped": 1,
  "hardware_platform": "Apple Silicon M5, 16GB"
}
```
This guarantees that any audit or regulatory inquiry can verify the exact code, configuration, weights, and input files used to produce any deliverable.
