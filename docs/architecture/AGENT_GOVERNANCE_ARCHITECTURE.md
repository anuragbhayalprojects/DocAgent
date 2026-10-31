# DocAgent — Agent Governance Architecture

**Authoritative Architecture Document**  
**Subsystem:** Agent Governance, Policy Evaluation & Human Approval  
**Milestone:** Phase 1B: Agent Governance & Tool Foundation  
**Status:** Approved & Implemented  
**Date:** 2026-10-31  

---

## 1. Architectural Purpose & Scope

DocAgent is an autonomous, persistent, local-first, general-purpose document intelligence agent. In contrast to conventional LLM-based wrappers where security and policy decisions are merely suggested via system prompts, DocAgent treats **Agent Governance as a deterministic, code-enforced, unbypassable boundary**.

An LLM or autonomous execution loop must never be permitted to execute an action simply because an unverified instruction requested it. All operations are mediated through a central governance layer that validates action eligibility, containment boundaries, and human authorization prior to dispatch.

```
       ┌────────────────────────────────────────────────────────┐
       │                Agent Governance Layer                  │
       └───────────────────────────┬────────────────────────────┘
                                   │
         ┌─────────────────────────┼────────────────────────┐
         │                         │                        │
         ▼                         ▼                        ▼
┌──────────────────┐    ┌─────────────────────┐    ┌──────────────────┐
│  Constitution &  │    │ Deterministic Policy│    │  Human Approval  │
│ Org Policy Stores│───►│  Evaluation Engine  │◄───│     Manager      │
└──────────────────┘    └──────────┬──────────┘    └──────────────────┘
                                   │
                        Decision: ALLOW / DENY /
                           REQUIRE_APPROVAL
                                   │
                                   ▼
                        Central Permission Broker
```

---

## 2. Precedence Hierarchy

DocAgent enforces a strict, six-tier precedence hierarchy. A rule or instruction at a lower numerical level (higher priority) strictly dominates and can **never** be overridden by any rule, prompt, or preference at a higher numerical level (lower priority).

```mermaid
flowchart TD
    P1["1. System Security Restrictions (Highest)"] --> P2["2. Organization Mandatory Policies"]
    P2 --> P3["3. Agent Constitution & Ethical Guardrails"]
    P3 --> P4["4. User Preferences"]
    P4 --> P5["5. Task Constraints & Objectives"]
    P5 --> P6["6. Skill Procedures & Heuristics (Lowest)"]

    classDef high fill:#f9f,stroke:#333,stroke-width:2px;
    class P1,P2 high;
```

### Precedence Tiers

1. **Tier 1 — System Security Restrictions (Precedence 1):**
   - Hardcoded execution bounds and sandbox isolation rules.
   - Strict prohibition of arbitrary shell (`execute_shell_command`), dynamic Python `eval()`, or uncontained code execution per ADR-0012.
   - Enforces workspace containment: path traversal (`..`), home directory expansion (`~`), and writes outside authorized directories (`data/artifacts/`, `data/temporary/`) are unconditionally rejected.
2. **Tier 2 — Organization Mandatory Policies (Precedence 2):**
   - Compliance, regulatory, and corporate policies defined by the organization (`config/policies/organization_policies.yaml`).
   - Prohibited actions (e.g. unredacted PII export) or mandatory approval requirements for sensitive domains.
3. **Tier 3 — Agent Constitution & Core Principles (Precedence 3):**
   - Authoritative identity and ethical baseline (`config/policies/constitution.yaml`).
   - Core principles: Agent-First planning, evidence grounding, local-first privacy, zero confidential document leakage in telemetry, and deterministic computation.
   - Autonomy model bounds.
4. **Tier 4 — User Preferences (Precedence 4):**
   - User-specified operational preferences (e.g., deliverable formats, optional tool exclusions).
   - **Additive only:** A user preference may add further restrictions, but can never authorize an action prohibited by Tiers 1–3.
5. **Tier 5 — Task Constraints (Precedence 5):**
   - Explicit constraints provided in the task objective (`TaskObjective.constraints`).
   - Governed by the same additive-only rule as Tier 4.
6. **Tier 6 — Domain Skill Procedures (Precedence 6):**
   - Default procedural steps and tool recommendations in domain skills.

---

## 3. Autonomy Model

DocAgent structures operational autonomy into three distinct levels:

| Level | Classification | Permissions & Boundaries | Approval Requirement |
|---|---|---|---|
| **Level 1** | **Autonomous Analysis** | Read authorized files, parse documents, extract tables, compute financial ratios, compare figures, and generate structured output. | **None** (Fully autonomous) |
| **Level 2** | **Controlled Workspace Operations** | Write validated output artifacts, intermediate caches, and task states **strictly** within authorized workspace paths (`data/artifacts/`, `data/temporary/`). | **Contained** (Allowed within sandbox; prohibited outside) |
| **Level 3** | **Consequential & External Actions** | External network calls, API disbursements, permanent deletions, or modification of persistent system state. | **Explicit Human Approval Required** |

> [!IMPORTANT]
> **No Inferred Approvals:** Approval for Level 3 actions can never be inferred from user silence, elapsed time, or LLM-generated plan texts. An explicit `ApprovalRequest` must be issued and granted out-of-band by an authorized human operator.

---

## 4. Deterministic Policy Evaluation Engine

The `PolicyEngine` (`src/docagent/agent_governance/engine.py`) evaluates every proposed action without relying on prompt engineering or non-deterministic LLM evaluation.

### Inputs:
- `tool_id`: Target tool identifier.
- `action`: Semantic action classification.
- `parameters`: Validated input dictionary.
- `autonomy_level`: Declared autonomy level.
- `task_context`: Active task execution context.
- `user_preferences`: Optional user preferences dictionary.
- `task_constraints`: Optional list of task-specific constraints.

### Output: `PolicyDecision`
- `decision`: `PolicyDecisionType.ALLOW`, `DENY`, or `REQUIRE_APPROVAL`.
- `applicable_policies`: List of matched policy IDs.
- `reason_codes`: Deterministic reason identifiers (e.g. `AUTONOMY_LEVEL_1_ALLOWED`, `PROHIBITED_ARBITRARY_SHELL`, `WORKSPACE_PATH_VIOLATION`, `AUTONOMY_LEVEL_3_APPROVAL_REQUIRED`).
- `explanation`: User-safe, concise explanation text.
- `required_approval`: Context payload specifying action, tool, and required role.
- `evaluated_at`: High-precision UTC timestamp.
- `policy_version_or_hash`: Hash/version of active governance rules.

---

## 5. Human Approval Foundation & Cryptographic Binding

The human approval subsystem (`src/docagent/agent_governance/approval/`) manages the lifecycle of approval requests.

### Cryptographic Parameter Binding

A primary vulnerability in naive agent approval systems is **parameter tampering** (approving an action under one parameter set, and subsequently executing modified parameters). 

DocAgent eliminates this attack surface by computing a deterministic **SHA-256 hash** of the canonicalized parameter dictionary at request creation time:

$$\text{parameters\_hash} = \text{SHA-256}\left(\text{JSON}_{\text{canonical}}(\text{parameters})\right)$$

When `ApprovalManager.check_approval()` is invoked during execution:
1. It looks up requests matching `task_id` and `tool_id`.
2. It verifies that `expires_at > now` (expired approvals transition to `EXPIRED` and fail).
3. It recomputes the SHA-256 hash of the execution parameters and matches it against `request.parameters_hash`.
4. If the parameters were modified even by a single byte, the request is rejected with `APPROVAL_PARAMETERS_MISMATCH`.
5. Only if the hash matches and `status == ApprovalStatus.GRANTED` is execution permitted.

```mermaid
sequenceDiagram
    autonumber
    actor User as Human Approver
    participant Broker as Permission Broker
    participant Engine as Policy Engine
    participant AppMgr as Approval Manager
    participant Runtime as Agent Runtime

    Runtime->>Broker: Request Tool Execution (Level 3)
    Broker->>Engine: Evaluate Action
    Engine-->>Broker: REQUIRE_APPROVAL
    Broker->>AppMgr: Check Approval
    AppMgr-->>Broker: APPROVAL_NOT_FOUND
    Broker->>AppMgr: create_request(task_id, tool_id, params, hash)
    AppMgr-->>Broker: ApprovalRequest (PENDING)
    Broker-->>Runtime: REQUIRE_APPROVAL (Step Pauses in WAITING_FOR_APPROVAL)

    User->>AppMgr: grant(request_id, approver_id, reason)
    AppMgr-->>User: ApprovalRequest (GRANTED)

    User->>Runtime: resume_task(task_id)
    Runtime->>Broker: Request Tool Execution (Level 3)
    Broker->>AppMgr: check_approval(task_id, tool_id, params)
    AppMgr-->>Broker: APPROVAL_VALID (Hash Matched)
    Broker->>Broker: Dispatch Tool Execution
    Broker-->>Runtime: Execution Output (Success)
```

---

## 6. Audit & Observability Integration

Governance operations are transparently recorded through the `EventRecorder` framework:
- `POLICY_EVALUATED`: Emitted upon policy evaluation with applicable rules and decision.
- `APPROVAL_REQUESTED`: Emitted when an action is paused awaiting human input.
- `APPROVAL_GRANTED` / `APPROVAL_REJECTED`: Emitted when an operator decides an approval request.

All event payloads strictly undergo:
1. **Layer 1:** Pydantic allowlist schema validation.
2. **Layer 2:** Recursive redaction of sensitive credentials, tokens, passwords, and raw document contents across arbitrary dictionaries and nested lists.
