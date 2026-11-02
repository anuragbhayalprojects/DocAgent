# DocAgent — Phase 2F Agent Orchestration Architecture

**Document ID:** ARCH-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Architecture Specification (Refined for Governance Alignment)  
**Parent Blueprint:** `docs/blueprint/PHASE_2F_AGENT_INTELLIGENCE_BLUEPRINT.md`  
**Authoritative Governance Baseline:** `config/policies/constitution.yaml`  
**Governing ADRs:** ADR-0001 through ADR-0025; Reviewed Proposed ADR-0026 through ADR-0030  

---

## 1. Architectural Scope & Core Principles

Phase 2F establishes the autonomous agent intelligence and dynamic orchestration tier for DocAgent. It bridges the foundational Agent Core (Phase 1) with the modular document intelligence pipelines, tools, recipes, and evaluation engines (Phase 2A–2E) into a unified, evidence-grounded agent.

```mermaid
flowchart TD
    subgraph UI ["User & API Boundary"]
        CLI["DocAgent CLI / Agent REPL"]
        FastAPI["FastAPI Layer: /api/v1/tasks/*"]
        TwoPane["Two-Pane Review Workspace"]
    end

    subgraph IntelligenceLayer ["Phase 2F Agent Intelligence Tier"]
        Intent["TaskIntentAnalyzer<br/>(Objective & Deliverable Parsing)"]
        Catalog["CapabilityCatalog<br/>(Progressive Capability Discovery)"]
        Planner["DynamicTaskPlanner<br/>(DAG Formulation via PlanValidator)"]
        Orchestrator["AgentOrchestrator<br/>(Execution & Checkpoint Coordinator)"]
        SkillEngine["SkillEngine<br/>(Declarative YAML Workflow Runner)"]
        Verifier["GroundingVerifier<br/>(8-Dimension Validation & Provenance)"]
        Session["SessionStore & ArtifactManager<br/>(Multi-Turn Context & Artifacts)"]
    end

    subgraph GovernanceTier ["Governed Execution Boundary (Existing Phase 1B)"]
        Policy["PolicyEngine<br/>(6-Tier Precedence Hierarchy)"]
        Broker["PermissionBroker<br/>(Sole Tool Invocation Gatekeeper)"]
        Approval["ApprovalManager<br/>(Level 3 Human Approval Gates)"]
    end

    subgraph FoundationTier ["Accepted Subsystems (Phase 1 & Phase 2A–2E)"]
        Runtime["AgentRuntime & TaskManager<br/>(Task Lifecycle & Step Loop)"]
        Pipeline["DocumentIntelligencePipeline<br/>(4 Pipelines + DAG Execution)"]
        Tools["ToolExecutionEngine<br/>(16 Tools + SubprocessRunner)"]
        Gateway["ModelGateway & ResourceManager<br/>(Single Model Concurrency)"]
        Repo["SQLiteTaskRepository<br/>(Tasks, Checkpoints, Events, WAL)"]
    end

    CLI --> Intent
    FastAPI --> Intent
    Intent --> Catalog
    Catalog --> Planner
    Planner --> Orchestrator
    Orchestrator --> SkillEngine
    Orchestrator --> Verifier
    Orchestrator --> Session
    Orchestrator --> Broker
    Broker --> Policy
    Broker --> Approval
    Broker --> Tools
    Orchestrator --> Pipeline
    Orchestrator --> Runtime
    Runtime --> Repo
    Gateway -.-> Orchestrator
    Verifier --> TwoPane
```

### Core Architectural Principles
1. **Reuse Over Duplication:** Do not build a second execution loop, state machine, or workflow engine. Reuse `AgentRuntime` and `TaskManager` for lifecycle state management, and `DocumentIntelligencePipeline` for deterministic stage execution via `PipelineStepAdapter`.
2. **Deterministic-First, LLM-Assisted:** Perform parsing, OCR routing, table extraction, mathematical verification, and DAG validation using deterministic code. Use local LLMs strictly for semantic parsing, natural-language translation, and qualitative inference.
3. **Strict Grounding & Provenance:** Every finding carries verifiable provenance (`EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`). Valid citation syntax is necessary but never sufficient for factual truth.
4. **Defense-in-Depth Governance:** Autonomy levels (Level 1, Level 2, Level 3) and the 6-tier policy precedence hierarchy are enforced deterministically by `PolicyEngine` and `PermissionBroker`. Zero arbitrary shell execution is permitted.
5. **Local-First Resource Bounds:** The system executes completely offline on Apple Silicon (16GB unified memory profile) with single-concurrency model execution, 512MB tool subprocess caps, and zero mandatory cloud APIs.

---

## 2. Comprehensive Implementation-Gap Matrix

Every existing DocAgent subsystem was inspected to determine exact source locations, responsibilities, dependencies, and Phase 2F reuse strategies:

| Existing Component & Source Location | Existing Responsibilities | Existing Interfaces & Dependencies | Proposed Phase 2F Responsibility | Reuse Strategy | Risk of Duplication | Required Interface Changes |
|---|---|---|---|---|---|---|
| **AgentRuntime**<br>[`src/docagent/agent_core/runtime/runtime.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py) | Bounded step loop, DAG step dispatch, retry limits, step timeout enforcement. | `TaskManager`, `Planner`, `StepExecutor`, `RuntimeLimits`, `TaskRepository`. | Extended to support pipeline steps, skill steps, and dynamic replanning. | **Extend** | High if a new runner is built; avoid by extending `AgentRuntime`. | Add support for composite step outputs and dynamic DAG patching. |
| **TaskManager**<br>[`src/docagent/agent_core/task_manager/manager.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py) | Task CRUD, status transitions, event recording, task acceptance. | `TaskRepository`, `EventRecorder`, `domain.py`. | Preserved as sole owner of task aggregate state machine and status persistence. | **Reuse** | Low; single locus of task lifecycle. | None; fully sufficient. |
| **DeterministicPlanner & PlanValidator**<br>[`src/docagent/agent_core/planning/planner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/planning/planner.py) | Validates DAG plans (Kahn's cycle detection); executes static plans. | `TaskPlan`, `PlanStep`, `TaskObjective`. | `PlanValidator` reused to validate dynamically generated DAG plans. | **Reuse & Extend** | Medium; must ensure `DynamicTaskPlanner` implements `Planner` interface. | Add `DynamicTaskPlanner` implementing `Planner` interface. |
| **DeterministicStepExecutor**<br>[`src/docagent/agent_core/execution_loop/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/execution_loop/executor.py) | Test step execution for Phase 1A. | `StepExecutor` ABC, `PlanStep`. | Replaced in production by `GovernedStepExecutor` dispatching to `PermissionBroker`. | **Adapt** | None; test executor kept for unit tests. | Implement `GovernedStepExecutor(StepExecutor)`. |
| **ToolExecutionEngine**<br>[`src/docagent/tools/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py) | Dispatches tools, enforces ADR-0012 (no shell) and ADR-0017 (isolated subprocess). | `ToolRegistry`, `SubprocessRunner`. | Preserved as sole executor of isolated tool child processes. | **Reuse** | None; single choke-point for tool execution. | None; fully sufficient. |
| **ToolRegistry**<br>[`src/docagent/tools/registry.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/registry.py) | Registers and stores metadata for 16 document intelligence tools. | `config/tools/registry.yaml`, `ToolMetadata`. | Source of tool metadata aggregated into `CapabilityCatalog`. | **Reuse** | Low; catalog wraps registry without replacing it. | Expose reflection helper for catalog registration. |
| **PolicyEngine**<br>[`src/docagent/agent_governance/engine.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py) | Evaluates actions against 6-tier precedence, autonomy levels, and workspace paths. | `ConstitutionModel`, `OrganizationPoliciesConfig`, `autonomy.py`. | Preserved as sole policy evaluation engine for all agent actions. | **Reuse** | Low; central policy authority. | Add helper for evaluating skill procedure step permissions. |
| **ApprovalManager**<br>[`src/docagent/agent_governance/approval/manager.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/approval/manager.py) | Manages human approval requests, status tracking, and hash checks. | `ApprovalStore`, `ApprovalRequest`. | Handles Level 3 approval gates when paused in `WAITING_FOR_APPROVAL`. | **Reuse** | None; established approval gate. | Integrate with API approval route. |
| **PermissionBroker**<br>[`src/docagent/agent_core/permissions/broker.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py) | Gatekeeper authorizing and executing all tool actions (ADR-0007). | `ToolRegistry`, `PolicyEngine`, `ApprovalManager`, `ToolExecutionEngine`. | Preserved as sole gatekeeper through which all tool actions must pass. | **Reuse** | Low; mandatory architectural choke-point. | Support batch permission pre-checks for DAG steps. |
| **ModelGateway & Router**<br>[`src/docagent/models/gateway/`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/) | Routes LLM requests, manages providers, enforces single concurrency. | `ModelRegistry`, `ModelCapabilityRegistry`, `ModelResourceManager`. | Provides local LLM inference for intent analysis and semantic extraction. | **Reuse** | None; model gateway is already capability-aware. | None; fully sufficient. |
| **ModelCapabilityRegistry**<br>[`src/docagent/models/capabilities/registry.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/capabilities/registry.py) | Registers model capabilities (`REASONING`, `EXTRACTION`, `STRUCTURING`). | `ModelCapability`, `ModelMetadata`. | Aggregated into `CapabilityCatalog` to inform planner of available model skills. | **Reuse** | None. | Expose capability list to `CapabilityCatalog`. |
| **DocumentIntelligencePipeline**<br>[`src/docagent/document_intelligence/pipeline/pipeline.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/pipeline/pipeline.py) | Executes multi-stage document pipelines (4 pipelines, DAG stages). | `StageRegistry`, `PipelineContext`, `StageExecutor`. | Reused directly; invoked as a composite execution step via `PipelineStepAdapter`. | **Reuse & Adapt** | Critical risk if agent reimplements pipelines; must reuse via adapter. | Create `PipelineStepAdapter` to map `PlanStep` $\leftrightarrow$ `Pipeline`. |
| **TaskRecipeRegistry**<br>[`src/docagent/document_intelligence/recipes/registry.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/recipes/registry.py) | Stores 8 task recipes binding pipelines with pre-configured parameters. | `RecipeDefinition`, `PipelineFactory`. | Discovered by `CapabilityCatalog` and bound by `DynamicTaskPlanner`. | **Reuse** | None. | Expose recipe query method for capability reflection. |
| **CanonicalDocumentObject (CDO)**<br>[`src/docagent/document_intelligence/canonical_document/`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/canonical_document/) | Canonical document representation: pages, blocks, tables, entities, relations. | Pydantic CDO models, validator. | Core data contract for document understanding and evidence grounding. | **Reuse** | None; authoritative document representation. | None; CDO is fully mature. |
| **EvaluationRunner & Scorers**<br>[`src/docagent/evaluation/`](file:///Users/anurag/Projects/DocAgent/src/docagent/evaluation/) | Benchmarks dataset entries; `EvidenceIntegrityScorer` checks citation regex. | `DatasetRegistry`, `BaseScorer`, `metrics.py`. | Preserved for benchmarking; regex scorer preserved while `GroundingVerifier` handles runtime validation. | **Reuse & Extend** | Low; evaluation harness benchmarks; verifier validates runtime findings. | Keep separate: benchmark scoring vs runtime verification. |
| **SQLiteTaskRepository**<br>[`src/docagent/persistence/sqlite_repository.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py) | Persists tasks, plans, step executions, checkpoints, events (WAL mode). | `sqlite3`, `TaskRepository` ABC. | Persists all agent tasks, checkpoints, and multi-turn session metadata. | **Reuse & Extend** | None; single persistence provider. | Add `session_store` tables for multi-turn conversational sessions. |
| **Memory Stores**<br>[`src/docagent/memory/`](file:///Users/anurag/Projects/DocAgent/src/docagent/memory/) | Empty package stubs: `curated/`, `episodic/`, `working/`. | None currently implemented. | Implement 3-store memory boundaries (ADR-0006) and `SessionStore`. | **Create** | High if conflated; keep working, episodic, and curated strictly separate. | Implement `WorkingMemory`, `EpisodicMemory`, and `CuratedMemory`. |
| **Skills Registry & Engine**<br>[`skills_registry/`](file:///Users/anurag/Projects/DocAgent/skills_registry/), [`src/docagent/skills/`](file:///Users/anurag/Projects/DocAgent/src/docagent/skills/) | `skills_template.yaml` exists; `src/docagent/skills/` is an empty package. | YAML template specification. | Implement `SkillRegistry` and `SkillEngine` to parse and execute YAML procedures. | **Create** | None; package stub exists, needs implementation. | Implement declarative schema loader and step compiler in `src/docagent/skills/`. |
| **REST API Routes**<br>[`src/docagent/api/routes.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/api/routes.py) | Exposes pipeline execution endpoints (`/api/v1/pipelines/*`). | FastAPI, `PipelineService`. | Extend with high-level agent endpoints (`/api/v1/tasks/*`, `/api/v1/sessions/*`). | **Extend** | Low; extends existing FastAPI application. | Add agent task submission, status, approval, and session routes. |

---

## 3. Component Responsibilities & Single-Owner Authority

To prevent architectural overlap and conflicting state machines, DocAgent defines strict single-ownership for every aspect of execution and governance:

| Architectural Responsibility | Single Owner Component | Source Location | Collaboration & Invariants |
|---|---|---|---|
| **Task Lifecycle State Machine** | `TaskManager` | `src/docagent/agent_core/task_manager/manager.py` | Sole authority transitioning `TaskStatus` (`CREATED` $\to$ `ACCEPTED` $\to$ `PLANNING` $\to$ `RUNNING` $\to$ `COMPLETED` / `FAILED`). `TaskStatus.FAILED` is immutable (ADR-0016). |
| **DAG Plan Generation & Replanning** | `DynamicTaskPlanner` | `src/docagent/agent_core/planning/dynamic_planner.py` | Decomposes objectives into DAG steps using `CapabilityCatalog`. All plans must pass `PlanValidator.validate_or_raise()` (Kahn's cycle detection). |
| **Bounded Step Execution Loop** | `AgentRuntime` | `src/docagent/agent_core/runtime/runtime.py` | Sole owner of the execution loop, timeout monitoring, step retry counts, and consecutive failure thresholds. |
| **Agent Orchestration Coordination** | `AgentOrchestrator` | `src/docagent/agent_core/orchestrator/orchestrator.py` | Coordinates intent parsing, dynamic planning, adapter bridging, and result evaluation. Does **not** replace `AgentRuntime._execution_loop`. |
| **Tool Execution & Process Isolation** | `ToolExecutionEngine` | `src/docagent/tools/executor.py` | Sole dispatcher invoking tool functions or isolated worker processes (`SubprocessRunner`) with hard-kill timeouts (ADR-0017). |
| **Permission & Governance Mediation** | `PermissionBroker` | `src/docagent/agent_core/permissions/broker.py` | Sole gatekeeper authorizing actions (ADR-0007). Evaluates `PolicyEngine` and `ApprovalManager`. No tool can be invoked without broker mediation. |
| **Policy Evaluation & Precedence** | `PolicyEngine` | `src/docagent/agent_governance/engine.py` | Evaluates 6-tier precedence, system security, workspace containment, and autonomy rules. |
| **Human Approval Lifecycle** | `ApprovalManager` | `src/docagent/agent_governance/approval/manager.py` | Manages Level 3 approval requests, token verification, and status updates. |
| **Procedural Skill Execution** | `SkillEngine` | `src/docagent/skills/engine.py` | Parses YAML skill procedures into declarative steps. Strictly no dynamic Python or arbitrary shell execution. |
| **Grounding & Provenance Verification** | `GroundingVerifier` | `src/docagent/agent_core/grounding/verifier.py` | Validates findings across the 8 validation dimensions and enforces provenance tags. |
| **Completion Decisions** | `TaskResultEvaluator` | `src/docagent/agent_core/evaluation/evaluator.py` | Evaluates whether step outputs fulfill `TaskSpecification.completion_criteria`. Signals `AgentRuntime` to complete or replan. |
| **Checkpointing & Persistence** | `SQLiteTaskRepository` | `src/docagent/persistence/sqlite_repository.py` | Sole persistence engine saving tasks, plans, step results, checkpoints, and append-only events to SQLite WAL. |
| **Session & Artifact Management** | `SessionStore` & `ArtifactManager` | `src/docagent/agent_core/session/` | Manages multi-turn conversation contexts and dual-pane visualization artifacts. |

---

## 4. Architectural Workflows & Mermaid Diagrams

### 4.1 Agent Task Lifecycle State Machine
```mermaid
stateDiagram-v2
    [*] --> CREATED: User submits prompt + doc_ids
    CREATED --> ACCEPTED: TaskManager validates objective
    ACCEPTED --> PLANNING: DynamicTaskPlanner creates DAG
    PLANNING --> READY: PlanValidator approves cycle-free DAG
    PLANNING --> FAILED: Invalid DAG / Planning error (ADR-0016)
    
    READY --> RUNNING: AgentRuntime begins execution loop
    
    state RUNNING {
        [*] --> CheckEligibility
        CheckEligibility --> SelectStep: Eligible steps available
        SelectStep --> PermissionCheck: Broker evaluates PolicyEngine
        
        PermissionCheck --> ExecuteStep: Level 1 / Level 2 permitted
        PermissionCheck --> PauseForApproval: Level 3 action required
        
        ExecuteStep --> StepCompleted: Output verified
        ExecuteStep --> StepRetry: Transient error (retry_count < max)
        StepRetry --> SelectStep
        ExecuteStep --> StepFailed: Retries exhausted
        
        StepCompleted --> CheckEligibility
        StepFailed --> EvaluationGate
    }
    
    PauseForApproval --> WAITING_FOR_APPROVAL: Checkpoint saved to SQLite
    WAITING_FOR_APPROVAL --> RUNNING: User issues approval via API
    WAITING_FOR_APPROVAL --> CANCELLED: User rejects / cancels
    
    RUNNING --> EvaluationGate: All steps complete or failure
    EvaluationGate --> COMPLETED: Criteria met & deliverables verified
    EvaluationGate --> PLANNING: Gaps detected & replan budget remains
    EvaluationGate --> FAILED: Budget exhausted / unrecoverable failure
    
    COMPLETED --> [*]
    FAILED --> [*]: Terminal Immutable (ADR-0016)
    CANCELLED --> [*]: Terminal
```

### 4.2 Capability Discovery & Progressive Loading
```mermaid
sequenceDiagram
    autonumber
    participant Planner as DynamicTaskPlanner
    participant Catalog as CapabilityCatalog
    participant ToolReg as ToolRegistry
    participant PipeReg as PipelineFactory
    participant SkillReg as SkillRegistry
    participant ModelReg as CapabilityRegistry

    Planner->>Catalog: Stage 1: query_capabilities(domain="financial", formats=["pdf"])
    Catalog->>ToolReg: Filter tools by domain & format
    Catalog->>PipeReg: Filter pipelines by domain & format
    Catalog->>SkillReg: Filter skills by domain & applicability
    Catalog->>ModelReg: Inspect available local models
    Catalog-->>Planner: Candidate Descriptors (id, name, kind, autonomy_level)
    
    Planner->>Catalog: Stage 2: resolve_capability_schemas(candidate_ids)
    Catalog-->>Planner: Full Input/Output JSON Schemas & Preconditions
    
    Planner->>Planner: Stage 3: Bind parameters to DAG PlanSteps
```

### 4.3 Declarative Skill Execution Workflow
```mermaid
flowchart TD
    SkillDef["Skill YAML Definition<br/>(skills_registry/*.yaml)"] --> Parser["SkillRegistry.load_skill()<br/>(Pydantic Schema Validation)"]
    Parser --> Engine["SkillEngine.compile_to_steps()"]
    
    subgraph Execution ["Governed Step-by-Step Execution"]
        Engine --> Step1["Step 1: Check Preconditions & Extract"]
        Step1 --> VarBind["Variable Binding Context"]
        VarBind --> Step2["Step 2: Deterministic Calculation"]
        Step2 --> Check["Validation & Assertion Check"]
        Check -->|Pass| Step3["Step 3: Format Analytical Output"]
        Check -->|Fail & Retryable| Step2
        Check -->|Fail & Unrecoverable| SkillError["SkillExecutionError"]
    end
    
    Step3 --> Output["Structured Skill Result"]
    SkillError --> Fallback["Fallback / Replan Handler"]
```

### 4.4 Grounding & Multi-Dimensional Verification
```mermaid
flowchart TD
    Finding["Raw Finding / Extracted Metric / Claim"] --> Dim1["1. Syntax Check<br/>(validate_evidence_reference_format)"]
    
    Dim1 -->|Invalid| MarkUnverified["Tag as UNVERIFIED<br/>(Emit Diagnostic Warning)"]
    Dim1 -->|Valid| Dim2["2. Document & Block Existence<br/>(Check Document ID & Block in CDO)"]
    
    Dim2 -->|Missing| MarkUnverified
    Dim2 -->|Found| Dim3["3. Page & Coordinate Check<br/>(Validate Bounding Box in Page Bounds)"]
    
    Dim3 -->|Out of Bounds| MarkUnverified
    Dim3 -->|Valid Coords| Dim4{"Finding Type?"}
    
    Dim4 -->|Direct Text| Dim5A["4. Exact Character Match<br/>(Fidelity Verification)"]
    Dim5A --> TagExtracted["Tag as EXTRACTED<br/>(Retain Source BBox & Page)"]
    
    Dim4 -->|Formula / Ratio| Dim5B["5. Mathematical Recalculation<br/>(Deterministic Code Recalculation)"]
    Dim5B -->|Math Matches| TagCalculated["Tag as CALCULATED<br/>(Retain Formula Audit Trail)"]
    Dim5B -->|Math Discrepancy| MarkCorrected["Tag as CORRECTED / Flag Discrepancy"]
    
    Dim4 -->|Qualitative / Summary| Dim5C["6. Semantic Alignment<br/>(Local Model Assessment if Available)"]
    Dim5C -->|Supported| TagInferred["Tag as INFERRED<br/>(Confidence Score & Citations)"]
    Dim5C -->|Model Unavailable| TagInferredLim["Tag as INFERRED (Limitation Reported)"]
```

### 4.5 Human Approval & Checkpoint Recovery
```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Runtime as AgentRuntime / Orchestrator
    participant Broker as PermissionBroker
    participant Policy as PolicyEngine
    participant Approval as ApprovalManager
    participant Repo as SQLiteTaskRepository
    participant API as FastAPI Layer

    Runtime->>Broker: evaluate_and_execute(step, autonomy_level=LEVEL_3)
    Broker->>Policy: evaluate(step)
    Policy-->>Broker: REQUIRE_APPROVAL (CONST-AUTO-LEVEL-3)
    Broker->>Approval: create_approval_request(task_id, step, params)
    Approval-->>Broker: request_id
    Broker-->>Runtime: PermissionExecutionResult(REQUIRE_APPROVAL)
    
    Runtime->>Repo: save_checkpoint(task_id, step_id, state_snapshot)
    Runtime->>Repo: update_task_status(WAITING_FOR_APPROVAL)
    
    Note over Runtime,Repo: Process may stop or restart here safely
    
    User->>API: GET /api/v1/tasks/{id}/approvals
    API-->>User: Pending approval details (tool, params, rationale)
    User->>API: POST /api/v1/tasks/{id}/approve (request_id)
    API->>Approval: approve_request(request_id)
    API->>Runtime: resume_task(task_id)
    Runtime->>Repo: load_latest_checkpoint(task_id)
    Runtime->>Runtime: Resume execution from paused step
```

### 4.6 Document Review Workspace Dataflow
```mermaid
flowchart LR
    subgraph Server ["DocAgent Core Services"]
        CDO["Canonical Document Object (CDO)"]
        Findings["Grounded Findings Store"]
        Deliverables["Generated Deliverables (Markdown/CSV)"]
    end

    subgraph LeftPane ["Left Pane: Visual Document Inspector"]
        PDFCanvas["PDF Page Renderer (Canvas/Raster)"]
        Overlay["Bounding Box Highlight Overlay"]
        PageNav["Page Navigation (Page N of M)"]
    end

    subgraph RightPane ["Right Pane: Structured Intelligence"]
        FindingsList["Findings List (EXTRACTED, CALCULATED, INFERRED)"]
        FormulaView["Formula Audit Trails (CA / CL)"]
        DeliverablePreview["Deliverable Preview & Export"]
        Drawer["Collapsible Chat / Task Status Drawer"]
    end

    CDO --> PDFCanvas
    Findings --> Overlay
    Findings --> FindingsList
    Findings --> FormulaView
    Deliverables --> DeliverablePreview

    FindingsList -.->|Click Citation Anchor| PageNav
    PageNav -.->|Scroll to Page| PDFCanvas
    Overlay -.->|Highlight Box| PDFCanvas
    PDFCanvas -.->|Click Bounding Box| FindingsList
```

---

## 5. Detailed Component Specifications

### 5.1 Dynamic Capability Catalog (`CapabilityCatalog`)
The `CapabilityCatalog` (`src/docagent/agent_core/capabilities/`) aggregates operational capabilities across all DocAgent subsystems into a uniform reflection API:

```python
class CapabilityKind(StrEnum):
    TOOL = "TOOL"                    # Granular tool (e.g. extract_table_data)
    PIPELINE = "PIPELINE"            # Multi-stage pipeline (e.g. standard_document_pipeline)
    RECIPE = "RECIPE"                # Pre-packaged task recipe (e.g. compare_documents_structurally)
    SKILL = "SKILL"                  # Procedural domain skill (e.g. financial_ratio_analysis)
    MODEL = "MODEL"                  # Local LLM capability (e.g. reasoning, extraction)

class CapabilityDescriptor(BaseModel):
    capability_id: str
    version: str
    kind: CapabilityKind
    name: str
    description: str
    applicability: list[str]          # Domains: ["financial", "legal", "corporate", "regulatory"]
    supported_formats: list[str]      # ["pdf", "image/png", "image/tiff"]
    input_schema: dict[str, Any]      # JSON Schema for parameters
    output_schema: dict[str, Any]     # JSON Schema for produced outputs
    preconditions: list[str]          # Prerequisite conditions
    required_autonomy_level: int      # AutonomyLevel.LEVEL_1, LEVEL_2, or LEVEL_3
    resource_profile: dict[str, Any]  # {"max_memory_mb": 512, "estimated_latency_s": 2.5}
    expected_outputs: list[str]
    limitations: list[str]
    verification_requirements: list[str]
```

#### Progressive Discovery Protocol
To avoid blowing local LLM context limits (8,192 tokens) by dumping all 16 tools and 4 pipelines into the prompt:
1. **Stage 1 (Coarse Filter):** Filter capabilities by user intent domain (`financial`) and document format (`pdf`). Returns concise identifiers and single-line summaries (~200 tokens).
2. **Stage 2 (Schema Resolution):** Fetch complete input/output schemas only for candidate capabilities selected for the task (~800 tokens).
3. **Stage 3 (Parameter Binding):** Bind task context variables to the selected capability parameters.

### 5.2 Declarative Skill Engine (`SkillEngine`)
Skills are declarative domain workflows stored as external YAML files in `skills_registry/`. They represent procedural memory in the DocAgent architecture.

#### Core Skill Engine Invariants
- **No Arbitrary Code Execution:** The `SkillEngine` does **not** evaluate Python strings, invoke `eval()`, or spawn shell scripts. Every step in a skill must reference a registered capability in the `CapabilityCatalog`.
- **Deterministic Step Sequencing & DAG Validation:** Skill steps execute sequentially following a topological sort. Step parameters can only reference preceding completed steps (`${steps.<step_id>.output.<field>}`) or declared skill inputs (`${inputs.<field>}`). Forward or concurrent step references are rejected at static validation.
- **Deep Immutability & Defensive Isolation:** All registered skills are validated and stored as defensive deep copies in `SkillRegistry`. Retrieved skills are isolated deep copies with `FrozenDict` parameter dictionaries. Tampering with retrieved definitions does not affect the registry's stored copies.
- **Autonomy Level Barriers:** Skills declaring Autonomy Level 3 or steps referencing Level 3 capabilities are strictly prohibited and rejected both statically at validation and dynamically during execution.
- **Idempotency & Safe Retries:** Write-changing and export tools are only retried if `overwrite: true` is explicitly configured. Non-retryable errors (e.g. `FileNotFoundError`, `ValueError`, `SkillSecurityViolationError`) fail fast without exhausting retries.
- **Typed Adapters:** Execution is dispatched through typed adapters (`ToolStepAdapter`, `PipelineStepAdapter`, `RecipeStepAdapter`, `ModelStepAdapter`), routing all tool executions through `PermissionBroker`.

#### Memory Subsystem Alignment
DocAgent's memory subsystem is organized into four distinct tiers:
1. **Working Memory** (`src/docagent/memory/working/`): Holds in-progress task state, active execution plan, step outputs, and temporary scratchpad buffers during skill execution.
2. **Episodic Memory** (`src/docagent/memory/episodic/`): Persists structured task execution traces, step runtimes, error records, and telemetry via SQLite WAL mode.
3. **Curated Memory** (`src/docagent/memory/curated/`): Stores human-reviewed domain constraints, validated facts, user feedback, and corporate guidelines.
4. **Procedural Memory** (`skills_registry/`, `src/docagent/skills/`): Houses versioned declarative skills and task recipes, indexed by `SkillRegistry` and executed by `SkillEngine`.

```yaml
# Example: skills_registry/financial_analysis/financial_ratio_analysis.yaml
skill:
  skill_id: "financial_ratio_analysis"
  name: "Financial Ratio Analysis"
  version: "1.0.0"
  description: "End-to-end extraction and analysis of financial ratios from corporate filings"
  autonomy_level: 1
  inputs:
    document_path:
      type: "string"
      required: true
      description: "Path to financial report PDF"
  steps:
    - step_id: "ingest"
      capability_id: "ingest_document"
      parameters:
        source_path: "${inputs.document_path}"
    - step_id: "classify"
      capability_id: "classify_document"
      depends_on: ["ingest"]
      parameters:
        file_path: "${inputs.document_path}"
    - step_id: "analyze"
      capability_id: "document_analysis_pipeline"
      depends_on: ["classify"]
      parameters:
        document_path: "${inputs.document_path}"
```

### 5.3 GroundingVerifier & Multi-Dimensional Validation Engine
The `GroundingVerifier` (`src/docagent/agent_core/grounding/verifier.py`) operationalizes the 8 validation dimensions defined in Section 4 of the Blueprint.

#### Provenance and Verification Contract
```python
class FindingProvenance(StrEnum):
    EXTRACTED = "EXTRACTED"
    CALCULATED = "CALCULATED"
    INFERRED = "INFERRED"
    CORRECTED = "CORRECTED"
    UNVERIFIED = "UNVERIFIED"

class EvidenceReference(BaseModel):
    document_id: str
    page_number: int = Field(ge=1)
    segment_id: str | None = None
    bounding_box: tuple[float, float, float, float] | None = None  # (x0, y0, x1, y1) in 72 DPI
    passage_hash: str | None = None

class CalculationAuditTrail(BaseModel):
    formula: str
    inputs: list[dict[str, Any]]
    unit: str
    reporting_period: str | None = None
    deterministic_check_passed: bool
    recalculated_value: float
    tolerance: float = 1e-4

class GroundingValidationResult(BaseModel):
    finding_id: str
    provenance: FindingProvenance
    syntax_valid: bool
    evidence_exists: bool
    coordinates_valid: bool
    claim_consistency: bool | None = None
    confidence_score: float = Field(ge=0.0, le=1.0)
    mathematical_reproducible: bool | None = None
    cross_doc_consistent: bool | None = None
    human_validation_status: str = "NOT_REQUIRED"
    limitations: list[str] = Field(default_factory=list)
```

### 5.4 Three-Store Memory & Persistent Session Management
```python
class Session(BaseModel):
    session_id: str = Field(default_factory=generate_uuid)
    user_id: str
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime
    associated_document_ids: list[str] = Field(default_factory=list)
    associated_task_ids: list[str] = Field(default_factory=list)
    active_policy_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict)
```

#### Memory Invariants (ADR-0006)
1. **Working Memory:** Held in `TaskContext` and transient step states. Wiped upon task completion or checkpointed to SQLite WAL.
2. **Episodic Memory:** Append-only event history and step execution records. Read-only for post-task auditing.
3. **Curated Memory:** Separately maintained organizational knowledge.
   - Raw confidential document text and unverified findings are **strictly forbidden** from automatic promotion to curated memory.
   - Promotion occurs exclusively through explicit administrator curation.

---

## 6. Rigorous Review of Proposed ADRs (ADR-0026 to ADR-0030)

### 6.1 ADR-0026: Hybrid Orchestration Bridge (AgentOrchestrator over Pipelines and Tools)
- **Necessity:** Essential. Connects Phase 1 Agent Core with Phase 2E Document Pipelines without duplicating execution engines.
- **Constitutional Alignment:** Fully aligns with ADR-0002 (`agent_core` as sole autonomous orchestrator) and ADR-0008 (hybrid execution).
- **Alternatives Considered:**
  - *Option A: Rebuild execution engine.* Rejected: Duplicates `AgentRuntime` and invalidates 537 passing tests.
  - *Option B: Script-based pipeline invocation.* Rejected: Loses in-memory context and CDO sharing.
  - *Option C (Chosen): `PipelineStepAdapter`.* Bridges `PlanStep` to `DocumentIntelligencePipeline` as a composite step.
- **Consequences:** Zero code duplication; preserves 100% test coverage; maintains deterministic pipeline reproducibility.
- **Security & Resources:** All step dispatches remain mediated by `PermissionBroker`.
- **Status:** **Recommended for Adoption upon Milestone 2F.3 verification.**

### 6.2 ADR-0027: Unified Capability Catalog with Progressive Discovery
- **Necessity:** Essential. Decouples task planning from hardcoded tool identifiers and enables YAML skills.
- **Constitutional Alignment:** Aligns with ADR-0007 (Permission Broker) and ADR-0018 (Capability-aware model routing).
- **Alternatives Considered:**
  - *Option A: Hardcoded tool enums.* Rejected: Cannot dynamically register YAML skills.
  - *Option B: Unbounded LLM prompt discovery.* Rejected: Exceeds 8,192 token limit on local models.
  - *Option C (Chosen): 3-Stage Progressive Discovery.* Coarse filter $\to$ Schema resolution $\to$ Parameter binding.
- **Consequences:** Minimal prompt token consumption; extensible to third-party tools and recipes.
- **Security & Resources:** Every capability declares its required autonomy level (Level 1, 2, or 3).
- **Status:** **Recommended for Adoption upon Milestone 2F.1 verification.**

### 6.3 ADR-0028: Multi-Dimensional Grounding Contract & Provenance Hierarchy
- **Necessity:** Essential. Eliminates the false equivalence between citation syntax validity and factual truth.
- **Constitutional Alignment:** Directly implements ADR-0013 and Agent Constitution Principle 2 (Evidence Grounding) & Principle 3 (Grounding is not Truth).
- **Alternatives Considered:**
  - *Option A: Citation syntax validation only.* Rejected: Citation strings can be hallucinated or point to irrelevant text.
  - *Option B: LLM self-verification.* Rejected: Prone to self-reinforcing hallucinations.
  - *Option C (Chosen): 8-Dimension Validation Framework.* Combines deterministic geometric/coordinate checks, mathematical recalculation, and explicit provenance tagging.
- **Consequences:** Transparent auditability for compliance auditors; explicit identification of unverified or calculated data.
- **Security & Resources:** Deterministic checks execute with zero LLM calls; formula injection defended.
- **Status:** **Recommended for Adoption upon Milestone 2F.4 verification.**

### 6.4 ADR-0029: Asynchronous Execution Checkpointing & Governance Autonomy Enforcement
- **Necessity:** Essential. Enables safe pause, human approval, and crash resumption without thread locks.
- **Constitutional Alignment:** Aligns with ADR-0007 (Permission Broker), ADR-0016 (TaskStatus.FAILED immutable), and `constitution.yaml`. Corrects all informal autonomy labels to authoritative tiers:
  - **Level 1 — Autonomous analysis** (read, extract, calculate, report).
  - **Level 2 — Controlled workspace operations** (scoped workspace modifications to `data/artifacts/`).
  - **Level 3 — Consequential or external actions** (explicit human approval required; disabled in POC).
- **Alternatives Considered:**
  - *Option A: Blocking thread sleep for approval.* Rejected: Blocks worker threads and fails across restarts.
  - *Option B: Unpersisted in-memory pause.* Rejected: Loss of state if application restarts.
  - *Option C (Chosen): SQLite WAL Checkpointing & State Machine Transition.* Transitions to `WAITING_FOR_APPROVAL` and resumes cleanly upon approval.
- **Consequences:** Tamper-evident audit trail; clean recovery from interruptions.
- **Security & Resources:** Level 3 operations remain disabled by default in initial POC per Constitution.
- **Status:** **Recommended for Adoption upon Milestone 2F.5 verification.**

### 6.5 ADR-0030: Apple Silicon Local-First Execution & Memory Constraints
- **Necessity:** Essential. Guarantees stability on 16GB unified memory hardware without system OOM crashes.
- **Constitutional Alignment:** Aligns with ADR-0001 (Modular monolith), ADR-0010 (Model gateway), ADR-0017 (Subprocess timeouts), and Constitution Principle 4 (Local-first privacy).
- **Alternatives Considered:**
  - *Option A: Concurrent LLM streams.* Rejected: Causes GPU memory thrashing and Metal driver stalls on 16GB RAM.
  - *Option B: Cloud API fallbacks.* Rejected: Violates local-first privacy mandate.
  - *Option C (Chosen): Strict Serialization.* `max_concurrent_inferences=1`, 512MB subprocess caps, 8k token prompt ceiling.
- **Consequences:** Predictable latency, zero out-of-memory crashes, complete offline functionality.
- **Status:** **Recommended for Adoption upon Milestone 2F.1 verification.**
