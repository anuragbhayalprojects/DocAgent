# DocAgent — Phase 2F Agent Orchestration Architecture

**Document ID:** ARCH-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Architecture Specification (Planning Phase)  
**Parent Blueprint:** `docs/blueprint/PHASE_2F_AGENT_INTELLIGENCE_BLUEPRINT.md`  
**Governing ADRs:** ADR-0001 through ADR-0025; Proposed ADR-0026 through ADR-0030  

---

## 1. Architectural Scope & Principles

Phase 2F establishes the agent intelligence and dynamic orchestration tier of DocAgent. It bridges the foundational Agent Core (Phase 1) with the modular document intelligence pipelines, tools, recipes, and evaluation engines (Phase 2A–2E) into a cohesive, autonomous agent.

### Core Architectural Principles
1. **Reuse Over Duplication:** Do not build a second execution loop or workflow engine. Reuse `AgentRuntime` for task lifecycle governance and `DocumentIntelligencePipeline` for deterministic stage pipelines.
2. **Deterministic-First, LLM-Assisted:** Use deterministic algorithms for file identification, parsing, table extraction, mathematical calculations, and DAG validation. Use local LLM inference strictly where semantic understanding, natural-language translation, or qualitative reasoning is required.
3. **Strict Grounding & Provenance:** Every fact, metric, and finding must carry verifiable provenance tags (`EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`). Valid citation syntax is necessary but never sufficient for correctness.
4. **Defense-in-Depth Governance:** Autonomy levels (Level 1, 2, 3), policy boundaries, and permission mediation are enforced at the step execution layer. No arbitrary shell execution is permitted under any circumstances.
5. **Local-First Resource Bounds:** The system runs completely offline on an Apple Silicon M5 (16GB unified memory) with one concurrent model inference by default and bounded context windows.

---

## 2. Implementation-Gap Matrix

Before designing Phase 2F components, every existing subsystem was inspected. The table below maps existing capabilities, identifies exact functional gaps, and defines the proposed architectural additions.

| Subsystem / Capability | Existing Implementation | Missing Capability | Proposed Phase 2F Architectural Addition |
|---|---|---|---|
| **Intent Understanding** | `TaskObjective` in [`src/docagent/agent_core/domain.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/domain.py#L109) captures static strings (`description`, `deliverable_format`). | Parsing unconstrained natural-language prompts, resolving document references, detecting target domains, identifying ambiguities, and assessing operational risk. | `TaskIntentAnalyzer` in `src/docagent/agent_core/intent/analyzer.py` converting prompts + documents into structured `TaskSpecification`. |
| **Dynamic Task Planning** | `DeterministicPlanner` in [`src/docagent/agent_core/planning/planner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/planning/planner.py#L95) uses static hardcoded steps or predetermined lists. | Formulating dynamic, task-tailored execution DAGs based on input document modalities, requested analysis type, and required deliverables. | `DynamicTaskPlanner` in `src/docagent/agent_core/planning/dynamic_planner.py` leveraging intent specification and capability discovery. Validated by existing `PlanValidator`. |
| **Capability Discovery** | Siloed registries: `ToolRegistry` (16 tools), `PipelineFactory` (4 pipelines), `RecipeRegistry` (8 recipes), `ModelRegistry` (models). | A unified catalog where Agent Core can query capabilities by required inputs, expected outputs, domain applicability, and permission levels. | `CapabilityCatalog` in `src/docagent/agent_core/capabilities/catalog.py` aggregating tools, pipelines, recipes, and skills behind a uniform query interface. |
| **Procedural Skills** | `skills_registry/skills_template.yaml` exists; [`src/docagent/skills/`](file:///Users/anurag/Projects/DocAgent/src/docagent/skills/) is an empty package stub (`__init__.py`). | Parsing, validating, and executing multi-step procedural skills (e.g. financial ratio calculation, contract review procedures). | `SkillRegistry` and `SkillEngine` in `src/docagent/skills/` parsing declarative YAML skills into executable plan steps. |
| **Workflow Orchestration** | `AgentRuntime._execution_loop` dispatches `PlanStep`; `DocumentIntelligencePipeline` dispatches `PipelineStageDefinition`. They are disconnected. | Inability of a task plan step to invoke a declarative document intelligence pipeline or task recipe directly without bespoke code. | `PipelineStepAdapter` and `AgentOrchestrator` in `src/docagent/agent_core/orchestrator/orchestrator.py` allowing plan steps to invoke entire pipelines seamlessly. |
| **Execution Monitoring** | `EventRecorder` in [`src/docagent/observability/events.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/observability/events.py) records raw events; `StepExecution` logs timings. | A unified user-facing progress monitor that generates concise, clean activity summaries without leaking internal model chain-of-thought tokens. | `ExecutionMonitor` in `src/docagent/agent_core/monitoring/monitor.py` emitting real-time sanitized state snapshots. |
| **Evaluation & Replanning** | `EvaluationRunner` assesses benchmark datasets; `PlanStep` supports retry counts on transient failures. | Dynamic post-execution evaluation assessing if deliverables meet the original task completion criteria, with bounded automatic replanning. | `TaskResultEvaluator` and `ReplanningEngine` in `src/docagent/agent_core/evaluation/evaluator.py` evaluating outcomes against `TaskSpecification`. |
| **Evidence-Backed Deliverables** | `ExportReportTool` outputs generic reports; `EvidenceIntegrityScorer` validates citation regex. | Formatted deliverable synthesis carrying structured calculation audit trails (formula, inputs, units) and distinct provenance tags. | `EvidenceGroundedDeliverableBuilder` in `src/docagent/document_intelligence/transformation/deliverable_builder.py`. |
| **REST API Layer** | `src/docagent/api/routes.py` exposes pipeline-level execution (`/api/v1/pipelines/*`). | High-level agent endpoints for submitting natural-language tasks, polling live execution summaries, and issuing human approvals. | `src/docagent/api/routes.py` extensions: `POST /api/v1/tasks/submit`, `GET /api/v1/tasks/{id}/status`, `POST /api/v1/tasks/{id}/approve`. |

---

## 3. Comprehensive System Architecture Diagram

```mermaid
graph TD
    User["User Request: Prompt + Documents + Constraints"] --> API["FastAPI Layer: /api/v1/tasks"]
    API --> IntentAnalyzer["TaskIntentAnalyzer<br/>(src/docagent/agent_core/intent/)"]
    
    subgraph "Phase 2F Agent Intelligence Layer"
        IntentAnalyzer --> TaskSpec["TaskSpecification<br/>(Objective, Inputs, Domains, Criteria, Risk)"]
        TaskSpec --> Planner["DynamicTaskPlanner<br/>(src/docagent/agent_core/planning/)"]
        
        Catalog["Unified CapabilityCatalog<br/>(src/docagent/agent_core/capabilities/)"] -.->|Discover Capabilities| Planner
        
        Planner --> PlanValidator["DAG PlanValidator<br/>(Cycle Detection & Step Integrity)"]
        PlanValidator --> TaskPlan["Executable TaskPlan<br/>(DAG Steps, Inputs, Expected Evidence)"]
        
        TaskPlan --> Orchestrator["AgentOrchestrator<br/>(src/docagent/agent_core/orchestrator/)"]
        
        subgraph "Execution Loop & Governance"
            Orchestrator --> PermBroker["PermissionBroker & PolicyEngine<br/>(Autonomy Level 1, 2, 3 Checks)"]
            PermBroker --> StepExecutor["GovernedStepExecutor"]
            
            StepExecutor -->|Deterministic Tool| ToolEngine["ToolExecutionEngine<br/>(Whitelisted SubprocessRunner)"]
            StepExecutor -->|Declarative Pipeline| PipelineAdapter["PipelineStepAdapter<br/>(DocumentIntelligencePipeline)"]
            StepExecutor -->|Procedural Skill| SkillEngine["SkillEngine<br/>(skills_registry/)"]
            StepExecutor -->|Semantic Reasoning| ModelGateway["ModelGateway<br/>(Ollama / MLX / Local LLM)"]
        end
        
        StepExecutor --> Monitor["ExecutionMonitor<br/>(Sanitized Summaries, No CoT Leaks)"]
        Monitor --> EventRecorder["EventRecorder<br/>(Append-Only Audit Stream)"]
        
        StepExecutor --> Evaluator["TaskResultEvaluator & Replanner<br/>(Completion Check vs Success Criteria)"]
        Evaluator -->|Criteria Unmet & Budget Available| Replan["Bounded Replanner"]
        Replan -.-> Planner
        
        Evaluator -->|Criteria Satisfied| DeliverableBuilder["EvidenceGroundedDeliverableBuilder"]
    end
    
    DeliverableBuilder --> FinalDeliverable["Grounded Deliverable<br/>(EXTRACTED, CALCULATED, INFERRED)"]
    FinalDeliverable --> Repo["SQLiteTaskRepository<br/>(Tasks, Checkpoints, Artifacts, WAL)"]
    FinalDeliverable --> WorkspaceArtifacts["Workspace Storage: data/artifacts/"]
```

---

## 4. Task Lifecycle Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant API as REST API / User Interface
    participant Intent as TaskIntentAnalyzer
    participant Catalog as CapabilityCatalog
    participant Planner as DynamicTaskPlanner
    participant Runtime as AgentOrchestrator
    participant Gov as PermissionBroker
    participant Pipeline as DocumentIntelligencePipeline
    participant Eval as TaskResultEvaluator
    participant Repo as SQLiteTaskRepository

    User->>API: POST /api/v1/tasks/submit (prompt, doc_ids, constraints)
    API->>Intent: analyze_intent(prompt, doc_ids)
    Intent-->>API: TaskSpecification (Domains, Criteria, Risk)
    
    API->>Planner: create_plan(task_spec)
    Planner->>Catalog: query_capabilities(domains, operations)
    Catalog-->>Planner: Available Tools, Pipelines, Recipes, Skills
    Planner->>Planner: PlanValidator.validate_or_raise(dag)
    Planner-->>Runtime: Validated TaskPlan

    Runtime->>Repo: save_task(status=RUNNING, plan)
    
    loop For Each Step in TaskPlan
        Runtime->>Gov: check_permission(step, autonomy_level)
        alt Consequential / Level 3 Action
            Gov-->>Runtime: REQUIRE_APPROVAL
            Runtime->>Repo: update_status(WAITING_FOR_APPROVAL)
            Runtime-->>API: Task requires approval
            User->>API: POST /api/v1/tasks/{id}/approve
            API->>Runtime: resume_task(task_id)
        end
        
        Runtime->>Pipeline: execute_step(step_parameters)
        Pipeline-->>Runtime: StepResult (Outputs, Artifacts, Evidence Citations)
        Runtime->>Repo: checkpoint_step(step_id, StepResult)
    end
    
    Runtime->>Eval: evaluate_task_outcome(task_spec, cumulative_context)
    alt Incomplete / Missing Required Output
        Eval-->>Runtime: PARTIALLY_COMPLETE (Replan candidate)
        Runtime->>Planner: replan_remaining_steps(gaps)
    else Completed Satisfactorily
        Eval-->>Runtime: COMPLETE
        Runtime->>Runtime: synthesize_evidence_deliverable()
        Runtime->>Repo: finalize_task(status=COMPLETED, artifacts)
    end
    
    Runtime-->>API: TaskCompletionSummary (Deliverables, Citations)
    API-->>User: Visual Deliverable + Source Evidence Anchors
```

---

## 5. Functional Architecture Deep-Dive

### 5.1 Intent Understanding (`TaskIntentAnalyzer`)
The intent understanding module transforms natural language requests into a structured operational contract.

#### Functional Requirements
1. **Domain Detection:** Categorizes user intent across taxonomy domains (`financial`, `accounting`, `legal`, `corporate`, `regulatory`, `investment`, or `general`).
2. **Document Profiling:** Queries `DocumentRecord` metadata to inspect format, modality (digital, scanned, mixed), and page count.
3. **Requirement Extraction:** Parses specific analytical requests (e.g., *"calculate debt-to-equity"*, *"check audit opinion"*, *"extract section 4"*).
4. **Deliverable & Constraint Extraction:** Resolves requested output format (Markdown, JSON, CSV), language, tone, and formatting constraints.
5. **Risk Classification:** Evaluates whether the requested action is Level 1 (read/analyze), Level 2 (write artifact), or Level 3 (overwrite, high-risk mutation).

### 5.2 Dynamic Task Planning (`DynamicTaskPlanner`)
Replaces the static `DeterministicPlanner` while strictly respecting `PlanValidator` DAG rules.

#### Planning Algorithm
1. **Goal Decomposition:** Deconstructs `TaskSpecification.required_operations` into logical phases:
   - Ingestion & Modality Verification.
   - Modality-Routed Content Extraction (Native or OCR).
   - Domain-Specific Understanding & CDO Construction.
   - Analysis, Calculation & Cross-Document Reconciliation.
   - Report Synthesis, Validation & Deliverable Export.
2. **Capability Matching:** Queries `CapabilityCatalog` to find the most specific capability matching each sub-goal:
   - If an entire declarative `TaskRecipe` fits the request (e.g. `compare_documents_structurally`), bind the recipe as a composite step.
   - If a declarative pipeline matches (e.g. `scanned_document_pipeline`), schedule the pipeline.
   - For bespoke ad-hoc goals, assemble individual tool steps linked by topological dependencies.
3. **DAG Construction & Cycle Prevention:** Builds `PlanStep` instances with explicit `dependencies` list. Runs `PlanValidator.validate_or_raise()` ensuring no cycles (Kahn's algorithm) and valid references.

### 5.3 Unified Capability Discovery (`CapabilityCatalog`)
Provides a single discovery and metadata reflection engine over all DocAgent operations:

```python
class CapabilityType(StrEnum):
    TOOL = "TOOL"                    # Granular governed tool (e.g., extract_table_data)
    PIPELINE = "PIPELINE"            # Multi-stage declarative pipeline (e.g., document_analysis_pipeline)
    RECIPE = "RECIPE"                # Task recipe binding parameters (e.g., generate_analytical_report)
    SKILL = "SKILL"                  # Procedural domain procedure (e.g., financial_ratio_analysis)
    MODEL = "MODEL"                  # Local LLM capability (e.g., reasoning, extraction)

class CapabilityDescriptor(BaseModel):
    capability_id: str
    capability_type: CapabilityType
    name: str
    description: str
    applicable_domains: list[str]
    required_inputs: list[str]
    produced_outputs: list[str]
    autonomy_level: int              # 1, 2, or 3
    is_deterministic: bool
```

### 5.4 Hybrid Workflow Orchestration (`AgentOrchestrator`)
The orchestrator drives execution through a hybrid model without introducing a redundant workflow engine:
- **Deterministic Tool Dispatch:** Steps mapping directly to registered tools are routed via `GovernedStepExecutor` to `ToolExecutionEngine` and executed in isolated worker processes (`SubprocessRunner`).
- **Declarative Pipeline Dispatch:** Steps specifying a `pipeline_id` are executed via `PipelineStepAdapter`, which instantiates `DocumentIntelligencePipeline` with context mapped from task context.
- **Skill Execution:** Steps specifying a procedural skill are executed by `SkillEngine`, executing procedure steps sequentially with intermediate validation.
- **State Checkpointing:** After each step completes, intermediate outputs are serialized to SQLite WAL via `TaskCheckpoint`.

### 5.5 Post-Execution Evaluation & Bounded Replanning
After plan execution, the agent evaluates whether the objective was met:
1. **Output Completeness:** Checks whether all `TaskSpecification.expected_deliverables` exist and are non-empty.
2. **Evidence Completeness:** Checks whether required evidence references exist for all material claims.
3. **Validation Outcome:** Inspects deliverable validation checks (`ValidateDeliverableTool`).
4. **Replanning Decision:**
   - If complete $\to$ Status `COMPLETED`.
   - If a step failed and retries remain $\to$ Retry with alternate tool/adapter.
   - If required data is missing and iteration budget $< \text{max\_replans}$ (default 2) $\to$ Formulate dynamic patch plan for missing nodes.
   - If iteration, time, or resource budget exhausted $\to$ Status `FAILED` with detailed diagnostic error record.

---

## 6. Architectural Decision Records (ADRs) Proposal

Phase 2F establishes five key Architectural Decision Records:

### ADR-0026: Hybrid Deterministic & Agentic Orchestration Model
- **Context:** DocAgent requires flexible agent planning without abandoning fast, verifiable deterministic pipelines.
- **Decision:** Adopt a hybrid hierarchy: High-level dynamic planning by `AgentOrchestrator`, which delegates operational sub-tasks to existing declarative `DocumentIntelligencePipeline` instances and isolated tools.
- **Consequences:** Eliminates code duplication; preserves 100% test coverage from Phase 2E; ensures deterministic reproducibility for standard workflows.

### ADR-0027: Capability Catalog as Unified Extensibility Hub
- **Context:** Tools, pipelines, recipes, skills, and models currently reside in isolated registries.
- **Decision:** Introduce `CapabilityCatalog` providing unified metadata querying, input/output typing, and autonomy tagging across all capability primitives.
- **Consequences:** Decouples task planning from specific tool names; enables pluggable third-party skills without changing core orchestrator code.

### ADR-0028: Provenance Hierarchy and Calculation Grounding
- **Context:** LLMs often hallucinate financial metrics or confuse extracted values with calculated ratios.
- **Decision:** Mandate explicit provenance tags (`EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`) and structured formula audit trails for all numerical findings.
- **Consequences:** Clear auditor auditability; prevents synthetic citation strings from being misrepresented as semantic truth.

### ADR-0029: Bounded Local-First Inference Governance on Apple Silicon
- **Context:** Running local LLMs alongside heavy OCR and PDF parsing on 16GB unified memory risks system out-of-memory crashes.
- **Decision:** Strictly enforce single-concurrency model execution (`max_concurrent_inferences=1`), prompt token ceilings (8,192 tokens), and subprocess memory limits (512 MB).
- **Consequences:** Prevents GPU memory thrashing; ensures stable unattended operation on Apple Silicon M5 hardware.

### ADR-0030: Sanitized Multi-Channel Execution Monitoring
- **Context:** Users and frontend applications need real-time task visibility without exposing proprietary prompt instructions or private model reasoning tokens.
- **Decision:** Decouple `EventRecorder` audit logs from public `ExecutionMonitor` activity streams, emitting sanitized step state summaries and verified findings only.
- **Consequences:** Protects model security; provides clean UX telemetry without cognitive clutter.

---

## 7. Initial Acceptance Criteria & Measurable Test Plan

| Criterion ID | Target Capability | Verification Method | Pass Threshold |
|---|---|---|---|
| **AC-2F-01** | Intent Understanding | Unit test suite with 20 diverse natural-language requests across all 6 taxonomy domains. | 100% valid `TaskSpecification` extraction; correct domain and deliverable classification. |
| **AC-2F-02** | Dynamic Planning | Plan generation tests with single and multi-document objectives. | Valid DAG generated for all tasks; passes `PlanValidator` with 0 circular dependencies. |
| **AC-2F-03** | Capability Discovery | Query catalog by input types, output types, and domains. | Discovers all 16 tools, 4 pipelines, 8 recipes, and registered skills accurately. |
| **AC-2F-04** | Hybrid Orchestration | End-to-end execution of a task invoking both a declarative pipeline and individual tools. | Complete task execution; state persisted in SQLite; zero duplicate executions. |
| **AC-2F-05** | Provenance Grounding | Validate findings in deliverable reports. | 100% of numerical findings tagged with valid provenance and formula audit trail. |
| **AC-2F-06** | Autonomy & Approvals | Execute Level 3 high-risk action simulation. | Execution halts in `WAITING_FOR_APPROVAL`; resumes only after explicit approval API call. |
| **AC-2F-07** | Local Resource Bounds | Concurrency stress test under simulated load. | Concurrency strictly limited to 1; memory remains within configured 16GB budget. |
| **AC-2F-08** | Bounded Replanning | Inject partial extraction failure in step 2. | Orchestrator detects incomplete criteria; triggers replan within budget; succeeds or fails cleanly. |
| **AC-2F-09** | Quality Gates | Static analysis and test coverage. | 100% Ruff clean, Mypy clean, $\ge 90\%$ test coverage across all new packages. |
