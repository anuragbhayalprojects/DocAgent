# DocAgent — Phase 2A Independent Architecture & Implementation Audit Report

**Milestone:** Phase 2A — Modular Workflow Engine, Governed DAG Compiler and AgentCore Integration  
**Auditor:** Independent Principal Software Architect & Senior Python Systems Engineer  
**Audit Date:** November 6, 2026  
**Repository:** `/Users/anurag/Projects/DocAgent`  
**Target Branch:** `feature/page-level-document-workspace`  
**Implementation Commit Audited:** `563287d`  
**Prior Baseline Commit (Phase 1B.1 Hardening):** `463b2e8`  
**Audit Decision:** **B — CONDITIONALLY APPROVED**

---

## 1. Executive Summary

An exhaustive, evidence-based technical audit was conducted on the implementation of DocAgent Phase 2A: Modular Workflow Engine, Governed DAG Compiler, and AgentCore Integration.

The implementation was evaluated against architectural mandates ([ADR-0028](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags)), deep immutability requirements, zero-duplication policies, cryptographic CDO v1.2 lineage integrity, sandbox/security isolation, and crash resilience guarantees (including Section 2B unpromoted staging artifact recovery).

### Key Audit Findings:
1. **Zero Architectural Duplication:** The workflow engine strictly functions as a declarative compiler targeting [`TaskPlan`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py) DAGs. It reuses [`TaskManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py), [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py), [`PlanValidator`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/planning/planner.py), and [`SQLiteTaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py) without introducing second execution loops, duplicate planners, or redundant lifecycle state machines.
2. **Security & Sandboxing:** Workflow step execution is capability-based and strictly resolved through [`StepRegistry`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/registry.py). Arbitrary Python imports, code execution (`eval`, `exec`), and shell command injection are completely prevented. Parameter interpolation is purely dictionary lookup and regex path substitution.
3. **CDO v1.2 Lineage Integrity:** Workflow steps consume native CDO v1.2 models, preserve cryptographic content hashes, and snapshot immutable revisions (`r2`, `r3`) with explicit parent hash lineage (`parent_cdo_hash`) without in-place mutation.
4. **Persistence Recovery Verified:** The Section 2B persistence guarantee—ensuring committed SQLite records with unpromoted staging files survive age-based orphan cleanup (> 300s) and are promoted to canonical artifacts—was verified through automated fault injection.
5. **Full Regression Integrity:** The full test suite passed with **901 passed, 0 failures** across 75.92 seconds. The frontend built cleanly in 460ms.
6. **Bounded Findings Identified:** Three non-critical defects/limitations were uncovered and reproduced via dedicated adversarial tests:
   - *Finding 1 (Medium):* Condition expressions containing binary comparisons (e.g. `"${steps.gate.outputs.decision} == 'ESCALATE'"`) evaluate as truthy strings rather than being parsed as boolean comparisons.
   - *Finding 2 (Low):* DAGCompiler does not recursively inspect nested input dictionaries for undeclared step references at compile time.
   - *Finding 3 (Low):* `FailureAction.SKIP_DEPENDENTS` is declaratively defined in the schema but runtime currently fails the workflow when dependencies are unfulfilled.

Because all core architectural invariants, execution lifecycles, security boundaries, and persistence guarantees are satisfied, the milestone is **CONDITIONALLY APPROVED** to advance to Phase 2B, subject to the bounded remediations documented herein.

---

## 2. Git Baseline and Commit Verification

The repository baseline was verified prior to audit probing:

| Item | Value / Status | Verification Method |
| :--- | :--- | :--- |
| **Active Branch** | `feature/page-level-document-workspace` | `git status` |
| **HEAD Commit** | `563287d` | `git rev-parse HEAD` |
| **Commit Message** | `feat(workflow): implement Phase 2A modular workflow engine, governed DAG compiler, and step registry` | `git log -1` |
| **Parent Commit** | `463b2e8` (`feat(persistence): harden CDO artifact integrity verification...`) | `git log -2 --oneline` |
| **Working Tree** | Clean (`nothing to commit, working tree clean`) | `git status` |

The implementation diff between `463b2e8` and `563287d` was inspected and confirmed to be strictly confined to workflow domain logic, step registration, built-in document intelligence steps, and necessary non-breaking extensions to `AgentRuntime` for `StepStatus.SKIPPED`.

---

## 3. Architecture and AgentCore Reuse Assessment

In accordance with [ADR-0028](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags), the Workflow Engine was audited to confirm that it does not create a shadow orchestration layer:

```mermaid
flowchart TD
    subgraph Declarative_Workflow_Layer["Declarative Workflow Layer"]
        WD["WorkflowDefinition (YAML / Schema)"] --> DC["DAGCompiler"]
        DC --> CW["CompiledWorkflow"]
    end

    subgraph AgentCore_Authoritative_Runtime["AgentCore Authoritative Runtime (REUSED)"]
        CW --> TP["TaskPlan (Canonical DAG)"]
        TP --> TM["TaskManager (Lifecycle Authority)"]
        TM --> AR["AgentRuntime (Execution Loop)"]
        AR --> GWSE["GovernedWorkflowStepExecutor"]
    end

    subgraph Capability_Layer["Capability & Persistence Layer"]
        GWSE --> SR["StepRegistry (Capability Map)"]
        SR --> Steps["Standard Builtin Steps (Pure Functions)"]
        Steps --> CDO["CDO v1.2 (Deeply Immutable)"]
        AR --> SQL["SQLiteTaskRepository (Checkpoints / Events / Dual-Write)"]
    end
```

### Verification Findings:
1. **Single Lifecycle State Machine:** [`WorkflowEngine.execute_workflow()`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/execution.py#L258) delegates directly to [`TaskManager.create_task()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py#L41) and [`TaskManager.accept_task()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py#L65). The task lifecycle (`SUBMITTED -> ACCEPTED -> RUNNING -> COMPLETED / FAILED`) remains exclusively owned by `TaskManager`.
2. **Single Execution Loop:** There is no workflow execution loop. [`AgentRuntime.run_task()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L105) drives step dispatch, eligibility evaluation, timeout tracking, retries, and checkpointing.
3. **Canonical DAG Representation:** [`DAGCompiler.compile()`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/compiler.py#L72) directly transforms [`StepDefinition`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/contracts.py#L193)s into AgentCore [`PlanStep`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L158)s, packaging them into a standard [`TaskPlan`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L184).
4. **Step Execution Delegation:** [`GovernedWorkflowStepExecutor`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/execution.py#L133) implements the [`StepExecutor`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py#L43) protocol. `AgentRuntime` calls `executor.execute(step, task, context)`, maintaining complete architectural decoupling.
5. **No Database Bypass:** All workflow execution state, step completions, and events are stored exclusively via [`TaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/repository.py#L40) and [`DocumentRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/repository.py#L166) abstractions.

---

## 4. Workflow Contract and Compiler Assessment

The declarative contracts in [`contracts.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/contracts.py) and compiler logic in [`compiler.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/compiler.py) were audited:

### Schema Validation & Immutability:
- All schema models (`WorkflowDefinition`, `StepDefinition`, `ExecutionPolicy`, `RetryPolicy`, `TimeoutPolicy`, `FailurePolicy`) enforce `ConfigDict(extra="forbid", frozen=True)`.
- Extra parameters, misspelled keys, and unknown policies are immediately rejected with Pydantic validation errors (verified via adversarial tests).
- `WorkflowDefinition.compute_hash()` computes a deterministic SHA-256 hash over the normalized definition, excluding volatile runtime metadata.

### DAG Validation & Topological Ordering:
- **Cycle Detection:** Cycles (e.g. `A -> B -> A` or transitive loops) are detected via in-degree tracking during Kahn's algorithm and rejected with `WorkflowCompilationError`.
- **Self-Dependencies:** Explicitly rejected (`Step 'X' cannot depend on itself`).
- **Duplicate Step IDs:** Caught during compilation and rejected (`Duplicate step ID detected: 'X'`).
- **Dangling Dependencies:** References to non-existent prerequisite step IDs fail compilation.
- **Stable Topological Sort:** Kahn's algorithm uses a min-heap (`heapq`) on candidate step IDs with zero in-degree. Across repeated compilations of independent sibling nodes, execution order is provably deterministic and sorted lexicographically.

### Compiler Validation Limitation (Finding 2):
- Top-level parameter references like `inputs: {"param": "${steps.ghost.outputs.val}"}` are caught at compile time if `ghost` is undeclared. However, nested input references inside nested dictionaries (e.g. `inputs: {"config": {"threshold": "${steps.ghost.outputs.val}"}}`) bypass compile-time checks because `_validate_parameter_references` only iterates top-level `s.inputs.items()`.

---

## 5. Registry and Security Boundary Assessment

The step registration mechanism in [`registry.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/registry.py) and built-in step handlers in [`steps/builtins.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/steps/builtins.py) were audited for security isolation:

### Capability Isolation & Execution Safety:
1. **No Arbitrary Code Execution:** Workflows cannot specify arbitrary Python modules, classes, functions, or shell paths. A step's `step_type` must correspond to a pre-registered entry in `StepRegistry`. Unregistered types (e.g., `os.system`) fail compilation immediately.
2. **No `eval()` or `exec()`:** Parameter interpolation in [`WorkflowExecutionContext.resolve_value()`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/execution.py#L90) is strictly implemented via dictionary lookups and regex match substitution (`${inputs.key}` or `${steps.step_id.outputs.field}`).
3. **Duplicate Protection:** Re-registering an existing step type raises `DuplicateStepRegistrationError` unless `allow_override=True` is explicitly specified.
4. **Controlled Exception Handling:** Exceptions in step handlers are caught and wrapped in `StepExecutionError` with explicit retryability flags governed by `StepRegistration.retry_safe`.

### Condition Evaluator Limitation (Finding 1):
- [`GovernedWorkflowStepExecutor.execute()`](file:///Users/anurag/Projects/DocAgent/src/docagent/workflows/execution.py#L176) evaluates condition strings by resolving them with `resolve_value()` and checking:
  ```python
  if resolved_cond in (False, "False", "false", 0, "0"):
      step.transition_to(StepStatus.SKIPPED)
      return {"step_id": step.step_id, "status": "SKIPPED"}
  ```
- While direct boolean parameters (e.g. `condition="${inputs.run_optional}"` with `False`) correctly skip the step, string expressions with binary comparisons (e.g. `"${steps.gate.outputs.decision} == 'ESCALATE'"`) resolve to the literal string `"PASS == 'ESCALATE'"`. Because this non-empty string is not in `(False, "False", "false", 0, "0")`, it evaluates as truthy, preventing the step from skipping.

---

## 6. Execution Lifecycle and Failure-Handling Assessment

Execution behavior under nominal and degraded conditions was audited across the following test cases:

| Scenario / Mechanism | Expected Behavior | Observed Behavior | Status |
| :--- | :--- | :--- | :---: |
| **Sequential Execution** | Steps execute in compiled DAG order, passing outputs downstream. | Executed smoothly; downstream inputs interpolated correctly. | **PASS** |
| **Condition Skipping** | Step with `condition=False` skips execution and marks `SKIPPED`. | Step transitioned to `StepStatus.SKIPPED`; runtime handled skip without deadlocking. | **PASS** |
| **Step Timeout** | Step exceeding `timeout_seconds` fails with `STEP_TIMEOUT`. | Execution cancelled; error code `STEP_TIMEOUT` recorded; task marked `FAILED`. | **PASS** |
| **Transient Retry** | Flaky step retry succeeds within `max_retries`. | Attempt 1 failed; retry attempt 2 succeeded; task completed. | **PASS** |
| **Retry Exhaustion** | Step failing past `max_retries` halts workflow. | Max retries exhausted; step marked `FAILED`; task transitioned to `FAILED`. | **PASS** |
| **Task Cancellation** | Cancellation requested before/during run transitions to `CANCELLED`. | Runtime halts execution loop; task marked `CANCELLED`. | **PASS** |
| **Crash Resumption** | Interrupted task resumes from last uncompleted step. | Completed step 1 preserved; step 2 executed without re-running step 1. | **PASS** |
| **Skip Dependents Policy** | Step with `on_failure=SKIP_DEPENDENTS` skips downstream branch. | Task halts with `FAILED` on step failure (Finding 3). | **CAVEAT** |

### Runtime `StepStatus.SKIPPED` Enhancement Audit:
The implementation extended `AgentRuntime` to treat `StepStatus.SKIPPED` as a valid finished state alongside `StepStatus.COMPLETED`:
- `VALID_STEP_TRANSITIONS[StepStatus.RUNNING]` was updated to allow transition to `SKIPPED`.
- `_get_eligible_steps()` was updated to treat skipped prerequisites as satisfied dependencies.
- Plan completion check `all(s.status in (StepStatus.COMPLETED, StepStatus.SKIPPED) for s in plan.steps)` ensures workflows containing skipped steps terminate cleanly rather than hanging in `DEPENDENCY_DEADLOCK`.
- Regression check confirmed zero breakage to existing AgentCore planning or lifecycle tests.

---

## 7. CDO Integration and Revision Integrity Assessment

The integration between Workflow Engine steps and Canonical Document Object models was audited:

```mermaid
sequenceDiagram
    participant WF as Workflow Step (inspect_cdo)
    participant Repo as SQLiteTaskRepository
    participant CDO as CanonicalDocumentObject (r1)
    participant TF as Workflow Step (transform_cdo)
    participant CDO2 as CanonicalDocumentObject (r2)

    WF->>Repo: load_cdo_artifact("doc_id", revision_number=1)
    Repo-->>WF: Return CDO r1 (Hash verified)
    WF-->>TF: Output CDO reference (doc_id, r1, content_hash)
    TF->>CDO: cdo.snapshot(metadata_updates={"title": "New Title"})
    CDO-->>TF: Return CDO r2 (parent_cdo_hash=r1.hash, rev=2)
    TF->>Repo: save_cdo_artifact(CDO r2)
    Note over Repo: Write .stage_r2 file -> fsync<br/>Commit SQLite canonical_documents<br/>Atomic rename to final artifact
    Repo-->>TF: Confirm dual-write persisted
```

### Audited Invariants:
1. **Deep Immutability:** Revision 1 on disk and in database remained byte-for-byte identical before and after `transform_cdo` execution.
2. **Cryptographic Lineage:** The snapshot operation created revision 2 with `parent_cdo_hash == rev1.compute_content_hash()`.
3. **Overwrite Rejection:** Attempting to save a conflicting content payload for an existing `(document_id, revision_number)` raises `ValueError("Cannot overwrite immutable revision...")`.
4. **Authoritative Repository Interaction:** Built-in steps do not write directly to disk or SQLite; all operations flow through `save_cdo_artifact()` and `load_cdo_artifact()`.

---

## 8. Persistence and Crash Recovery Assessment

The persistence hardening fixes introduced in Phase 1B.1 and extended in Phase 2A were audited, focusing on crash tolerance during staged dual-writes.

### Section 2B Persistence Guarantee Verification:
*Scenario:* A process writes a staging file (`.stage_artifact_r1.json_<uuid>`), successfully commits the metadata to SQLite `canonical_documents`, but terminates before the filesystem rename can occur. The staging file sits unpromoted and ages beyond `max_age_seconds` (300 seconds).

*Verification Test:* `test_unpromoted_committed_staging_file_recovers_after_expiration` in `tests/audit/test_phase2a_adversarial_audit.py`:
1. Generated CDO v1.2 and computed authoritative SHA-256 content hash.
2. Committed SQLite record for `(document_id, revision=1)` with `artifact_path`.
3. Wrote matching staging file and artificially aged it to `mtime = now - 400.0s`.
4. Executed `reconcile_orphans(max_age_seconds=300)`.
5. **Observed Result:** `orphan_count == 0`. The staging file was **not** deleted as an orphan; instead, `reconcile_orphans()` cross-referenced SQLite, verified the cryptographic content hash, promoted the file to the target artifact path, and restored the committed document.
6. Verified subsequent `load_cdo_artifact()` successfully read the recovered artifact with 100% hash integrity.

*Genuine Orphan Cleanup:* `test_genuine_orphan_staging_file_is_cleaned_up` verified that uncommitted staging files older than 300 seconds (having no corresponding database record) are safely unlinked (`orphan_count == 1`).

---

## 9. Test Execution Evidence

All test suites were executed independently and verified:

### 1. Adversarial Audit Probe Suite
Command: `.venv/bin/pytest tests/audit/test_phase2a_adversarial_audit.py -v`
```
tests/audit/test_phase2a_adversarial_audit.py::test_workflow_engine_delegates_to_agent_core_and_records_events PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_compiler_detects_cycles_and_self_dependencies PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_compiler_rejects_duplicate_step_ids PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_compiler_deterministic_topological_sort PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_nested_parameter_validation_gap PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_registry_blocks_arbitrary_code_and_unregistered_steps PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_condition_evaluator_expression_gap PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_step_skipping_with_direct_boolean_flag PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_step_timeout_enforcement PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_skip_dependents_policy_behavior PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_cdo_inspection_and_immutable_transformation_lineage PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_unpromoted_committed_staging_file_recovers_after_expiration PASSED
tests/audit/test_phase2a_adversarial_audit.py::test_genuine_orphan_staging_file_is_cleaned_up PASSED
============================== 13 passed in 0.65s ==============================
```

### 2. Full Backend Regression Suite
Command: `.venv/bin/pytest tests/`
```
901 passed, 8 warnings in 75.92s (0:01:15)
```

### 3. Architecture Boundary Check
Command: `.venv/bin/pytest tests/unit/test_architecture_boundaries.py -v`
```
tests/unit/test_architecture_boundaries.py::test_domain_layer_has_no_internal_dependencies PASSED
tests/unit/test_architecture_boundaries.py::test_storage_layer_only_depends_on_domain PASSED
tests/unit/test_architecture_boundaries.py::test_services_only_depend_on_domain_and_storage PASSED
tests/unit/test_architecture_boundaries.py::test_observability_has_no_service_dependencies PASSED
tests/unit/test_architecture_boundaries.py::test_no_circular_imports_in_docagent PASSED
tests/unit/test_architecture_boundaries.py::test_cdo_has_no_runtime_dependencies PASSED
tests/unit/test_architecture_boundaries.py::test_ocr_parser_has_no_api_dependencies PASSED
tests/unit/test_architecture_boundaries.py::test_workflow_has_no_api_dependencies PASSED
tests/unit/test_architecture_boundaries.py::test_all_public_modules_importable PASSED
============================== 9 passed in 0.16s ===============================
```

### 4. Frontend Production Build
Command: `npm run build --prefix frontend`
```
> docagent-frontend@0.1.0 build
> tsc && vite build

vite v5.4.21 building for production...
✓ 34 modules transformed.
dist/index.html                   0.54 kB │ gzip:  0.37 kB
dist/assets/index-O9-Eu5ZW.css   28.00 kB │ gzip:  5.61 kB
dist/assets/index-CpClB3i9.js   219.40 kB │ gzip: 62.09 kB
✓ built in 460ms
```

---

## 10. Graphify Architecture Findings

Graphify AST analysis was executed against the repository:
- Command: `.venv/bin/graphify update .`
- Graph metrics: **9,065 nodes**, **23,381 edges**, **337 communities**.
- Subgraph analysis for `WorkflowEngine`, `DAGCompiler`, `AgentRuntime`, `TaskManager`:
  - `WorkflowEngine` connects directly to `DAGCompiler` and `TaskManager`.
  - `CompiledWorkflow` bridges `DAGCompiler` to `TaskPlan`.
  - `AgentRuntime` calls `GovernedWorkflowStepExecutor`, which links to `StepRegistry`.
  - Circular dependency checks across all modules confirmed **0 circular imports**.
  - All workflow imports adhere to strict forward layering (`contracts` -> `registry` -> `execution`).

---

## 11. Findings Register

### AUD-2A-01: Condition Evaluator Lacks Binary Comparison Expression Parsing
- **Severity:** Medium
- **Component:** `src/docagent/workflows/execution.py` (lines 176–183)
- **Description:** In `GovernedWorkflowStepExecutor.execute()`, step conditions are evaluated by calling `wf_ctx.resolve_value(condition)` and testing `if resolved_cond in (False, "False", "false", 0, "0"):`. If a workflow defines a binary comparison expression like `"${steps.gate.outputs.decision} == 'ESCALATE'"`, `resolve_value` resolves the string to `"PASS == 'ESCALATE'"`. Because this non-empty string is not in the truthiness falsy set, it evaluates as `True`, causing the step to execute instead of skipping.
- **Evidence:** Reproduced in `tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_condition_evaluator_expression_gap`.
- **Impact:** Conditional branches relying on equality or comparison syntax cannot safely skip steps unless the upstream step explicitly outputs a boolean value.
- **Remediation:** In Phase 2B, replace naive truthiness checking with a safe boolean AST parser (`ast.parse` with `ast.Compare` or a regex expression parser) supporting `==`, `!=`, `<`, `>` without using `eval()`. Document this constraint for Phase 2A authoring.

### AUD-2A-02: DAGCompiler Parameter Reference Validation Omits Nested Dictionaries
- **Severity:** Low
- **Component:** `src/docagent/workflows/compiler.py` (lines 116–140)
- **Description:** `DAGCompiler._validate_parameter_references` iterates over top-level `s.inputs.items()` checking `if isinstance(val, str):`. If a step's inputs contain nested dictionaries or lists containing parameter expressions (e.g. `inputs: {"config": {"threshold": "${steps.ghost.outputs.val}"}}`), the nested reference is not extracted at compile time.
- **Evidence:** Reproduced in `tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_nested_parameter_validation_gap`.
- **Impact:** Undeclared step dependencies hidden inside nested structures pass compilation unnoticed and will only fail at runtime when resolved by `WorkflowExecutionContext`.
- **Remediation:** Add a recursive walker `_extract_param_references(value: Any) -> list[str]` in `compiler.py` to inspect nested dicts and lists.

### AUD-2A-03: Declarative `FailureAction.SKIP_DEPENDENTS` Not Yet Orchestrated at Runtime
- **Severity:** Low
- **Component:** `src/docagent/workflows/contracts.py` vs `src/docagent/agent_core/runtime/runtime.py`
- **Description:** `FailureAction.SKIP_DEPENDENTS` is defined in `contracts.py` as an allowed failure policy. However, when a step fails with this action, `AgentRuntime` fails the task because dependent steps cannot execute without the failed dependency.
- **Evidence:** Reproduced in `tests/audit/test_phase2a_adversarial_audit.py::test_audit_finding_skip_dependents_policy_behavior`.
- **Impact:** Declaring `SKIP_DEPENDENTS` on a step behaves the same as `FAIL_WORKFLOW` in Phase 2A.
- **Remediation:** Wire `SKIP_DEPENDENTS` into `AgentRuntime` in Phase 2B so that unexecuted downstream dependents are marked `SKIPPED` while allowing independent parallel branches to complete.

---

## 12. Required Remediation Actions

To maintain architectural integrity, the following small, safe remediations are scheduled:

1. **Phase 2A Authoring Guidance (Immediate):**
   - Document that condition expressions in Phase 2A workflow definitions must resolve to boolean values (e.g. `condition="${inputs.enable_feature}"` or step boolean outputs `condition="${steps.gate.outputs.is_valid}"`).
2. **Compile-Time Nested Reference Scanner (Phase 2B):**
   - Introduce `_extract_param_references` in `compiler.py` to recursively collect `${...}` expressions from arbitrary JSON-serializable structures.
3. **Safe Comparison Expression Parser (Phase 2B):**
   - Implement an operator parser (`ast.Compare` or token parser) in `execution.py` to evaluate comparison expressions safely without `eval()`.
4. **Downstream Branch Skipping (Phase 2B):**
   - Enhance `AgentRuntime` to propagate `StepStatus.SKIPPED` through the dependency subgraph when a step with `FailureAction.SKIP_DEPENDENTS` fails.

---

## 13. Explicit Acceptance Decision

### Final Verdict: **B — CONDITIONALLY APPROVED**

### Justification:
- **Zero Architectural Duplication:** Genuinely leverages existing `AgentCore` runtime, planner, task manager, and SQLite persistence.
- **Complete Test Coverage:** Full suite passed with **901 passed, 0 failures**; zero regressions in any subsystem.
- **Persistence Integrity:** Pre-flight Section 2B unpromoted staging recovery verified under fault injection.
- **Security Boundaries:** Strict prohibition of arbitrary execution; capability-based dispatch; safe parameter resolution.
- **Deep Immutability:** Fully conforms to CDO v1.2 revisioning and cryptographic lineage.
- **Non-Critical Findings:** The three identified findings (condition parsing, nested reference validation, skip-dependents policy) are clearly bounded, reproduced by automated adversarial tests, and do not compromise system safety or data integrity.

### Gate Authorization:
**DocAgent Phase 2A is safe to close. The repository is AUTHORIZED to proceed to Phase 2B (Parsing, OCR & Layout Extraction).**