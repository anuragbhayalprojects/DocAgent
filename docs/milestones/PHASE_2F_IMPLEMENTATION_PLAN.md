# DocAgent — Phase 2F Implementation Plan

**Document ID:** PLAN-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Engineering Implementation Roadmap (Planning Phase)  
**Parent Blueprint:** `docs/blueprint/PHASE_2F_AGENT_INTELLIGENCE_BLUEPRINT.md`  
**Parent Architecture:** `docs/architecture/PHASE_2F_AGENT_ORCHESTRATION_ARCHITECTURE.md`  
**Baseline Git Commit:** `ff03146` on `audit/phase-2e-final-acceptance-closure`  

---

## 1. Engineering Roadmap Overview

Phase 2F establishes the autonomous agent intelligence layer of DocAgent, connecting the foundational Agent Core (Phase 1) with the document intelligence extraction, CDO, and pipeline services (Phase 2A–2E).

To ensure deterministic delivery, continuous testability, and zero regression of accepted milestones, Phase 2F is partitioned into **six narrowly scoped, sequential engineering sub-milestones**:

```
+----------------------------------------------------------------------------------------+
| Milestone 2F.1: Intent Understanding & Task Specification Engine                       |
| Natural language request parsing, domain classification, and TaskSpecification model   |
+----------------------------------------------------------------------------------------+
                                           |
                                           v
+----------------------------------------------------------------------------------------+
| Milestone 2F.2: Unified Capability Catalog & Procedural Skill Engine                   |
| Unified reflection over 16 tools, 4 pipelines, 8 recipes, and procedural skills        |
+----------------------------------------------------------------------------------------+
                                           |
                                           v
+----------------------------------------------------------------------------------------+
| Milestone 2F.3: Dynamic Task Planning & DAG Synthesis                                  |
| Goal decomposition, capability matching, and DAG plan generation via PlanValidator    |
+----------------------------------------------------------------------------------------+
                                           |
                                           v
+----------------------------------------------------------------------------------------+
| Milestone 2F.4: Hybrid Agent Orchestrator & Pipeline Step Adapter                      |
| Orchestration loop bridging PlanSteps to pipelines, isolated tools, and SQLite state  |
+----------------------------------------------------------------------------------------+
                                           |
                                           v
+----------------------------------------------------------------------------------------+
| Milestone 2F.5: Grounded Deliverables, Outcome Evaluation & Bounded Replanning         |
| Provenance tags, calculation audit trails, task evaluation, and gap-driven replanning  |
+----------------------------------------------------------------------------------------+
                                           |
                                           v
+----------------------------------------------------------------------------------------+
| Milestone 2F.6: High-Level REST API, Activity Monitoring & End-to-End Verification    |
| /api/v1/tasks/* endpoints, sanitized progress telemetry, full quality gate audit       |
+----------------------------------------------------------------------------------------+
```

---

## 2. Detailed Sub-Milestone Specifications

### Milestone 2F.1: Intent Understanding & Task Specification Engine

#### 1. Objective
Transform natural-language user objectives, document references, and operational constraints into structured, strongly-typed `TaskSpecification` objects without requiring technical tool or pipeline names from the user.

#### 2. Scope
- Implement `TaskIntentType` and `TaskSpecification` models in `src/docagent/agent_core/intent/models.py`.
- Implement `TaskIntentAnalyzer` in `src/docagent/agent_core/intent/analyzer.py`:
  - Rule-based deterministic keyword & pattern classifier for standard extraction/analysis tasks.
  - LLM-assisted semantic parser via `ModelGateway` for complex or multi-intent requests.
  - Domain taxonomy integration (`config/document_taxonomy/taxonomy.yaml`).
  - Constraint and deliverable format extractor (Markdown, JSON, CSV).
  - Ambiguity detector and operational risk classifier (Level 1, Level 2, Level 3).

#### 3. Modules Affected
- `src/docagent/agent_core/intent/` (new package)
- `src/docagent/agent_core/domain.py` (extend `Task` model to reference `TaskSpecification`)

#### 4. Dependencies
- `src/docagent/agent_core/domain.py`
- `src/docagent/models/gateway/gateway.py`
- `config/document_taxonomy/taxonomy.yaml`

#### 5. Expected Tests
- `tests/unit/test_task_intent_analyzer.py`:
  - Natural-language intent classification across all 6 taxonomy domains.
  - Correct extraction of target deliverable formats and numerical constraints.
  - Ambiguity detection when documents are omitted or goals are contradictory.
  - Risk assessment: read-only analysis $\to$ LOW; artifact creation $\to$ MEDIUM; overwrite/external $\to$ HIGH.
  - Fallback to deterministic rules when LLM provider is offline.

#### 6. Acceptance Criteria
- 100% test pass rate across test suite.
- Zero mandatory cloud dependencies (works with local rule engine and `MockProvider` / `OllamaProvider`).
- $\ge 90\%$ test coverage on `agent_core/intent/`.

#### 7. Risks & Mitigations
- *Risk:* Prompt injection or ambiguous phrasing causing unpredictable specifications.
- *Mitigation:* Strict Pydantic schema validation with enum constraints and fallback to `TaskIntentType.EXTRACTION` on unrecognized inputs.

#### 8. Out-of-Scope
- Generating execution plans (deferred to Milestone 2F.3).
- Dispatching tools or running models for document analysis.

---

### Milestone 2F.2: Unified Capability Catalog & Procedural Skill Engine

#### 1. Objective
Provide a unified discovery mechanism reflecting all available operational primitives (tools, declarative pipelines, task recipes, procedural skills, models) and implement the declarative skill execution engine.

#### 2. Scope
- Implement `CapabilityType`, `CapabilityDescriptor`, and `CapabilityQuery` in `src/docagent/agent_core/capabilities/models.py`.
- Implement `CapabilityCatalog` in `src/docagent/agent_core/capabilities/catalog.py`:
  - Auto-discovers 16 registered tools from `register_all_document_tools()`.
  - Auto-discovers 4 pipelines from `PipelineFactory`.
  - Auto-discovers 8 task recipes from `RecipeRegistry`.
  - Auto-discovers procedural skills from `skills_registry/`.
  - Auto-discovers available model capabilities from `CapabilityRegistry`.
- Implement `SkillRegistry` and `SkillEngine` in `src/docagent/skills/`:
  - Loads and validates skill YAML files conforming to `skills_registry/skills_template.yaml`.
  - Translates skill procedure steps into executable `PlanStep` sequences.
  - Create initial foundational skill: `financial_ratio_analysis.yaml`.

#### 3. Modules Affected
- `src/docagent/agent_core/capabilities/` (new package)
- `src/docagent/skills/` (package implementation)
- `skills_registry/financial_analysis/` (skill YAML definition)

#### 4. Dependencies
- `src/docagent/tools/registry.py`
- `src/docagent/document_intelligence/pipeline/factory.py`
- `src/docagent/document_intelligence/recipes/registry.py`
- `src/docagent/models/capabilities/registry.py`

#### 5. Expected Tests
- `tests/unit/test_capability_catalog.py`:
  - Catalog correctly registers and queries all 16 tools, 4 pipelines, and 8 recipes.
  - Filtering by domain, input types, output types, and autonomy levels.
- `tests/unit/test_skill_engine.py`:
  - Parsing and validating skills against `skills_template.yaml`.
  - Skill execution step translation into `PlanStep` sequences.
  - Error handling for malformed skill YAMLs.

#### 6. Acceptance Criteria
- Catalog queries return valid descriptors with accurate input/output schemas.
- Skill engine parses and compiles `financial_ratio_analysis` into a valid plan sequence.
- $\ge 90\%$ test coverage on `capabilities/` and `skills/`.

#### 7. Risks & Mitigations
- *Risk:* Capability registration drift when new tools or pipelines are added.
- *Mitigation:* Dynamic reflection over existing singleton factories (`PipelineFactory`, `RecipeRegistry`, `ToolRegistry`).

#### 8. Out-of-Scope
- Dynamic task plan formulation (deferred to 2F.3).

---

### Milestone 2F.3: Dynamic Task Planning & DAG Synthesis

#### 1. Objective
Implement `DynamicTaskPlanner` to synthesize verifiable, executable DAG task plans from `TaskSpecification` inputs using capabilities discovered in `CapabilityCatalog`.

#### 2. Scope
- Implement `DynamicTaskPlanner` in `src/docagent/agent_core/planning/dynamic_planner.py` implementing `Planner`:
  - Goal decomposition into Ingestion, Extraction, Understanding, Analysis, and Reporting.
  - Modality-aware routing (attaches OCR parameters if scanned pages detected).
  - Recipe and pipeline binding when standard workflows match user intent.
  - Ad-hoc tool chain synthesis for custom analytical queries.
  - Prerequisite dependency resolution and cycle-free topological ordering.
- Integrate with `PlanValidator` to guarantee structural validity (Kahn's cycle detection).
- Preserve existing `DeterministicPlanner` as a deterministic fallback.

#### 3. Modules Affected
- `src/docagent/agent_core/planning/dynamic_planner.py` (new)
- `src/docagent/agent_core/planning/__init__.py`

#### 4. Dependencies
- `src/docagent/agent_core/domain.py`
- `src/docagent/agent_core/planning/planner.py` (`PlanValidator`, `Planner`)
- `src/docagent/agent_core/capabilities/catalog.py`
- `src/docagent/agent_core/intent/models.py`

#### 5. Expected Tests
- `tests/unit/test_dynamic_task_planner.py`:
  - Dynamic plan generation for single digital PDF (validate $\to$ extract $\to$ CDO $\to$ report).
  - Dynamic plan generation for scanned PDF (routes OCR strategy $\to$ extract tables).
  - Multi-document comparison plan binding `compare_documents_structurally` recipe.
  - Strict cycle detection rejection via `PlanValidator`.
  - Preservation of retry limits and expected output formats per step.

#### 6. Acceptance Criteria
- 100% of generated plans pass `PlanValidator.validate_or_raise()` with 0 circular dependencies.
- Step dependencies properly serialize and deserialize to/from SQLite.
- $\ge 90\%$ test coverage on `agent_core/planning/`.

#### 7. Risks & Mitigations
- *Risk:* Overly complex plans with unnecessary steps causing high latency.
- *Mitigation:* Planner heuristic enforces minimal necessary DAG depth (maximum 8 steps for standard tasks).

#### 8. Out-of-Scope
- Step execution loop and tool running (deferred to 2F.4).

---

### Milestone 2F.4: Hybrid Agent Orchestrator & Pipeline Step Adapter

#### 1. Objective
Establish the execution bridge between `AgentRuntime` task plans and `DocumentIntelligencePipeline` instances, enabling seamless execution of deterministic tools, multi-stage pipelines, and procedural skills under strict governance.

#### 2. Scope
- Implement `PipelineStepAdapter` in `src/docagent/agent_core/orchestrator/pipeline_adapter.py`:
  - Allows a `PlanStep` with `operation="invoke_pipeline"` or `operation="invoke_recipe"` to execute a `DocumentIntelligencePipeline` seamlessly.
  - Maps `TaskContext` into `PipelineContext` and translates pipeline results back to step execution outputs.
- Implement `AgentOrchestrator` in `src/docagent/agent_core/orchestrator/orchestrator.py`:
  - Extends `AgentRuntime` to support dynamic plans, pipeline steps, skill steps, and tool steps.
  - Integrates `GovernedStepExecutor` and `PermissionBroker` for Autonomy Level 1, 2, 3 verification.
  - Checkpoints step results to SQLite WAL after every execution.
  - Manages task lifecycle transitions (`CREATED` $\to$ `ACCEPTED` $\to$ `PLANNING` $\to$ `READY` $\to$ `RUNNING` $\to$ `COMPLETED` / `FAILED` / `WAITING_FOR_APPROVAL`).

#### 3. Modules Affected
- `src/docagent/agent_core/orchestrator/` (new package)
- `src/docagent/agent_core/execution_loop/executor.py` (enhanced tool execution adapters)

#### 4. Dependencies
- `src/docagent/agent_core/runtime/runtime.py`
- `src/docagent/document_intelligence/pipeline/pipeline.py`
- `src/docagent/agent_core/permissions/broker.py`
- `src/docagent/persistence/sqlite_repository.py`

#### 5. Expected Tests
- `tests/unit/test_agent_orchestrator.py`:
  - End-to-end task execution containing a mix of direct tool steps and pipeline steps.
  - Proper mapping of context variables across step boundaries.
  - SQLite checkpoint verification after each step.
  - Autonomy Level 3 pause when human approval is required (`WAITING_FOR_APPROVAL`).
  - Safe recovery and resumption of in-flight tasks after process restart.

#### 6. Acceptance Criteria
- Zero duplicate execution engines; declarative pipelines reused via `PipelineStepAdapter`.
- Interrupted tasks resume cleanly from last completed step.
- $\ge 90\%$ test coverage on `agent_core/orchestrator/`.

#### 7. Risks & Mitigations
- *Risk:* Context variable collisions between pipeline outputs and task context.
- *Mitigation:* Explicit namespacing of step outputs using `output_keys` mapping.

#### 8. Out-of-Scope
- Deliverable report formatting (deferred to 2F.5).

---

### Milestone 2F.5: Grounded Deliverables, Outcome Evaluation & Bounded Replanning

#### 1. Objective
Ensure every analytical finding in generated deliverables carries verifiable provenance and mathematical audit trails, and implement post-execution task outcome evaluation with bounded replanning.

#### 2. Scope
- Implement `EvidenceGroundedDeliverableBuilder` in `src/docagent/document_intelligence/transformation/deliverable_builder.py`:
  - Enforces provenance markers: `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`.
  - Attaches calculation audit trails (formula, inputs, units, reporting periods, citations).
  - Emits formatted deliverables in Markdown, structured JSON, and CSV.
- Implement `TaskResultEvaluator` and `ReplanningEngine` in `src/docagent/agent_core/evaluation/evaluator.py`:
  - Evaluates final task outputs against `TaskSpecification.completion_criteria`.
  - Determines outcome status: `COMPLETE`, `PARTIALLY_COMPLETE`, `NEEDS_USER_INPUT`, `NEEDS_APPROVAL`, `FAILED`.
  - Triggers bounded dynamic replanning (maximum 2 replans, bound enforced by `RuntimeLimits`) to address missing data or failed steps.

#### 3. Modules Affected
- `src/docagent/document_intelligence/transformation/` (new builder module)
- `src/docagent/agent_core/evaluation/` (new package)

#### 4. Dependencies
- `src/docagent/agent_core/domain.py`
- `src/docagent/document_intelligence/canonical_document/models.py`
- `src/docagent/evaluation/scorers.py`

#### 5. Expected Tests
- `tests/unit/test_grounded_deliverable_builder.py`:
  - Generation of Markdown report containing explicit formula audit trails and citations.
  - Verification that ungrounded claims are flagged as `UNVERIFIED`.
- `tests/unit/test_task_result_evaluator_and_replanner.py`:
  - Evaluation of completed task against criteria (returns `COMPLETE`).
  - Detection of missing tabular data (returns `PARTIALLY_COMPLETE` $\to$ triggers replan).
  - Enforcement of maximum replanning iteration limits (prevents infinite replanning loops).

#### 6. Acceptance Criteria
- 100% of numerical calculations in final deliverables include source citations and formula trails.
- Replanning bounded strictly to configured iteration limits.
- $\ge 90\%$ test coverage on deliverable builder and task evaluator.

#### 7. Risks & Mitigations
- *Risk:* Overly strict completion criteria causing infinite replanning loops.
- *Mitigation:* Hard limit of 2 replan attempts per task; transitions to `FAILED` with explicit diagnostic explanation if budget exhausted.

#### 8. Out-of-Scope
- REST API endpoint exposure (deferred to 2F.6).

---

### Milestone 2F.6: High-Level REST API, Activity Monitoring & End-to-End Verification

#### 1. Objective
Expose high-level agent endpoints in the FastAPI layer, implement user-facing sanitized execution progress monitoring, and execute comprehensive end-to-end acceptance audits across the entire DocAgent stack.

#### 2. Scope
- Implement `ExecutionMonitor` in `src/docagent/agent_core/monitoring/monitor.py`:
  - Emits real-time, user-safe activity snapshots (current step, progress percent, duration, verified findings).
  - Suppresses model chain-of-thought tokens and system prompts.
- Extend `src/docagent/api/routes.py` and `service.py`:
  - `POST /api/v1/tasks/submit`: Accept natural-language prompt + documents $\to$ returns task ID and initial plan.
  - `GET /api/v1/tasks/{task_id}/status`: Poll task progress, current step, and sanitized activity stream.
  - `GET /api/v1/tasks/{task_id}/deliverables`: Download verified deliverables.
  - `POST /api/v1/tasks/{task_id}/approve`: Issue human approval for Level 3 paused steps.
  - `POST /api/v1/tasks/{task_id}/cancel`: Cancel in-flight task execution cooperatively.
- Perform comprehensive end-to-end integration verification and author Phase 2F completion report.

#### 3. Modules Affected
- `src/docagent/api/routes.py`
- `src/docagent/api/service.py`
- `src/docagent/api/models.py`
- `src/docagent/agent_core/monitoring/` (new package)

#### 4. Dependencies
- `src/docagent/agent_core/orchestrator/orchestrator.py`
- `src/docagent/api/routes.py`

#### 5. Expected Tests
- `tests/unit/test_task_api_integration.py` (FastAPI TestClient):
  - Submit task with natural language prompt (returns HTTP 200 and initial plan).
  - Query status and sanitized activity stream (verifies zero CoT tokens leaked).
  - Approval submission for Level 3 tasks (transitions from `WAITING_FOR_APPROVAL` to `RUNNING`).
  - Error sanitization on 400, 403, 404, 422, 500 without path or stack trace leakage.
- `tests/integration/test_phase2f_end_to_end_agent.py`:
  - End-to-end execution of a complete multi-document financial filing analysis task from prompt to verified report.

#### 6. Acceptance Criteria
- All 5 new/modified API endpoints verified with `TestClient`.
- Full project test suite passes with zero failures.
- Overall test coverage across Phase 2F packages $\ge 90\%$.
- All quality gates (Ruff format, Ruff check, Mypy strict, Phase 0 verification, Graphify update) pass cleanly.

#### 7. Risks & Mitigations
- *Risk:* Long-running tasks blocking synchronous API HTTP requests.
- *Mitigation:* Background task execution with status polling endpoint or WebSocket/SSE activity streaming.

#### 8. Out-of-Scope
- Frontend React/Web interface implementation (Phase 3).

---

## 3. Risk Assessment & Architectural Guardrails

| Risk Category | Specific Risk | Severity | Architectural Mitigation & Defense |
|---|---|---|---|
| **Resource Exhaustion** | Heavy model inference concurrent with OCR/parsing on 16GB unified memory causing system OOM crash. | **High** | `ResourceManager` enforces `max_concurrent_inferences=1`. Model inference and heavy OCR are serialized; subprocess memory capped at 512MB. |
| **Hallucination** | Agent reporting fabricated financial figures or false compliance conclusions. | **High** | Mandatory provenance tags (`EXTRACTED`, `CALCULATED`, `INFERRED`). All numerical claims must have source bounding-box citations and formula audit trails. `UNVERIFIED` claims are explicitly flagged. |
| **Autonomous Drift** | Agent entering infinite planning/replanning loops or executing unauthorized mutations. | **Critical** | Hard replanning limits (max 2). Fixed state transition state machine (ADR-0016). Autonomy Level 3 requires explicit human approval via `/tasks/{id}/approve`. |
| **Security Leakage** | Exposing proprietary prompts, internal paths, or model reasoning tokens through API. | **Medium** | `ExecutionMonitor` provides filtered, sanitized summaries. FastAPI HTTPException handlers sanitize all error details. |
| **Code Regression** | Disrupting previously accepted Phase 2A–2E pipeline and tool behavior. | **High** | Zero refactoring of existing pipeline or extraction code. `PipelineStepAdapter` consumes existing pipeline engines as black-box components without modification. |

---

## 4. Architectural Boundaries Checklist

During all subsequent Phase 2F sub-milestones, the following boundaries **must remain unbroken**:
- [x] **No Arbitrary Shell Calls:** Subprocess execution mediated strictly by `SubprocessRunner` with whitelisted Python entrypoints.
- [x] **No Mandatory Cloud APIs:** Local Ollama, MLX, and deterministic fallback engines functional offline.
- [x] **No Automatic Model Downloads:** User controls model assets via local system tools.
- [x] **No Microservices or Heavy Infrastructure:** Single modular monolith with SQLite WAL persistence.
- [x] **No Frontend Code in Backend Milestones:** Deliverables limited to API contracts and wireframe specifications.
- [x] **Git Lineage Discipline:** Feature branch `feature/phase-2f-agent-intelligence` based strictly on verified baseline commit `ff03146`.
