# DocAgent — Tool Registry & Permission Architecture

**Authoritative Architecture Document**  
**Subsystem:** Tool Registry, Execution Controls & Central Permission Broker  
**Milestone:** Phase 1B: Agent Governance & Tool Foundation  
**Status:** Approved & Implemented  
**Date:** 2026-10-31  

---

## 1. Architectural Purpose & Boundaries

In accordance with [ADR-0007](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0007-permission-broker.md), **all agent-initiated tool executions must pass through the Permission Broker**. The Agent Core cannot invoke tools directly, and tool implementations cannot be dispatched without prior schema validation, policy evaluation, and autonomy verification.

```
                    ┌─────────────────────────┐
                    │      Agent Runtime      │
                    │   (Execution Loop)      │
                    └────────────┬────────────┘
                                 │
                                 ▼
                    ┌─────────────────────────┐
                    │  Governed Step Executor │
                    └────────────┬────────────┘
                                 │
                                 ▼
               ┌───────────────────────────────────┐
               │     Central Permission Broker     │
               └─┬───────────────┬───────────────┬─┘
                 │               │               │
        1. Lookup & Validate     │      2. Evaluate Policy
                 │               │               │
                 ▼               ▼               ▼
        ┌────────────────┐┌──────────────┐┌──────────────┐
        │  Tool Registry ││Human Approval││ Policy Engine│
        │  & Metadata    ││  Manager     ││(Constitution)│
        └────────────────┘└──────────────┘└──────────────┘
                                 │
                        3. If Allowed: Dispatch
                                 │
                                 ▼
                    ┌─────────────────────────┐
                    │  Tool Execution Engine  │
                    │  (ADR-0012 / ADR-0017)  │
                    └────────────┬────────────┘
                                 │
                       ┌─────────┴─────────┐
                       ▼                   ▼
                Cooperative Tool      Subprocess Tool
                (In-Process Safe)     (Hard-Kill Gate)
```

---

## 2. Tool Registry Specification

The `ToolRegistry` (`src/docagent/tools/registry.py`) provides declarative tool cataloging, schema validation, and lifecycle management. It is configuration-driven from `config/tools/registry.yaml` while allowing programmatic registration of typed tool classes.

### Typed Tool Specification (`ToolMetadata`)

Every tool registered in DocAgent requires a typed `ToolMetadata` definition:

```python
class ToolMetadata(BaseModel):
    tool_id: str                          # Unique identifier
    name: str                             # Human-readable name
    description: str                      # Functional description
    category: ToolCategory                # Taxonomy classification
    autonomy_level: AutonomyLevel         # LEVEL_1, LEVEL_2, or LEVEL_3
    input_schema: Any | None              # Pydantic model or schema for parameters
    output_schema: Any | None             # Pydantic model or schema for output
    required_permissions: list[str]       # Explicit permissions required
    data_access_requirements: list[str]   # Data path requirements (e.g. read:artifacts)
    dependencies: list[str]               # External binaries or packages
    timeout_seconds: float                # Maximum execution timeout in seconds
    execution_mode: ToolExecutionMode     # COOPERATIVE, SUBPROCESS_ISOLATED, PROHIBITED
    read_only: bool                       # True if tool produces no state changes
    enabled: bool                         # True if eligible for dispatch
    path_constraint: str | None           # Regex constraining file target paths
```

### Tool Categories (`ToolCategory`)
- `document_tools`: MIME detection, digital PDF parsing, vector extraction.
- `calculation_tools`: Deterministic arithmetic, ratio analysis, financial calculations.
- `verification_tools`: Cross-document consistency checking, period balancing.
- `file_tools`: Scoped file artifact generation within authorized workspace paths.
- `system_tools`: System operations, consequential external calls.

---

## 3. Tool Execution Modes & Safety Controls

DocAgent enforces explicit execution characteristics for every tool to prevent resource exhaustion and sandbox escapes:

### 1. Cooperative Execution (`ToolExecutionMode.COOPERATIVE`)
- Applied to safe, bounded, deterministic in-process Python tools (e.g. ratio calculators, format verifiers).
- Receives a cooperative deadline parameter:

$$\text{effective\_deadline} = \min(\text{step\_deadline}, \text{time.time()} + \text{tool.timeout\_seconds})$$

- Operations periodically inspect the deadline and raise `StepExecutionError(code="STEP_TIMEOUT")` if breached.

### 2. Subprocess Isolated Execution (`ToolExecutionMode.SUBPROCESS_ISOLATED`)
- Mandated by [ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md) for tools executing non-deterministic, C/Rust-native, or memory-heavy parsing libraries (e.g. PyMuPDF, OCR engines).
- **Phase 1B Enforcement Gate:** The `ToolExecutionEngine` inspects whether an isolated subprocess runner is available. If unavailable, execution is unconditionally blocked with `IsolationRequirementError`. Faux thread-based timeouts are prohibited.

### 3. Prohibited Execution (`ToolExecutionMode.PROHIBITED`)
- Mandated by [ADR-0012](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0012-prohibit-arbitrary-shell.md).
- Arbitrary shell tools (e.g., `execute_shell_command`), dynamic code interpreters, or arbitrary terminal execution are permanently flagged as `PROHIBITED` and rejected with `ProhibitedToolError`.

---

## 4. Central Permission Broker Mediation Flow

The `PermissionBroker` (`src/docagent/agent_core/permissions/broker.py`) enforces the complete authorization and execution lifecycle in six discrete stages:

```mermaid
sequenceDiagram
    autonumber
    participant Runtime as Agent Core Runtime
    participant Broker as Permission Broker
    participant Registry as Tool Registry
    participant Policy as Policy Engine
    participant AppMgr as Approval Manager
    participant Exec as Tool Execution Engine

    Runtime->>Broker: evaluate_and_execute(PermissionCheckRequest)
    Note over Broker: Emits TOOL_INVOCATION_REQUESTED
    
    Broker->>Registry: get_metadata(tool_id)
    alt Tool not found or disabled
        Broker-->>Runtime: DENY (TOOL_NOT_FOUND / TOOL_DISABLED)
    end

    Broker->>Registry: validate_input(tool_id, parameters)
    alt Schema validation fails
        Broker-->>Runtime: DENY (INVALID_TOOL_INPUT)
    end

    Broker->>Policy: evaluate(tool_id, action, params, autonomy_level)
    Note over Broker: Emits POLICY_EVALUATED
    alt Policy decision is DENY
        Broker-->>Runtime: DENY (Policy Reason Code)
    end

    alt Policy requires approval OR Level 3
        Broker->>AppMgr: check_approval(task_id, tool_id, params)
        alt Approval Valid & Hash Matches
            Note over Broker: Emits APPROVAL_GRANTED
        else Hash Mismatch (Tampered)
            Broker-->>Runtime: DENY (APPROVAL_PARAMETERS_MISMATCH)
        else Expired
            Broker-->>Runtime: DENY (APPROVAL_EXPIRED)
        else Pending or Not Found
            Broker->>AppMgr: create_request(...)
            Note over Broker: Emits APPROVAL_REQUESTED
            Broker-->>Runtime: REQUIRE_APPROVAL
        end
    end

    Note over Broker: Emits TOOL_INVOCATION_ALLOWED
    Note over Broker: Emits TOOL_EXECUTION_STARTED
    Broker->>Exec: execute_tool(tool_id, validated_params, deadline)
    Exec-->>Broker: ToolResult
    Note over Broker: Emits TOOL_EXECUTION_COMPLETED / FAILED
    Broker-->>Runtime: PermissionExecutionResult (ALLOW, Output)
```

---

## 5. Architectural Inversion & Decoupling

Phase 1B maintains complete architectural decoupling:
1. **Agent Core Inversion:** `AgentCore` and `AgentRuntime` interact with tools strictly through `PermissionBroker` and `StepExecutor` interfaces. Agent Core never imports concrete tool classes.
2. **Subsystem Independence:** The `tools` module has zero dependencies on `agent_core` or `agent_governance`.
3. **Circular Import Elimination:** Automated AST-based boundary tests (`tests/unit/test_architecture_boundaries.py`) continuously enforce zero circular import paths across `agent_core`, `agent_governance`, `tools`, and `persistence`.
