# DocAgent — Phase 3A: Objective-Driven Autonomous Document Intelligence
## Implementation Plan & Architectural Blueprint

**Milestone:** Phase 3A: Objective-Driven Autonomous Document Intelligence  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** PROPOSED & READY FOR IMPLEMENTATION  
**Target Baseline:** `d02abcd` (`feature/phase-2f-end-to-end-application`)  

---

## 1. Executive Summary & Architectural Posture

Phase 3A elevates DocAgent from an interactive inspection workspace into a fully autonomous, objective-driven document intelligence agent. 

A user can upload one or more documents and provide a natural-language goal—such as:
> *"Analyse the financial performance of the company for FY2025–26. Extract key financial metrics, calculate relevant financial ratios, identify material changes and risks, and prepare a structured report with page-level source references."*

DocAgent must interpret the objective, discover the required capabilities and declarative skills, synthesize a bounded DAG execution plan, execute the pipeline steps with strict governance, deterministically compute metrics with verifiable provenance, validate evidence grounding, and deliver a comprehensive analytical report.

### Non-Negotiable Invariants
1. **Zero Duplicate Orchestrators:** Agent Core remains the single authority over task planning and execution.
2. **Zero Duplicate Skill/Pipeline Engines:** Declarative skills execute strictly through `SkillEngine`; document pipelines execute strictly through `PipelineEngine`.
3. **Single Model Gateway Authority:** All LLM reasoning routes strictly through `ModelGateway`; no ad-hoc direct API or provider calls.
4. **Deterministic Calculation Grounding:** All mathematical calculations, financial ratios, and YoY deltas are computed deterministically by verified code with mathematical provenance (formula, input values, units, periods, table cell citations). LLMs are never used as calculators or substitutes for source extraction.
5. **Epistemic Provenance Integrity:** Every fact and metric is tagged with provenance: `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, or `UNVERIFIED`.
6. **Governance & Autonomy Bounds:** Autonomy Level 3 remains strictly disabled (`Level 2 Supervised Autonomy` enforced). Bounded loop limits (max 25 iterations, 300s timeout, 60s step timeout, max 3 consecutive failures) are unconditionally enforced.

---

## 2. Mandatory Architectural Reuse Matrix

| Subsystem | Existing Canonical Module | Architectural Responsibility | Strict Constraint |
| :--- | :--- | :--- | :--- |
| **Agent Aggregate & State** | `src/docagent/agent_core/domain.py` | `Task`, `TaskObjective`, `TaskPlan`, `PlanStep`, `TaskResult`, `TaskCheckpoint` | Do NOT create duplicate task models. |
| **Task Lifecycle & Events**| `src/docagent/agent_core/task_manager/manager.py` | Task creation, status updates, progress tracking, checkpointing | Single task lifecycle authority. |
| **Bounded Execution Loop** | `src/docagent/agent_core/runtime/runtime.py` | `AgentRuntime`, `RuntimeLimits`, iteration bounds, deadlock detection | Single execution loop authority. |
| **Plan DAG Validation** | `src/docagent/agent_core/planning/planner.py` | `Planner` ABC, `PlanValidator` (Kahn's topological sort, cycle detection) | Single DAG validation contract. |
| **Capability Discovery** | `src/docagent/capabilities/catalog.py` | `CapabilityCatalog` (37 registered tools/pipelines/recipes/models), `ProgressiveDiscoveryEngine` | Central capability registry. |
| **Declarative Skills** | `src/docagent/skills/engine.py`, `registry.py` | `SkillEngine`, `SkillRegistry`, YAML declarative skill execution | Single declarative skill engine. |
| **Document Processing** | `src/docagent/document_intelligence/` | `PipelineFactory`, `PipelineEngine`, `DocumentRepository`, `CanonicalDocumentObject` | Canonical document format and pipelines. |
| **Governance & Policy** | `src/docagent/agent_governance/`, `permissions/` | `PolicyEngine`, `PermissionBroker`, `Constitution`, `AutonomyLevel` | All tool/pipeline calls must be mediated. |
| **Model Invocations** | `src/docagent/models/` | `ModelGateway`, `ModelRouter`, `ResourceManager` | Single model invocation gateway. |
| **Reporting & Export** | `src/docagent/reporting/` | `ReportEngine`, `TemplateManager`, report schemas | Grounded report generation. |
| **Durable Storage** | `src/docagent/persistence/` | `SQLiteTaskRepository` (WAL mode enabled), FTS5 full-text index | No secondary vector/document databases. |
| **Application Layer** | `src/docagent/api/service.py`, `routes.py` | `PipelineAPIService`, FastAPI endpoints | Thin adapter to Agent Core. |
| **Workstation UI** | `frontend/src/` | React 18, Tailwind CSS, 3-pane responsive workstation | Extended to present plans & deliverables. |

---

## 3. Genuine Architectural Gaps

While foundational infrastructure is fully operational, five genuine gaps prevent autonomous objective-driven execution:

1. **Objective Interpretation Gap:**  
   `TaskObjective` currently only stores unstructured strings (`description`, `deliverable_format`). There is no structured interpreter that decomposes natural language objectives into typed intent, required extractions, required calculations, analysis needs, constraints, and missing information.
2. **Autonomous Capability-Aware Planner Gap:**  
   `AgentRuntime` currently relies on `DeterministicPlanner`, which generates static hardcoded steps (`validate_input`, `transform`, `produce_output`). It does not query `CapabilityCatalog` or `SkillRegistry` dynamically to generate real DAG plans matching the interpreted objective.
3. **Unified Step Execution Dispatcher Gap:**  
   `GovernedStepExecutor` only dispatches tool calls. It cannot execute a plan step that dispatches a **Skill** (`SkillEngine`), a **Pipeline** (`PipelineEngine`), a **Deterministic Calculation**, or an **Analytical Report Synthesis**.
4. **Deterministic Calculation & Financial Ratio Engine Gap:**  
   There is currently no registered document tool in `CapabilityCatalog` that calculates financial ratios, margins, and YoY movements with mathematical provenance and page/cell citations from CDO tables.
5. **Workstation Autonomous Task Interaction Gap:**  
   The frontend allows submitting a task via API, but the UI does not visualize the plan DAG, execution progress, intermediate results, or generated analytical deliverable.

---

## 4. Proposed Changes to Existing Modules

### 4.1 `src/docagent/agent_core/domain.py`
- Extend `TaskObjective` with an optional `interpreted: InterpretedObjective | None = None` field.
- Add structured domain model:
  ```python
  class InterpretedObjective(BaseModel):
      task_type: str  # 'financial_analysis', 'contract_review', 'extraction_summary', 'comparative_analysis'
      primary_goal: str
      document_ids: list[str] = Field(default_factory=list)
      required_metrics: list[str] = Field(default_factory=list)
      required_calculations: list[str] = Field(default_factory=list)
      required_analyses: list[str] = Field(default_factory=list)
      constraints: list[str] = Field(default_factory=list)
      deliverable_format: str = "json"
      missing_information: list[str] = Field(default_factory=list)
      ambiguities: list[str] = Field(default_factory=list)
      epistemic_notes: dict[str, Any] = Field(default_factory=dict)
  ```
- Extend `TaskResult` to support structured provenance maps:
  ```python
  provenance: dict[str, str] = Field(default_factory=dict) # metric -> EXTRACTED | CALCULATED | INFERRED
  deliverable_path: str | None = None
  report_summary: dict[str, Any] | None = None
  ```

### 4.2 `src/docagent/agent_core/planning/planner.py`
- Add `AutonomousObjectivePlanner(Planner)`:
  - Takes `CapabilityCatalog`, `SkillRegistry`, and `ObjectiveInterpreter`.
  - Interprets the task objective.
  - Searches `SkillRegistry` for matching high-level skills (e.g. `financial_performance_analysis`).
  - If a skill matches, builds a plan composing skill execution, metric calculation, and report validation.
  - If no pre-packaged skill matches, queries `CapabilityCatalog` via `ProgressiveDiscoveryEngine` to assemble a composite DAG of document extraction, metric calculation, and report synthesis tools.
  - Validates DAG using `PlanValidator.validate_or_raise`.

### 4.3 `src/docagent/agent_core/execution_loop/executor.py`
- Extend `GovernedStepExecutor` to become a `UnifiedGovernedStepExecutor`:
  - Maintains `PermissionBroker` mediation across all operations.
  - Handles operations:
    - `execute_skill`: Dispatches to `SkillEngine.execute_skill` with input parameter mapping.
    - `execute_pipeline`: Dispatches to `PipelineEngine` via `PipelineFactory`.
    - `calculate_financial_ratios`: Dispatches to deterministic financial calculation tool.
    - `generate_analytical_report`: Dispatches to `ReportEngine`.
    - `invoke_tool`: Standard `ToolExecutionEngine` dispatch.
    - `validate_deliverable`: Checks deliverable existence, schema compliance, and citation coverage.

### 4.4 `src/docagent/api/service.py` & `models.py`
- Wire `CapabilityCatalog`, `SkillRegistry`, `SkillEngine`, and `AutonomousObjectivePlanner` into `PipelineAPIService`.
- Add task management methods:
  - `get_task_plan(task_id: str)`: Returns structured DAG steps and dependencies.
  - `get_task_deliverable(task_id: str)`: Returns structured deliverable JSON/Markdown with citations.
  - `cancel_task(task_id: str)`: Cancels active task execution.
- Update `chat_with_document`: When a user asks an analytical question that warrants an autonomous report, allow routing or linking to an autonomous task.

### 4.5 `src/docagent/skills/registry.py`
- Fix string formatting in error log: `logger.error("Failed to load skill from %s: %s", yf, e)`.
- Register the new declarative skill `financial_performance_analysis.yaml`.

---

## 5. New Modules (Strictly Justified)

### 5.1 `src/docagent/agent_core/planning/objective_interpreter.py`
- **Justification:** Centralizes natural-language intent decomposition, separating user instructions, inferred requirements, and missing info without model hallucinations.
- **Components:**
  - `ObjectiveInterpreter`: Pure deterministic keyword/rule parser for standard domain objectives with selective `ModelGateway` augmentation when complex unstructured queries are submitted.
  - Extracts target document types, financial metrics, calculation types, format requirements, and identifies missing data (e.g., peer benchmarks).

### 5.2 `src/docagent/document_intelligence/tools/financial_ratio_tool.py`
- **Justification:** Guarantees deterministic, reproducible financial calculations with mathematical provenance, directly satisfying Requirement 6 and 9.
- **Registered Tool:** `calculate_financial_ratios`
- **Capabilities:**
  - Extracts key line items from CDO Balance Sheet and Profit & Loss tables:
    - Revenue from Operations, Total Expenses, EBITDA, Net Profit for the Year.
    - Equity Share Capital, Other Equity, Total Equity, Borrowings, Total Liabilities.
  - Calculates deterministic metrics:
    - **Revenue Growth (% YoY):** $(Rev_{FY26} - Rev_{FY25}) / Rev_{FY25} \times 100$
    - **Net Profit Growth (% YoY):** $(PAT_{FY26} - PAT_{FY25}) / PAT_{FY25} \times 100$
    - **EBITDA Margin (%):** $EBITDA / Revenue \times 100$
    - **Net Profit Margin (%):** $PAT / Revenue \times 100$
    - **Return on Equity (ROE %):** $PAT / Total\ Equity \times 100$
    - **Debt to Equity Ratio:** $Borrowings / Total\ Equity$
  - Each metric records:
    - `provenance: "CALCULATED"`
    - `formula: str`
    - `inputs: dict[str, float]`
    - `unit: "Rs. in crore"` or `"percentage"`
    - `source_citations: list[dict]` (linking to exact table, row, column, and page number).

### 5.3 `skills_registry/financial_analysis/financial_performance_analysis.yaml`
- **Justification:** Declarative, reusable, versioned Phase 3A vertical slice skill registered in `SkillRegistry` and `CapabilityCatalog`.
- **Workflow:**
  1. `ingest`: Parse and validate target financial PDF into CDO.
  2. `extract_tables`: Extract structured tables and identify Balance Sheet / P&L.
  3. `calculate_ratios`: Execute `calculate_financial_ratios` on extracted CDO tables.
  4. `generate_report`: Assemble structured analytical financial report with citations.
  5. `validate_deliverable`: Verify evidence citations and calculation reproducibility.

---

## 6. API Changes

### Enhanced and New Endpoints in `src/docagent/api/routes.py`

```http
POST /api/v1/agent/task
Request Body:
{
  "objective_description": "Analyse the financial performance of the company for FY2025-26...",
  "document_ids": ["doc_0e13ec139c01cccf"],
  "deliverable_format": "json"
}
Response 201 Created:
{
  "task_id": "task_abc123",
  "status": "RUNNING",
  "objective": "...",
  "interpreted_objective": {
    "task_type": "financial_analysis",
    "primary_goal": "Financial performance analysis for FY2025-26",
    "required_metrics": ["Revenue", "EBITDA", "Net Profit", "ROE", "Debt-to-Equity"],
    "missing_information": ["Peer market benchmark data not available in source"]
  },
  "plan_summary": {
    "plan_id": "plan_xyz",
    "step_count": 5,
    "steps": ["Ingest Document", "Extract Financial Tables", "Calculate Financial Ratios", "Synthesize Analytical Report", "Validate Deliverable"]
  }
}
```

```http
GET /api/v1/agent/tasks/{task_id}
Response 200 OK:
{
  "task_id": "task_abc123",
  "status": "COMPLETED",
  "progress_percent": 100.0,
  "steps": [
    {"step_id": "s1", "name": "Ingest Document", "status": "COMPLETED", "duration_ms": 120},
    {"step_id": "s2", "name": "Extract Tables", "status": "COMPLETED", "duration_ms": 450},
    {"step_id": "s3", "name": "Calculate Financial Ratios", "status": "COMPLETED", "duration_ms": 85},
    {"step_id": "s4", "name": "Synthesize Analytical Report", "status": "COMPLETED", "duration_ms": 110},
    {"step_id": "s5", "name": "Validate Deliverable", "status": "COMPLETED", "duration_ms": 40}
  ],
  "result": {
    "deliverable_path": "data/artifacts/deliverables/financial_analysis_doc_0e13ec139c01cccf.json",
    "summary": "Financial performance analysis completed successfully with 100% evidence grounding."
  }
}
```

```http
GET /api/v1/agent/tasks/{task_id}/deliverable
Response 200 OK:
{
  "task_id": "task_abc123",
  "document_id": "doc_0e13ec139c01cccf",
  "executive_summary": "Jio Platforms Limited reported robust financial growth in FY 2025-26...",
  "key_financial_metrics": { ... },
  "financial_ratios": [
    {
      "ratio_name": "Revenue YoY Growth",
      "value": 36.22,
      "unit": "percent",
      "provenance": "CALCULATED",
      "formula": "(Revenue_FY26 - Revenue_FY25) / Revenue_FY25 * 100",
      "inputs": {"Revenue_FY26": 16167.0, "Revenue_FY25": 11868.0},
      "source_citations": [{"page_number": 16, "table_id": "tbl_note_16", "description": "Note 16 Revenue from Operations"}]
    }
  ],
  "risks_and_observations": [ ... ],
  "missing_information": ["External peer benchmarks not present in source report"]
}
```

---

## 7. Frontend Workstation Evolution

The desktop three-pane workstation is extended cleanly without cluttering the screen:

```
+-----------------------------------------------------------------------------------------+
| DocAgent Header: Document Switcher | Upload PDF | Active Modality | Run Autonomous Task |
+-------------------------------------------------------------+---------------------------+
| LEFT PANE (Resizable 20%-80%)                               | RIGHT PANE                |
| - Original PDF High-Resolution Render                       | [Tabs]:                   |
| - Interactive Zoom & Navigation                             | 1. Extracted Content      |
| - Highlight Bounding Boxes (Direction A & B)                |    - Structured Sections  |
| - Click-to-Resolve Elements                                 |    - Reconstructed Tables |
|                                                             |    - Raw Markdown / JSON  |
|                                                             | 2. Autonomous Task Lab    |
|                                                             |    - Objective Entry      |
|                                                             |    - Interpreted Breakdown|
|                                                             |    - Live DAG Step Tracker|
|                                                             |    - Verified Deliverable |
|                                                             |    - Download Report      |
+-------------------------------------------------------------+---------------------------+
| DRAGGABLE DIVIDER (Cursor: row-resize, Range: 140px - 520px)                            |
+-----------------------------------------------------------------------------------------+
| BOTTOM PANE: Document-Aware Chatbot & Task Companion                                    |
| - Contextual Q&A grounded in CDO                                                        |
| - One-click buttons to inspect citations or launch deep autonomous analysis             |
+-----------------------------------------------------------------------------------------+
```

### Key UI Features
1. **Right Pane Tabbed View:** Seamlessly toggle between "Extracted Content" and "Autonomous Tasks".
2. **Interactive Plan Tracker:** Visual DAG step indicators (Pending $\rightarrow$ Running with spinner $\rightarrow$ Completed checkmark $\rightarrow$ Duration).
3. **Evidence-Linked Deliverable Viewer:** Deliverable metrics display interactive citation pills; clicking a citation immediately navigates the Left Pane to the exact page and highlights the source table cell!
4. **Export Buttons:** One-click download of the verified deliverable as JSON or Markdown.

---

## 8. Data & Persistence Changes

- **Task Database:** SQLite database (`data/database/docagent.db`) via `SQLiteTaskRepository` and `EventRecorder`.
  - Checkpoints, steps, and plans persist automatically using existing transactional tables (`tasks`, `task_plans`, `plan_steps`, `step_executions`, `task_checkpoints`, `task_events`).
  - No breaking schema migrations needed; existing JSON serialization handles `InterpretedObjective` and `provenance` metadata.
- **Deliverables Directory:** Durable artifact storage at `data/artifacts/deliverables/`.

---

## 9. Security, Governance & Resource Limits

1. **Constitutional Autonomy Enforced:**
   - Level 1: Fully supervised (manual confirmation).
   - Level 2: Supervised autonomous execution of registered skills and tools within workspace bounds.
   - Level 3: Prohibited and blocked.
2. **Permission Broker Gate:**
   - Every step execution verifies tool and path permissions via `PermissionBroker`.
   - Tool execution isolated via `SubprocessRunner` with strict timeout and environment sanitization.
3. **Execution Runtime Limits:**
   - `max_execution_steps: 25`
   - `task_timeout_seconds: 300.0`
   - `step_timeout_seconds: 60.0`
   - `consecutive_failures_before_pause: 3`
4. **Hardware & Resource Limits (Apple Silicon M5 / 16GB):**
   - Max 1 active concurrent local inference model.
   - Context window capped per external config; no unbounded prompts.
   - Zero automatic model downloads. Zero paid API dependencies.

---

## 10. Evaluation Strategy & Benchmark Ground Truth

### Authoritative Vertical Slice: Jio Platforms FY 2025–26 (51 Pages)

| Metric | Source Location | Ground Truth Value | Calculation Formula / Method | Verification Status |
| :--- | :--- | :---: | :--- | :---: |
| **Revenue from Operations (FY26)** | Note 16, Page 16 | **₹ 16,167 cr** | Extracted from Table | Verified |
| **Revenue from Operations (FY25)** | Note 16, Page 16 | **₹ 11,868 cr** | Extracted from Table | Verified |
| **Revenue Growth YoY (%)** | Note 16, Page 16 | **+36.22%** | `(16,167 - 11,868) / 11,868 * 100` | Calculated |
| **Total Expenses (FY26)** | Profit & Loss, Page 13 | **₹ 14,242 cr** | Extracted from Table | Verified |
| **Profit Before Tax (FY26)** | Profit & Loss, Page 13 | **₹ 1,986 cr** | Extracted from Table | Verified |
| **Profit for the Year / PAT (FY26)** | Profit & Loss, Page 13 | **₹ 1,467 cr** | Extracted from Table | Verified |
| **Profit for the Year / PAT (FY25)** | Profit & Loss, Page 13 | **₹ 1,180 cr** | Extracted from Table | Verified |
| **PAT Growth YoY (%)** | Profit & Loss, Page 13 | **+24.32%** | `(1,467 - 1,180) / 1,180 * 100` | Calculated |
| **Net Profit Margin (%)** | P&L / Derived | **9.07%** | `1,467 / 16,167 * 100` | Calculated |
| **Total Equity (FY26)** | Balance Sheet, Page 12 | **₹ 1,98,318 cr** | Share Capital + Other Equity | Verified |
| **Borrowings / Debt (FY26)** | Balance Sheet, Page 12 | **₹ 0.00 cr** | Nil external long-term debt | Verified |
| **Debt to Equity Ratio** | Balance Sheet / Derived | **0.00** | Debt-free balance sheet | Calculated |
| **Missing Peer Benchmarks** | Full Document | **NOT FOUND** | Explicitly flagged as missing | Verified |

### Repeatable Test Suite
Create `tests/evaluation/test_phase3a_financial_analysis_evaluation.py` covering:
1. `test_objective_interpretation`: Objective string correctly parsed into typed fields.
2. `test_capability_discovery_and_selection`: Correct skills and tools selected from catalog.
3. `test_deterministic_financial_calculations`: Metric values match ground truth within $\pm 0.01\%$.
4. `test_mathematical_provenance_and_citations`: Every metric has formula, inputs, units, and page citations.
5. `test_missing_information_reporting`: Unstated peer benchmarks explicitly flagged as unavailable.
6. `test_runtime_bounded_limits_and_checkpoints`: All steps checkpointed; timeout bounds respected.

---

## 11. Implementation Sequence & Acceptance Criteria

```mermaid
flowchart TD
    S1[Stage 1: Core Domain & Objective Interpreter] --> S2[Stage 2: Deterministic Financial Ratio Tool]
    S2 --> S3[Stage 3: Autonomous Planner & Unified Step Executor]
    S3 --> S4[Stage 4: Declarative Skill & Capability Catalog Binding]
    S4 --> S5[Stage 5: API Extensions & Service Integration]
    S5 --> S6[Stage 6: Frontend Three-Pane Task Lab & Deliverable Viewer]
    S6 --> S7[Stage 7: Comprehensive Evaluation & Graphify Sync]
```

### Stage 1: Core Domain & Objective Interpreter
- Implement `InterpretedObjective` in `domain.py`.
- Implement `ObjectiveInterpreter` in `src/docagent/agent_core/planning/objective_interpreter.py`.
- Unit tests: verify intent classification, document extraction requirements, and missing info flags.
- **Acceptance:** 100% type check, 0 errors.

### Stage 2: Deterministic Financial Ratio Calculation Tool
- Implement `calculate_financial_ratios` in `src/docagent/document_intelligence/tools/financial_ratio_tool.py`.
- Register tool in `ToolRegistry` and `CapabilityCatalog`.
- Unit tests: verify calculation against Jio Platforms ground truth.
- **Acceptance:** Matches exact numbers (₹16,167 cr, +36.22% growth, 9.07% margin, 0.00 debt-to-equity).

### Stage 3: Autonomous Planner & Unified Step Executor
- Implement `AutonomousObjectivePlanner` in `src/docagent/agent_core/planning/planner.py`.
- Implement `UnifiedGovernedStepExecutor` in `src/docagent/agent_core/execution_loop/executor.py` mediating skill and tool invocations.
- Integration tests: verify end-to-end DAG creation, cycle detection, and step execution.
- **Acceptance:** Kahn cycle check passes; execution progresses through all steps.

### Stage 4: Declarative Skill & Capability Catalog Binding
- Create `skills_registry/financial_analysis/financial_performance_analysis.yaml`.
- Register skill in `SkillRegistry` and expose through `CapabilityCatalog`.
- Test skill dry-run and execution via `SkillEngine`.
- **Acceptance:** `reg.get_skill("financial_performance_analysis")` validates cleanly.

### Stage 5: API Extensions & Service Integration
- Extend `PipelineAPIService` with autonomous task methods (`get_task_plan`, `get_task_deliverable`).
- Mount routes in `routes.py`: `POST /agent/task`, `GET /agent/tasks/{id}`, `GET /agent/tasks/{id}/deliverable`.
- Endpoint tests via `TestClient`.
- **Acceptance:** End-to-end task submission returns HTTP 201; polling completes with full deliverable.

### Stage 6: Frontend Three-Pane Task Lab & Deliverable Viewer
- Extend `frontend/src/App.tsx` and create `frontend/src/components/TaskLab.tsx`.
- Enable entering objectives, viewing DAG step progression, and inspecting verified deliverables with clickable citations.
- Typecheck (`tsc --noEmit`), build Vite production bundle, copy to `static/`.
- **Acceptance:** Build succeeds; zero console errors; clickable citations highlight PDF viewer.

### Stage 7: Comprehensive Evaluation, Regression & Graphify Sync
- Run dedicated evaluation suite: `tests/evaluation/test_phase3a_financial_analysis_evaluation.py`.
- Run full pytest regression suite (target: $\ge 740$ passed).
- Run Phase 0 verification, Ruff check, Ruff format, and strict Mypy.
- Execute `graphify update .` to keep knowledge graph synchronized.
- **Acceptance:** Zero regressions, 100% pass rate, Graphify synchronized with final commit.
