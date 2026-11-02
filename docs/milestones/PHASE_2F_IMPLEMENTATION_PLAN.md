# DocAgent — Phase 2F Implementation Plan

**Document ID:** PLAN-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Engineering Implementation Roadmap (Refined for Governance Alignment)  
**Parent Blueprint:** `docs/blueprint/PHASE_2F_AGENT_INTELLIGENCE_BLUEPRINT.md`  
**Parent Architecture:** `docs/architecture/PHASE_2F_AGENT_ORCHESTRATION_ARCHITECTURE.md`  
**Baseline Git Commit:** `ff03146` on `audit/phase-2e-final-acceptance-closure`  
**Authoritative Governance Baseline:** `config/policies/constitution.yaml`  

---

## 1. Engineering Roadmap Overview

Phase 2F establishes the autonomous agent intelligence layer of DocAgent, connecting the foundational Agent Core (Phase 1) with the document intelligence extraction, CDO, and pipeline services (Phase 2A–2E).

To ensure deterministic delivery, continuous testability, early validation of the end-to-end user loop, and zero regression of accepted milestones, Phase 2F is partitioned into **six sequential engineering sub-milestones**, featuring an early end-to-end vertical slice at Milestone 2F.3:

```mermaid
flowchart TD
    M1["Milestone 2F.1: Unified Capability Catalog & Discovery Bridge<br/><i>Reflection over 16 tools, 4 pipelines, 8 recipes, models & progressive discovery</i>"]
    M2["Milestone 2F.2: Declarative Skill Engine & Procedural Workflows<br/><i>Schema-validated YAML execution under src/docagent/skills/ with zero dynamic code</i>"]
    M3["Milestone 2F.3: Early End-to-End Vertical Slice<br/><i>Natural language objective -> Intent -> Capability discovery -> Governed pipeline -> Artifacts</i>"]
    M4["Milestone 2F.4: Grounding, Provenance Contracts & Mathematical Verification<br/><i>8-dimension validation, EXTRACTED/CALCULATED/INFERRED, formula audit trails</i>"]
    M5["Milestone 2F.5: Human Approval, Autonomy Enforcement & Checkpointing<br/><i>Level 1/2/3 governance, PolicyEngine integration, WAITING_FOR_APPROVAL, crash recovery</i>"]
    M6["Milestone 2F.6: Multi-Turn Sessions, Dual-Pane Artifact Store & Final Integration<br/><i>SessionStore, 3-store memory, REST API, sanitized telemetry, full benchmark audit</i>"]

    M1 --> M2 --> M3 --> M4 --> M5 --> M6
```

---

## 2. Detailed Sub-Milestone Specifications

### Milestone 2F.1: Unified Capability Catalog & Discovery Bridge

#### 1. Objective
Establish a unified discovery and reflection catalog (`CapabilityCatalog`) that registers all operational capabilities (16 tools, 4 pipelines, 8 task recipes, procedural skills, and local models) with standardized descriptor schemas, progressive discovery, and authoritative autonomy tagging.

#### 2. Scope
- Implement `CapabilityKind`, `CapabilityDescriptor`, and `CapabilityQuery` in `src/docagent/agent_core/capabilities/models.py`.
- Implement `CapabilityCatalog` in `src/docagent/agent_core/capabilities/catalog.py`:
  - Auto-discovers 16 registered tools from `ToolRegistry`.
  - Auto-discovers 4 declarative pipelines from `PipelineFactory`.
  - Auto-discovers 8 task recipes from `RecipeRegistry`.
  - Auto-discovers registered local model capabilities from `CapabilityRegistry`.
  - Implements 3-stage progressive discovery (coarse domain/format filter $\to$ schema resolution $\to$ parameter binding).
  - Tags every capability with its authoritative autonomy tier:
    - `AutonomyLevel.LEVEL_1`: Autonomous analysis (read, extract, calculate, report).
    - `AutonomyLevel.LEVEL_2`: Controlled workspace operations (write in `data/artifacts/`).
    - `AutonomyLevel.LEVEL_3`: Consequential or external operations (approval required; disabled in POC).

#### 3. Modules Affected
- `src/docagent/agent_core/capabilities/` (new package)
- `src/docagent/tools/registry.py` (expose reflection helper)
- `src/docagent/document_intelligence/pipeline/factory.py` (expose pipeline descriptor helper)
- `src/docagent/document_intelligence/recipes/registry.py` (expose recipe descriptor helper)

#### 4. Dependencies
- `src/docagent/tools/registry.py`
- `src/docagent/document_intelligence/pipeline/pipeline_factory.py`
- `src/docagent/document_intelligence/recipes/registry.py`
- `src/docagent/models/capabilities/registry.py`
- `src/docagent/agent_governance/autonomy.py`

#### 5. Expected Tests
- `tests/unit/test_capability_catalog.py`:
  - Catalog correctly registers and queries all 16 tools, 4 pipelines, and 8 recipes.
  - Progressive discovery: coarse domain filter reduces token footprint; full schemas returned on demand.
  - Autonomy level verification: all analytical tools tagged Level 1; artifact writing tagged Level 2; shell tagged Level 3 Prohibited.
  - Negative tests: query with invalid domain or unsupported format returns empty list cleanly without exceptions.
  - Invariant tests: modifying a returned descriptor copy does not mutate the catalog registry.

#### 6. Measurable Acceptance Criteria
- 100% test pass rate across new test suite.
- 100% of existing 16 tools, 4 pipelines, and 8 recipes discoverable via `CapabilityCatalog`.
- Coarse query response footprint $\le 200$ tokens per query.
- $\ge 90\%$ test coverage on `agent_core/capabilities/`.

#### 7. Resource Constraints & Limits
- In-memory catalog initialization time $\le 50\text{ ms}$.
- Zero model inference or network calls required for catalog operations.

#### 8. Risks & Mitigations
- *Risk:* Capability registration drift when new tools or pipelines are added.
- *Mitigation:* Automated unit test asserting parity between `ToolRegistry`, `PipelineFactory`, and `CapabilityCatalog`.

#### 9. Out-of-Scope
- Task planning or execution loop dispatch (deferred to 2F.2 / 2F.3).

---

### Milestone 2F.2: Declarative Skill Engine & Procedural Workflows [COMPLETED & ACCEPTED]

> **Status: ACCEPTED** (Post-Implementation Audit & Hardening Complete).
> - Declarative skill runtime implemented under `src/docagent/skills/`.
> - 84 unit, integration, and security tests passing with 91% code coverage.
> - Full test suite passing across all 700 tests with zero regressions.
> - Idempotency guards, Autonomy Level 3 barriers, strict dependency topological order checks, defensive deep-copy immutability, and 4-tier memory alignment fully verified.

#### 1. Objective
Implement the declarative `SkillEngine` and `SkillRegistry` under `src/docagent/skills/` to parse, validate, and execute schema-validated procedural skills from `skills_registry/` without dynamic Python or shell code execution.

#### 2. Scope
- Implement `SkillDefinition`, `SkillStep`, and `SkillPrerequisite` models in `src/docagent/skills/models.py`.
- Implement `SkillRegistry` in `src/docagent/skills/registry.py`:
  - Loads and validates skill YAML files conforming to `skills_registry/skills_template.yaml`.
  - Validates compatibility against available capabilities in `CapabilityCatalog`.
- Implement `SkillEngine` in `src/docagent/skills/engine.py`:
  - Compiles declarative skill steps into executable `PlanStep` sequences.
  - Resolves variable bindings (`${inputs.document_path}`, `${steps.extract.output.table_id}`).
  - Enforces strict prohibition against Python `eval()`, `exec()`, or subprocess shell calls.
  - Manages step-level retry counts and deterministic validation assertions.
- Create foundational financial skill: `skills_registry/financial_analysis/financial_ratio_analysis.yaml`.

#### 3. Modules Affected
- `src/docagent/skills/` (package implementation)
- `skills_registry/financial_analysis/` (skill YAML definition)

#### 4. Dependencies
- `src/docagent/agent_core/domain.py`
- `src/docagent/agent_core/capabilities/catalog.py`
- `skills_registry/skills_template.yaml`

#### 5. Expected Tests
- `tests/unit/test_skill_engine.py`:
  - Validation of skill YAML files against Pydantic schema.
  - Compilation of skill procedure into cycle-free `PlanStep` sequence.
  - Variable binding resolution across dependent steps.
  - Negative test: reject skill definitions containing shell commands or unwhitelisted capabilities.
  - Negative test: reject skill definitions with cyclic dependencies.
  - Failure scenario: simulated step failure triggers defined skill error recovery.

#### 6. Measurable Acceptance Criteria
- `financial_ratio_analysis.yaml` successfully loads, validates, and compiles to a valid `TaskPlan`.
- Zero dynamic code evaluation (`eval`, `exec`, shell) in the codebase.
- $\ge 90\%$ test coverage on `src/docagent/skills/`.

#### 7. Resource Constraints & Limits
- Skill compilation time $\le 20\text{ ms}$ per skill.
- Subprocess execution strictly offloaded to isolated tool runners.

#### 8. Risks & Mitigations
- *Risk:* Complex variable bindings leading to runtime `KeyError` during step execution.
- *Mitigation:* Static dry-run binding validation at skill compilation time.

#### 9. Out-of-Scope
- End-to-end task execution via natural language (deferred to Milestone 2F.3).

---

### Milestone 2F.3: Early End-to-End Vertical Slice: Governed Pipeline Execution via Natural Language

#### 1. Objective
Demonstrate an early, fully functional end-to-end vertical slice connecting a user natural-language request to governed pipeline execution, deterministic validation, evidence-linked deliverable synthesis, and state persistence.

#### 2. Scope
- Implement `TaskIntentAnalyzer` in `src/docagent/agent_core/intent/analyzer.py`:
  - Translates natural-language objective + document paths into `TaskSpecification`.
  - Determines intent type, target domain, and deliverable format.
- Implement `PipelineStepAdapter` in `src/docagent/agent_core/orchestrator/pipeline_adapter.py`:
  - Enables a `PlanStep` with `operation="invoke_pipeline"` to execute a `DocumentIntelligencePipeline`.
  - Maps `TaskContext` into `PipelineContext` and translates pipeline results back to step execution outputs.
- Connect the end-to-end 8-stage vertical slice:
  1. User submits a natural-language document task.
  2. System interprets the objective into `TaskSpecification`.
  3. Relevant capabilities and skills are discovered via `CapabilityCatalog`.
  4. Appropriate existing document pipeline is selected (e.g. `standard_document_pipeline`).
  5. Pipeline executes through governed interfaces (`PermissionBroker`, `PolicyEngine`).
  6. Results are validated against document evidence.
  7. Evidence-linked output is returned with source page references.
  8. Task state and artifacts are persisted to SQLite WAL and `data/artifacts/`.

#### 3. Modules Affected
- `src/docagent/agent_core/intent/` (new package)
- `src/docagent/agent_core/orchestrator/` (new package)
- `src/docagent/agent_core/runtime/runtime.py` (adapter integration)

#### 4. Dependencies
- `src/docagent/agent_core/capabilities/catalog.py`
- `src/docagent/agent_core/permissions/broker.py`
- `src/docagent/document_intelligence/pipeline/pipeline.py`
- `src/docagent/persistence/sqlite_repository.py`

#### 5. Expected Tests
- `tests/integration/test_phase2f_vertical_slice.py`:
  - Full execution of 8-stage slice using a test PDF filing.
  - Verify `TaskSpecification` properly captures user prompt.
  - Verify pipeline executes via `PipelineStepAdapter` under `PermissionBroker`.
  - Verify task status transitions from `CREATED` $\to$ `RUNNING` $\to$ `COMPLETED`.
  - Verify artifacts are persisted to `data/artifacts/` within workspace boundaries.
  - Negative test: submission with non-existent document path fails gracefully with descriptive error.
  - Recovery test: interrupt execution at step 2, restart runtime, and verify resumption from last completed step.

#### 6. Measurable Acceptance Criteria
- 100% pass rate on end-to-end vertical slice integration test.
- Zero manual intervention required; fully autonomous Level 1 & 2 execution.
- All executed tools and stages pass through `PermissionBroker`.
- $\ge 90\%$ test coverage on `intent/` and `orchestrator/`.

#### 7. Resource Constraints & Limits
- Execution completes within 60 seconds on Apple Silicon M5 baseline for a standard 3-page filing.
- Model inference strictly serialized (`max_concurrent_inferences=1`).
- Memory remains within 512MB per tool process.

#### 8. Risks & Mitigations
- *Risk:* Disconnect between pipeline stage output formats and step execution contexts.
- *Mitigation:* Strict Pydantic serialization via `PipelineStepAdapter`.

#### 9. Out-of-Scope
- Complex 8-dimension grounding verification and formula audit trails (deferred to Milestone 2F.4).
- Level 3 human approval pause/resume (deferred to Milestone 2F.5).

---

### Milestone 2F.4: Grounding, Provenance Contracts & Mathematical Verification Engine

#### 1. Objective
Establish the `GroundingVerifier` evaluating findings across the 8 validation dimensions, enforce the structured provenance hierarchy (`EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`), and build deterministic mathematical calculation audit trails.

#### 2. Scope
- Implement `GroundingVerifier` in `src/docagent/agent_core/grounding/verifier.py`:
  - Evaluates the 8 validation dimensions:
    1. Reference syntax validity (`validate_evidence_reference_format`).
    2. Evidence existence and document identity in CDO.
    3. Page, segment, and coordinate validity within page bounds.
    4. Evidence-to-claim consistency (exact match for extractions; local LLM semantic check if available).
    5. Extraction confidence thresholds (OCR / parser confidence).
    6. Mathematical reproducibility (deterministic recalculation of formulas).
    7. Cross-document consistency checking.
    8. Human validation tracking.
  - Explicitly documents and reports when semantic verification is unavailable or uncertain.
  - Attaches calculation audit trails (formula, inputs, units, reporting period, tolerance).
  - Flags ungrounded claims explicitly as `UNVERIFIED`.
- Preserve existing `EvidenceIntegrityScorer` in `src/docagent/evaluation/scorers.py` without modifying its documented scope.

#### 3. Modules Affected
- `src/docagent/agent_core/grounding/` (new package)
- `src/docagent/document_intelligence/transformation/` (grounded deliverable synthesis)

#### 4. Dependencies
- `src/docagent/document_intelligence/canonical_document/models.py`
- `src/docagent/evaluation/metrics.py`
- `src/docagent/models/gateway/gateway.py`

#### 5. Expected Tests
- `tests/unit/test_grounding_verifier.py`:
  - Validate `EXTRACTED` finding: confirms page coordinates and exact text match against CDO.
  - Validate `CALCULATED` finding: re-executes formula (e.g. Current Assets / Current Liabilities); passes if recalculated within tolerance.
  - Negative test: calculated finding with incorrect math fails recalculation and is tagged `CORRECTED` or flagged.
  - Negative test: citation with out-of-bounds coordinates tagged `UNVERIFIED`.
  - Negative test: citation with non-existent document ID tagged `UNVERIFIED`.
  - Offline test: when model gateway is offline, semantic consistency is skipped and limitation is explicitly recorded in `limitations` list.

#### 6. Measurable Acceptance Criteria
- 100% of numerical findings in deliverables carry explicit provenance tags.
- 100% of calculated values retain verified formula audit trails.
- Zero false claims of correctness based purely on citation string regex matching.
- $\ge 90\%$ test coverage on `agent_core/grounding/`.

#### 7. Resource Constraints & Limits
- Deterministic verification overhead $\le 10\text{ ms}$ per finding.
- Zero LLM calls required for dimensions 1, 2, 3, 5, 6.

#### 8. Risks & Mitigations
- *Risk:* Floating point rounding errors causing legitimate financial ratio calculations to fail recalculation.
- *Mitigation:* Configurable tolerance ($\pm 10^{-4}$) in `CalculationAuditTrail`.

#### 9. Out-of-Scope
- Human approval workflows for low-confidence findings (deferred to Milestone 2F.5).

---

### Milestone 2F.5: Human Approval, Autonomy Enforcement & Checkpointing/Recovery

#### 1. Objective
Enforce the authoritative three-tier autonomy model and 6-tier policy precedence through `PolicyEngine` and `PermissionBroker`, implement the `WAITING_FOR_APPROVAL` lifecycle state for Level 3 actions, and verify crash resilience through SQLite WAL checkpoint recovery.

#### 2. Scope
- Enforce authoritative autonomy tiers:
  - **Level 1 — Autonomous analysis:** Read documents, extract, calculate, compare, and report (approval required: false).
  - **Level 2 — Controlled workspace operations:** Scoped modifications to authorized workspace roots (`data/artifacts/`, `data/temporary/`, `data/cache`; approval required: false).
  - **Level 3 — Consequential or external actions:** External communications, permanent deletions, consequential financial transactions (approval required: true; disabled in initial POC).
- Implement human approval gate in `AgentOrchestrator`:
  - When an action returns `REQUIRE_APPROVAL` from `PolicyEngine`, transition task to `TaskStatus.WAITING_FOR_APPROVAL`.
  - Persist snapshot checkpoint to SQLite WAL via `TaskCheckpoint`.
  - Pause execution loop cleanly without thread locking.
  - Resume execution from checkpoint when approval is recorded via `ApprovalManager`.
- Implement crash injection and resumption verification:
  - Recover in-flight steps left in `RUNNING` status upon application restart.
  - Re-run or recover state from SQLite WAL without data loss.

#### 3. Modules Affected
- `src/docagent/agent_core/orchestrator/`
- `src/docagent/agent_governance/engine.py`
- `src/docagent/agent_governance/approval/manager.py`
- `src/docagent/persistence/sqlite_repository.py`

#### 4. Dependencies
- `src/docagent/agent_core/domain.py`
- `src/docagent/agent_core/permissions/broker.py`
- `src/docagent/persistence/sqlite_repository.py`

#### 5. Expected Tests
- `tests/integration/test_autonomy_and_approval_lifecycle.py`:
  - Level 1 analytical task executes autonomously to completion without pause.
  - Level 2 workspace write executes within `data/artifacts/` without pause.
  - Level 2 write attempting path traversal (`../`) is denied by `PolicyEngine`.
  - Level 3 action pauses execution, transitions task to `WAITING_FOR_APPROVAL`, and creates approval request.
  - Approval submission via `ApprovalManager` resumes task to `RUNNING` and completes successfully.
  - Rejection of approval transitions task to `CANCELLED`.
  - Crash injection test: kill process during step execution, instantiate fresh runtime, call `resume_task()`, verify clean completion.

#### 6. Measurable Acceptance Criteria
- 100% compliance with authoritative autonomy tiers.
- Zero directory traversal escapes from designated workspace roots.
- Interrupted tasks resume cleanly from latest checkpoint with 0 duplicate executions.
- $\ge 90\%$ test coverage on approval orchestration and recovery.

#### 7. Resource Constraints & Limits
- Paused tasks consume 0 CPU cycles and 0 active threads (persisted in SQLite).
- Checkpoint serialization and deserialization time $\le 15\text{ ms}$.

#### 8. Risks & Mitigations
- *Risk:* Database lock contention during high-frequency checkpointing.
- *Mitigation:* SQLite configured with `PRAGMA journal_mode=WAL` and busy timeout of 5,000ms.

#### 9. Out-of-Scope
- Web UI frontend implementation (Phase 3).

---

### Milestone 2F.6: Multi-Turn Sessions, Dual-Pane Artifact Store & Final Acceptance

#### 1. Objective
Implement persistent conversational sessions (`SessionStore`), establish the three-store memory boundaries (working, episodic, curated), construct the dual-pane visualization artifact data model, expose high-level REST API endpoints, and execute full project regression benchmarks.

#### 2. Scope
- Implement `SessionStore` in `src/docagent/agent_core/session/store.py`:
  - Manages session lifecycle, TTL, document bindings, and compact context summaries.
  - Enforces three-store memory boundaries (ADR-0006): prevents automatic promotion of raw confidential documents into curated memory.
- Implement `ArtifactManager` in `src/docagent/agent_core/session/artifacts.py`:
  - Manages deliverables and visual overlays supporting the Two-Pane Review Workspace (rendered page rasters, bounding-box coordinate maps, structured findings).
- Implement `ExecutionMonitor` in `src/docagent/agent_core/monitoring/monitor.py`:
  - Emits real-time, sanitized activity streams suppressing private model reasoning tokens (CoT).
- Extend `src/docagent/api/routes.py` with agent endpoints:
  - `POST /api/v1/tasks/submit`: Submit natural-language objective + documents.
  - `GET /api/v1/tasks/{task_id}/status`: Poll task progress and sanitized activity stream.
  - `GET /api/v1/tasks/{task_id}/deliverables`: Retrieve verified artifacts.
  - `POST /api/v1/tasks/{task_id}/approve`: Approve Level 3 actions.
  - `POST /api/v1/tasks/{task_id}/cancel`: Cancel in-flight task.
  - `POST /api/v1/sessions`: Create and manage multi-turn sessions.
- Execute full regression evaluation using Phase 2E benchmark datasets.

#### 3. Modules Affected
- `src/docagent/agent_core/session/` (new package)
- `src/docagent/agent_core/monitoring/` (new package)
- `src/docagent/api/routes.py`, `service.py`, `models.py`
- `src/docagent/memory/` (implement store contracts)

#### 4. Dependencies
- `src/docagent/agent_core/orchestrator/orchestrator.py`
- `src/docagent/persistence/sqlite_repository.py`
- `src/docagent/evaluation/evaluation_runner.py`

#### 5. Expected Tests
- `tests/unit/test_session_store.py`:
  - Multi-turn task continuity: session maintains document bindings across separate tasks.
  - Memory isolation: working memory cleared after task; curated memory remains untouched without explicit curation.
  - Token budget enforcement: session context selector bounds prompt to $\le 8,192$ tokens.
- `tests/unit/test_task_api_routes.py` (FastAPI TestClient):
  - Submit task, poll status, approve checkpoint, download deliverables.
  - Verify activity stream contains 0 model reasoning/CoT tokens.
  - Error response sanitization: verify 400/403/404 responses omit internal stack traces.
- `tests/integration/test_phase2f_full_benchmark.py`:
  - Run full benchmark suite across diverse documents (digital, scanned, multi-page financial).
  - Compare accuracy metrics against Phase 2E baseline.

#### 6. Measurable Acceptance Criteria
- All 6 new/modified API endpoints verified with `TestClient`.
- Full project regression test suite passes with 0 failures ($\ge 550$ tests).
- Overall test coverage across Phase 2F packages $\ge 90\%$.
- All quality gates (Ruff format, Ruff check, Mypy strict, Phase 0 verification, Graphify update) pass cleanly.

#### 7. Resource Constraints & Limits
- Peak memory under full pipeline + local LLM evaluation $\le 4.5\text{ GB}$ (well within 16GB limit).
- Model concurrency strictly limited to 1 concurrent inference.

#### 8. Risks & Mitigations
- *Risk:* Model reasoning tokens leaking into user-facing API responses.
- *Mitigation:* `ExecutionMonitor` applies strict regex and schema filtering on all emitted event payloads.

#### 9. Out-of-Scope
- Frontend React/HTML user interface code (Phase 3).

---

## 3. Risk Assessment & Architectural Guardrails Matrix

| Risk Category | Specific Risk | Severity | Architectural Mitigation & Defense |
|---|---|---|---|
| **Resource Exhaustion** | Heavy model inference concurrent with OCR/parsing on 16GB unified memory causing system OOM crash. | **High** | `ModelResourceManager` enforces `max_concurrent_inferences=1`. Model inference and heavy OCR are serialized; subprocess memory capped at 512MB. |
| **Hallucination** | Agent reporting fabricated financial figures or false compliance conclusions. | **High** | Mandatory provenance tags (`EXTRACTED`, `CALCULATED`, `INFERRED`). All numerical claims must have source bounding-box citations and formula audit trails. `UNVERIFIED` claims are explicitly flagged. |
| **Autonomous Drift** | Agent entering infinite planning/replanning loops or executing unauthorized mutations. | **Critical** | Hard replanning limits (max 2). Fixed state transition state machine (ADR-0016). Autonomy Level 3 requires explicit human approval via `/tasks/{id}/approve`. |
| **Security Leakage** | Exposing proprietary prompts, internal paths, or model reasoning tokens through API. | **Medium** | `ExecutionMonitor` provides filtered, sanitized summaries. FastAPI HTTPException handlers sanitize all error details. |
| **Context Poisoning** | Storing raw confidential document text or unverified findings into long-term curated memory. | **High** | Strict three-store memory separation (ADR-0006). Curated memory promotion requires explicit administrator sign-off. |
| **Code Regression** | Disrupting previously accepted Phase 2A–2E pipeline and tool behavior. | **High** | Zero refactoring of existing pipeline or extraction code. `PipelineStepAdapter` consumes existing pipeline engines as black-box components without modification. |

---

## 4. Architectural Boundaries Checklist

During all subsequent Phase 2F sub-milestones, the following boundaries **must remain unbroken**:
- [x] **No Arbitrary Shell Calls:** Subprocess execution mediated strictly by `SubprocessRunner` with whitelisted Python entrypoints (ADR-0012).
- [x] **No Mandatory Cloud APIs:** Local Ollama, MLX, and deterministic fallback engines functional offline.
- [x] **No Automatic Model Downloads:** User controls model assets via local system tools.
- [x] **No Microservices or Heavy Infrastructure:** Single modular monolith with SQLite WAL persistence.
- [x] **No Dynamic Python Code Execution in Skills:** SkillEngine executes declarative steps referencing CapabilityCatalog.
- [x] **No Frontend Code in Backend Milestones:** Deliverables limited to API contracts and wireframe specifications.
- [x] **Strict Autonomy Definitions:** Level 1 (Autonomous analysis), Level 2 (Controlled workspace operations), Level 3 (Consequential/external actions).
- [x] **Git Lineage Discipline:** Feature branch `feature/phase-2f-agent-intelligence` based strictly on verified baseline commit `ff03146`.
