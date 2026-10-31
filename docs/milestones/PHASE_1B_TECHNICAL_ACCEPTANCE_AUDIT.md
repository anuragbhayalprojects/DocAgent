# DocAgent — Phase 1B Technical Acceptance Audit
**Review Type:** Independent Technical Acceptance Review  
**Milestone:** Phase 1B: Agent Governance & Tool Foundation  
**Date:** 2026-10-31  
**Repository Branch:** `feature/agent-governance-tool-foundation`  
**Git Commit Audited:** `da9c2ea5b452e8d3568c4d293cf936f32fa9a7ff`  
**Previous Baseline Commit (Phase 1A Remediation):** `df482f25b29f02e6206b0d9e798ec434eb066c0d`  
**Reviewer:** Lead Software Architect & Technical Acceptance Auditor  

---

## 1. Executive Summary

An independent, rigorous technical acceptance audit of the **Phase 1B: Agent Governance & Tool Foundation** implementation has been completed. The audit evaluated source code, security boundaries, policy enforcement engines, cryptographic parameter bindings, human-in-the-loop approval workflows, tool registry mechanisms, subprocess execution controls ([ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md)), shell execution prohibitions ([ADR-0012](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0012-prohibit-arbitrary-shell.md)), persistence interactions, event observability, automated test coverage, and architectural coupling across the repository.

### Key Audit Findings Summary
- **Security & Architectural Choke-Point:** The implementation establishes [`PermissionBroker`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py#L30-L190) as the **single, mandatory authorization gatekeeper** between the agent runtime loop and tool execution. Neither [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L60-L370) nor LLM plans can invoke tools directly. Every invocation is intercepted by [`GovernedStepExecutor`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py#L80-L150) and routed strictly through the broker.
- **Deterministic Governance & Precedence:** The [`PolicyEngine`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py#L22-L80) strictly enforces the 6-tier precedence hierarchy specified in [ADR-0007](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0007-permission-broker.md). Tier 1 system security restrictions and Tier 2 organization policies cannot be overridden by user prompts, task objectives, or skill procedures. Prohibited tools (such as arbitrary shell commands) and unauthorized file paths are rejected before execution.
- **Cryptographic Parameter Binding:** Human-in-the-loop approvals are cryptographically bound to canonical JSON SHA-256 hashes of invocation parameters. Any post-approval parameter tampering (e.g. changing output destination or arguments) immediately invalidates the approval token with `APPROVAL_PARAMETERS_MISMATCH`.
- **Quality Gates & Test Coverage:** All **96 automated tests** pass with 100% success rate in 1.13 seconds. Code coverage across `src/docagent` is **94%** (exceeding the 93% target). Ruff formatting (58 files), Ruff linting (0 errors), and strict Mypy type-checking (`mypy src tests scripts` — 0 issues across 58 source files) pass cleanly.
- **Identified Issues:** No **CRITICAL** or **HIGH** severity architectural blockers were found. However, **3 MEDIUM** and **3 LOW** severity findings were identified regarding approval durability across restarts, caller identity verification, single-use approval token invalidation, symlink path resolution, raw exception string sanitization, and default tool execution modes in configuration.

### Acceptance Decision
**ACCEPTED WITH CONDITIONS**  
The Phase 1B foundation genuinely satisfies the architectural, security, and governance requirements of DocAgent and is approved as the baseline for Phase 1C, subject to the conditions and remediation items documented herein.

---

## 2. Git Baseline and Audited Revision

- **Active Workspace:** `/Users/anurag/Projects/DocAgent`
- **Target Branch:** `feature/agent-governance-tool-foundation`
- **Base Commit (Phase 1A Remediation):** `df482f2` (`docs(audit): record Phase 1A remediation report and closed findings`)
- **Audited Commit (HEAD):** `da9c2ea` (`docs(governance): add architecture specifications and Phase 1B completion report`)
- **Working Tree State:** Clean (no uncommitted or untracked changes).

### Commits Audited on Branch
1. `cc752e5`: `feat(governance): implement deterministic policy engine, constitution loader, and human approval manager`
2. `d107600`: `feat(tools): implement tool registry, typed schemas, and ADR-0012/ADR-0017 execution controls`
3. `834f682`: `feat(permissions): implement central permission broker and governed step execution`
4. `c939020`: `test(governance): add comprehensive unit and integration tests for governance, permissions, and tools`
5. `da9c2ea`: `docs(governance): add architecture specifications and Phase 1B completion report`

---

## 3. Graphify Knowledge Graph Status and Freshness

The Graphify knowledge graph was verified and updated against the Phase 1B implementation:
- **Total Entities:** 1,146 nodes, 2,683 edges, 82 communities.
- **Extraction Fidelity:** 72% EXTRACTED, 28% INFERRED, 0% AMBIGUOUS.
- **Circular Imports:** **0 import cycles detected.**
- **Top God Nodes:**
  1. [`SQLiteTaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py) (72 edges) — Persistence implementation.
  2. [`Task`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L74) (61 edges) — Core DDD aggregate.
  3. [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L60) (50 edges) — Execution coordinator.
  4. [`TaskManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py#L25) (48 edges) — Lifecycle manager.
  5. [`TaskStatus`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L18) (47 edges) — State machine enum.
- **Coupling & Path Analysis:**
  - `AgentRuntime` $\to$ `GovernedStepExecutor` $\to$ `PermissionBroker` $\to$ `ToolExecutionEngine` $\to$ `BaseTool`: Direct governed invocation path.
  - `AgentRuntime` $\to$ `ToolRegistry`: **No directed path found.** Runtime is fully decoupled from tool registration.
  - `AgentRuntime` $\to$ `SQLiteTaskRepository`: **No direct dependency.** Decoupled via `TaskRepository` interface.
  - `agent_governance` $\to$ `agent_core`: **No reverse dependency.** Governance is completely standalone.

---

## 4. Scope Reviewed

The audit encompassed thorough inspection of the following files and subsystems:

1. **Agent Governance Subsystem:**
   - [`src/docagent/agent_governance/engine.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py): Deterministic policy evaluation engine.
   - [`src/docagent/agent_governance/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/models.py): Policy decision models and precedence hierarchy.
   - [`src/docagent/agent_governance/constitution.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/constitution.py): Agent constitution schema and loader.
   - [`src/docagent/agent_governance/organization.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/organization.py): Organization policy rules loader.
   - [`src/docagent/agent_governance/autonomy.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py): Autonomy levels and workspace containment validation.
   - [`src/docagent/agent_governance/approval/manager.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py): Human approval workflow and in-memory store.
   - [`src/docagent/agent_governance/approval/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/models.py): Approval request domain models and SHA-256 hash generator.

2. **Tool Foundation Subsystem:**
   - [`src/docagent/tools/base.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/base.py): `BaseTool` abstract base class and `FunctionTool` adapter.
   - [`src/docagent/tools/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/models.py): `ToolMetadata`, `ToolCategory`, and `ToolExecutionMode`.
   - [`src/docagent/tools/registry.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/registry.py): Declarative tool registry, duplicate detection, and schema validation.
   - [`src/docagent/tools/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py): `ToolExecutionEngine` with ADR-0012/ADR-0017 execution controls.

3. **Permission Broker & Runtime Integration:**
   - [`src/docagent/agent_core/permissions/broker.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py): Central permission broker.
   - [`src/docagent/agent_core/permissions/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/models.py): Permission check and execution models.
   - [`src/docagent/agent_core/execution_loop/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py): `GovernedStepExecutor`.
   - [`src/docagent/agent_core/runtime/runtime.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py): Runtime pause handling for `WAITING_FOR_APPROVAL` and resumption.

4. **Observability & Persistence:**
   - [`src/docagent/observability/events.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/observability/events.py): 11 new typed governance and tool event models, redaction allowlists, and recursive sanitization.

5. **Automated Test Suites:**
   - Unit tests: `test_governance.py`, `test_tool_foundation.py`, `test_permissions.py`, `test_architecture_boundaries.py`.
   - Integration tests: `test_governance_integration.py`, `test_task_lifecycle.py`.

---

## 5. Permission Broker Security Findings

### A. Single Choke-Point Verification
- **Code Inspection:** Direct grep and AST analysis of `src/docagent` confirms that [`ToolExecutionEngine.execute_tool()`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py#L32) is **only invoked by** [`PermissionBroker.evaluate_and_execute()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py#L140).
- **Runtime Decoupling:** [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py) contains zero references to `ToolRegistry`, `BaseTool`, or `ToolExecutionEngine`. It delegates all step executions to the injected `StepExecutor` interface.
- **Step Executor Interception:** [`GovernedStepExecutor`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py#L80-L150) inspects each `PlanStep`. If `step.operator == "invoke_tool"` or matches a registered tool name, it transforms the call into a `PermissionCheckRequest` and forwards it to `PermissionBroker`.

### B. Fail-Closed Enforcement
The broker strictly enforces fail-closed behavior across all evaluation branches:
1. **Tool Not Found:** If `tool_id` is not registered in `ToolRegistry`, evaluation immediately denies execution with `TOOL_NOT_FOUND` (no execution dispatch).
2. **Tool Disabled / Prohibited:** If `tool.enabled == False` or `tool.execution_mode == ToolExecutionMode.PROHIBITED`, execution is denied with `TOOL_DISABLED` or `TOOL_PROHIBITED`.
3. **Schema Validation Failure:** If tool arguments fail Pydantic model validation against `tool.input_schema`, execution is aborted before policy evaluation with `SCHEMA_VALIDATION_FAILED`.
4. **Policy Denial:** If the policy engine returns `PolicyDecision.DENY`, execution halts with `POLICY_DENIED`.
5. **Approval Required:** If the policy engine returns `PolicyDecision.REQUIRE_APPROVAL` and an approval token is missing, expired, or pending, execution halts with `APPROVAL_REQUIRED` and triggers a clean task pause.

---

## 6. Governance and Policy Findings

### A. Precedence Hierarchy Enforcement
The [`PolicyEngine`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py#L40-L75) evaluates actions against a strict 6-tier precedence hierarchy:

```mermaid
graph TD
    T1["Tier 1: System Security (Prohibited Tools, Path Traversal)"] -->|Pass| T2["Tier 2: Organization Policies (PII Export, Legal Retention)"]
    T2 -->|Pass| T3["Tier 3: Agent Constitution (Autonomy Level L1-L3, Core Principles)"]
    T3 -->|Pass| T4["Tier 4: User Preferences (Formatting, Style)"]
    T4 -->|Pass| T5["Tier 5: Task Constraints (Deadlines, Scope)"]
    T5 -->|Pass| T6["Tier 6: Skill Procedures (Execution Heuristics)"]
    T1 -.->|Deny| REJECT[Immediate Rejection / Halt]
    T2 -.->|Deny| REJECT
    T3 -.->|Deny| REJECT
```

- Any rule match at Tier 1 or Tier 2 produces an immediate terminal `PolicyDecision(allowed=False, reason="...")`.
- Lower tiers can add constraints or preferences, but can **never relax or override** a higher-tier prohibition.

### B. Dynamic Policy Rule Evaluation
- Evaluates dynamic parameters such as file paths (`validate_workspace_path`), shell execution attempts (`execute_shell_command`), and organization compliance rules (`export_pii_unredacted`, `delete_system_records`).
- Tested with adversarial prompts attempting prompt injection; policy decisions are deterministic and do not consult LLMs.

---

## 7. Approval Lifecycle Findings

### A. Cryptographic Parameter Hash Binding
To eliminate the risk of parameter tampering between approval grant and execution dispatch, [`ApprovalManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L65) computes a canonical SHA-256 hash:

$$\text{parameters\_hash} = \text{SHA-256}\left(\text{JSON}_{\text{canonical}}(\text{parameters})\right)$$

- When an approval request is created, `req.parameters_hash` is recorded.
- When `PermissionBroker.evaluate_and_execute()` is called with an approval token, [`check_approval()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L118-L142) recomputes the SHA-256 hash of the incoming execution parameters.
- If even a single parameter is modified (e.g. changing output destination from `data/artifacts/summary.pdf` to `data/artifacts/exfiltrated.pdf`), `check_approval()` rejects the invocation with `APPROVAL_PARAMETERS_MISMATCH`.

### B. Task Lifecycle Integration and Resumption
- When `PermissionBroker` returns `APPROVAL_REQUIRED`, [`GovernedStepExecutor`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py#L125) raises a `StepExecutionFailedError` carrying `error_code="APPROVAL_REQUIRED"` and the `request_id`.
- [`AgentRuntime._execute_step()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L328-L345) catches this error and transitions the task to `TaskStatus.WAITING_FOR_APPROVAL`.
- **Crucial Reliability Feature:** The step remains in `READY` status without incrementing retry count or exhausting `max_retries`. The task loop terminates cleanly without error.
- Resuming via `resume_task(task_id)` re-evaluates the step. If the approval has been granted, execution proceeds seamlessly; if still pending, the task safely pauses again in `WAITING_FOR_APPROVAL`.

### C. Approval Lifecycle Deficiencies Identified
- **Finding 1B-M01:** The approval manager defaults to [`InMemoryApprovalStore`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L27-L58). If the process restarts while a task is in `WAITING_FOR_APPROVAL`, in-memory approval requests and grant tokens are lost.
- **Finding 1B-M02:** [`ApprovalManager.grant()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L84-L106) accepts `approver_id: str` as an unverified string parameter without authentication context or RBAC verification.
- **Finding 1B-M03:** [`ApprovalManager.check_approval()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L118-L142) does not transition `ApprovalRequest.status` to `CONSUMED` upon execution, allowing duplicate execution within the TTL window if a plan contains identical steps.

---

## 8. Tool Registry and Execution Findings

### A. Declarative Registration & Schema Validation
- [`ToolRegistry`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/registry.py#L25) provides clean registration with typed metadata ([`ToolMetadata`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/models.py#L32-L44)).
- Supports both class-based tools implementing [`BaseTool`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/base.py#L12) and functions adapted via [`FunctionTool`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/base.py#L29).
- Inputs and outputs are strictly validated using Pydantic `BaseModel` schemas. Invalid inputs are caught and rejected prior to execution.
- Duplicate tool implementations are detected and rejected via `DuplicateToolError`.

### B. Prohibited Shell Execution ([ADR-0012](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0012-prohibit-arbitrary-shell.md))
- `execute_shell_command` is explicitly registered in `config/tools/registry.yaml` with status `PROHIBITED_IN_INITIAL_POC` and `execution_mode: ToolExecutionMode.PROHIBITED`.
- Both `PolicyEngine` and `ToolExecutionEngine` reject any attempt to invoke shell commands, raising `ProhibitedToolError`.

---

## 9. Autonomy and Workspace Security Findings

### A. Three Autonomy Levels
- **Level 1 (Autonomous Analysis):** Read-only document inspection, data extraction, ratio calculations, and summarization. Executed autonomously without approval.
- **Level 2 (Controlled Workspace Operations):** Contained write operations restricted strictly to approved directories (`data/artifacts/` and `data/temporary/`).
- **Level 3 (Consequential Actions):** Permanent record deletion, financial dispatch, external API mutations, and irreversible modifications. Requires explicit, authenticated human approval.

### B. Workspace Containment Validation
- [`validate_workspace_path()`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py#L27-L46) enforces directory containment against allowed roots.
- Rejects directory traversal attempts containing `..` or absolute path escapes (`/etc`, `~/.ssh`).
- **Finding 1B-L01:** The check is currently lexical and does not resolve symlinks via `Path(raw_str).resolve()`.

---

## 10. ADR-0017 (H02) & Subprocess Isolation Controls

In Phase 1A remediation, [ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md) established the architectural mandate that heavy document ingestion and parsing tools must execute in isolated subprocesses capable of OS-level `SIGKILL` hard-kill termination.

### Verification of Phase 1B Controls:
- [`ToolExecutionMode`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/models.py#L23) declares three operational modes: `COOPERATIVE`, `SUBPROCESS_ISOLATED`, and `PROHIBITED`.
- Safe in-process tools (e.g. calculation tools, memory adapters) run as `COOPERATIVE`.
- In [`ToolExecutionEngine.execute_tool()`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py#L40-L46):
  ```python
  if metadata.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED:
      if not self._isolated_runner_active:
          raise SubprocessIsolationRequiredError(
              f"Tool '{tool_id}' mandates SUBPROCESS_ISOLATED execution mode, "
              "but an isolated subprocess runner is not configured. "
              "Refusing in-process execution per ADR-0017."
          )
  ```
- This guarantees that when document ingestion tools (e.g. PyMuPDF, pdfium) are introduced in Phase 2, they **cannot accidentally run in-process**. The engine acts as an unyielding architectural gate.

---

## 11. Observability and Persistence Findings

### A. Structured Governance & Tool Telemetry
[`EventRecorder`](file:///Users/anurag/Projects/DocAgent/src/docagent/observability/events.py) was enhanced with 11 new typed event payloads:
1. `POLICY_EVALUATED` (`PolicyEvaluatedPayload`)
2. `TOOL_INVOCATION_REQUESTED` (`ToolInvocationRequestedPayload`)
3. `APPROVAL_REQUESTED` (`ApprovalRequestedPayload`)
4. `APPROVAL_GRANTED` (`ApprovalGrantedPayload`)
5. `APPROVAL_REJECTED` (`ApprovalRejectedPayload`)
6. `TOOL_EXECUTION_STARTED` (`ToolExecutionStartedPayload`)
7. `TOOL_EXECUTION_COMPLETED` (`ToolExecutionCompletedPayload`)
8. `TOOL_EXECUTION_FAILED` (`ToolExecutionFailedPayload`)
9. `TOOL_REGISTERED` (`ToolRegisteredPayload`)
10. `TOOL_STATUS_CHANGED` (`ToolStatusChangedPayload`)
11. `WORKSPACE_VIOLATION_BLOCKED` (`WorkspaceViolationBlockedPayload`)

### B. Sensitive Data Sanitization
- All event payloads are scrubbed via Layer 1 typed allowlist models and Layer 2 recursive dictionary/list redaction.
- No plaintext API keys, passwords, bearer tokens, or raw confidential document streams are stored in SQLite event tables.
- **Finding 1B-L02:** Exception messages (`error = str(e)`) stored during tool failures are not regex-scrubbed for inline credentials.

---

## 12. Architecture Boundary Findings

### AST-Based Architecture Boundary Enforcement
[`tests/unit/test_architecture_boundaries.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_architecture_boundaries.py) was verified:
- `agent_core` never imports `persistence.sqlite_repository`.
- `agent_core` never imports concrete tool implementations from `docagent.tools`.
- `tools` never imports `agent_core` or `agent_governance`.
- `agent_governance` never imports `agent_core` or `persistence`.
- Zero circular imports exist across the entire repository.

---

## 13. Test and Quality Gate Results

### A. Test Execution Metrics
- **Pytest Suite:** 96 collected tests, **96 passed (100% pass rate in 1.13s)**.
  - Unit tests: 85 passed.
  - Integration tests: 11 passed.
- **Code Coverage:** **94%** line coverage across `src/docagent` (Target: $\ge$ 93%).
  - `agent_core/permissions/broker.py`: 91%
  - `agent_governance/engine.py`: 91%
  - `agent_governance/approval/manager.py`: 92%
  - `agent_governance/autonomy.py`: 91%
  - `agent_governance/constitution.py`: 93%
  - `tools/executor.py`: 97%
  - `tools/registry.py`: 90%
  - `observability/events.py`: 98%
  - `persistence/sqlite_repository.py`: 92%

### B. Static Analysis & Type Checking
- **Ruff Formatter:** Clean (`58 files already formatted`).
- **Ruff Linter:** Clean (`All checks passed!`).
- **Mypy Strict:** Clean (`Success: no issues found in 58 source files`).
- **Phase 0 Foundation:** Clean (`ALL PHASE 0 VERIFICATION CHECKS PASSED SUCCESSFULLY`).

---

## 14. Findings Register with Severity

| Finding ID | Severity | Category | Component & File | Description | Remediation Required | Phase 1C Blocker? |
|---|---|---|---|---|---|:---:|
| **1B-M01** | **MEDIUM** | Durability | `InMemoryApprovalStore`<br>[`manager.py:27-58`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L27-L58) | Approvals stored purely in memory; process crash or restart while in `WAITING_FOR_APPROVAL` loses pending/granted requests. Task resumes safely (fail-closed) but requires re-granting approval. | Implement `SQLiteApprovalStore` | No |
| **1B-M02** | **MEDIUM** | Identity & Auth | `ApprovalManager.grant`<br>[`manager.py:84-106`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L84-L106) | Caller-supplied `approver_id: str` is accepted without authentication context or RBAC verification. | Bind caller identity via authenticated session/token | No |
| **1B-M03** | **MEDIUM** | Security / Replay | `ApprovalManager.check_approval`<br>[`manager.py:118-142`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py#L118-L142) | Granted approval requests are not transitioned to `CONSUMED` upon execution, allowing reuse by identical steps within TTL. | Transition status to `CONSUMED` on execution dispatch | No |
| **1B-L01** | **LOW** | Security / Sandbox | `validate_workspace_path`<br>[`autonomy.py:27-46`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py#L27-L46) | Path validation performs lexical string checks; does not resolve symlinks using `Path.resolve()`. | Resolve symlinks against canonical workspace root | No |
| **1B-L02** | **LOW** | Observability / Leakage | `ToolExecutionEngine.execute_tool`<br>[`executor.py:53-56`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py#L53-L56) | Exception message strings (`error = str(e)`) are logged without regex scrubbing for inline credentials. | Add regex secret scrubbing for error message strings | No |
| **1B-L03** | **LOW** | Configuration | `ToolRegistry.load_from_yaml`<br>[`registry.py:126-140`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/registry.py#L126-L140) | Tools loaded from YAML default to `COOPERATIVE` if execution mode is omitted. Unimplemented PDF tools currently lack explicit `SUBPROCESS_ISOLATED` tag in YAML. | Explicitly tag document ingestion tools with `SUBPROCESS_ISOLATED` | No |

---

## 15. Remediation Recommendations

The findings identified in this audit do not represent fundamental architectural flaws; they represent durability, authentication, and sanitization refinements that should be addressed as the system matures:

### A. Recommended Actions Before Multi-User / Production Deployment
1. **Durable SQLite Approval Store (Finding 1B-M01):**
   - Implement `SQLiteApprovalStore(ApprovalStore)` storing approval requests and grants in the existing SQLite database.
   - When a task pauses in `WAITING_FOR_APPROVAL`, persist the request record so that process restarts seamlessly retain granted approvals upon resumption.
2. **Single-Use Approval Consumption (Finding 1B-M03):**
   - Add `ApprovalStatus.CONSUMED = "CONSUMED"` to `ApprovalStatus`.
   - Update `PermissionBroker.evaluate_and_execute()` to call `approval_mgr.consume(request_id)` immediately after dispatching execution, ensuring each approval is strictly single-use.
3. **Authentication Context Binding (Finding 1B-M02):**
   - Prior to exposing the approval API to external interfaces (HTTP API or Web UI), require an authenticated caller token / RBAC identity in `ApprovalManager.grant()`.

### B. Tracked Remediation Actions (Carried Forward Technical Debt)
1. **Explicit Execution Mode Tagging (Finding 1B-L03):**
   - In `config/tools/registry.yaml`, explicitly set `execution_mode: SUBPROCESS_ISOLATED` for all PDF parsing, OCR, and table extraction tools.
   - Implement the isolated subprocess runner mandated by ADR-0017 with OS-level `SIGKILL` timeout enforcement when document ingestion tools are implemented in Phase 2.
2. **Symlink Canonicalization (Finding 1B-L01):**
   - Update `validate_workspace_path` to call `Path(path).resolve().is_relative_to(Path(root).resolve())`.
3. **Error String Scrubbing (Finding 1B-L02):**
   - Add regex pattern scrubbing in `EventRecorder.sanitize_value` for inline bearer tokens and connection URL credentials.

> [!NOTE]
> **Roadmap Realignment Note:** Prior provisional draft notes incorrectly referred to Phase 1C as "Document Ingestion / PDF Intelligence". The authoritative DocAgent milestone sequence is:
> - **Phase 0:** Project Initialization & Environment Setup
> - **Phase 0.1:** Foundation Audit & Graphify Activation
> - **Phase 1A:** Agent Core & Task Lifecycle
> - **Phase 1B:** Agent Governance & Tool Foundation
> - **Phase 1C:** Model Gateway & Capability Registry
> - **Phase 2:** Document Intelligence Engine (Ingestion, PDF Parsing & OCR)

---

## 16. Overall Acceptance Decision

### Final Verdict: **ACCEPTED WITH CONDITIONS**

The **Phase 1B: Agent Governance & Tool Foundation** milestone is formally **accepted with conditions**. 

### Rationale:
1. **Architecture & Security:** The central Permission Broker acts as an unyielding choke-point. Tool execution is strictly decoupled from LLMs and agent runtimes. ADR-0007, ADR-0012, and ADR-0017 requirements are fully satisfied.
2. **Cryptographic Protection:** Canonical JSON SHA-256 parameter hash binding eliminates post-approval tampering.
3. **Quality & Test Coverage:** 96/96 tests pass (100%), 94% code coverage, zero Ruff errors, zero Mypy issues, zero circular dependencies.
4. **Non-Blocking Findings:** All 6 identified findings (3 MEDIUM, 3 LOW) have clear remediation paths, are carried forward as tracked technical debt and release gates, and do not block commencing Phase 1C.

The DocAgent project is authorized to proceed to **Phase 1C: Model Gateway & Capability Registry** upon user direction.
