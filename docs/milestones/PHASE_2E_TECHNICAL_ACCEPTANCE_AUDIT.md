# DocAgent — Phase 2E Independent Technical Acceptance Audit Report

**Document Intelligence Pipelines, Task Recipes, Evaluation Harness, Benchmark Suite, Observability and API Integration**

- **Audit Date:** 2026-11-02
- **Audit Lineage / Baseline Commit:** `33af4d4` (`feat(phase-2e): implement document intelligence pipelines, task recipes, evaluation harness and benchmark suite`)
- **Parent Commit (Accepted Phase 2D Remediation):** `dd158a1`
- **Audit Branch:** `audit/phase-2e-acceptance`
- **Auditor:** Independent Principal Software Architect, Senior Python Engineer, Document AI Engineer, Application Security Auditor and Evaluation Systems Engineer
- **Audit Verdict:** **NOT ACCEPTED (REMEDIATION REQUIRED)**
- **Phase 2F Authorization:** **WITHHELD / NOT AUTHORISED**

---

## 1. Audit Executive Summary & Final Verdict

This audit independently evaluates the Phase 2E implementation of **DocAgent**, covering:
1. Document Intelligence Pipeline Execution Engine, Topological DAG Validator, and Stage Registry.
2. Declarative Task Recipes and Objective Discovery Registry.
3. Independent Document Intelligence Evaluation Harness, Ground Truth Models, Scorer Suite, and Metric Formulations.
4. Benchmark Suite, Throughput Profiler, and macOS/Linux Resource Measurement.
5. Observability Catalog Extensions and Structured Telemetry Recording.
6. Backend API Models, REST Route Handlers, and Two-Pane Workspace View Integration.

### Summary of Findings
While the architectural design is ambitious and contains strong foundation code (topological Kahn DAG validation, Pydantic schemas, and modular scorers), deep independent runtime probing and verification revealed **critical systemic defects** that prevent production operation and acceptance:

1. **API Service Subprocess Runner Deficiency (Finding 2E-01 - High):**
   `PipelineAPIService` instantiates `self.tool_engine = tool_engine or ToolExecutionEngine(self.tool_registry)` without supplying an active `SubprocessRunner`. Because all Document Intelligence tools are marked `ToolExecutionMode.SUBPROCESS_ISOLATED` per ADR-0017 and ADR-0021, every pipeline executed through the API service layer or FastAPI routes immediately raises `IsolationRequirementError` at Stage 1 (`ingest`) and aborts with status `FAILED`. The existing unit test masked this failure by asserting `status in ["COMPLETED", "FAILED"]`.

2. **Misconfigured Tool Identifiers in Pipeline Definitions (Finding 2E-02 - High):**
   In `config/pipelines/scanned_document_pipeline.yaml` and `config/pipelines/pdf_extraction_pipeline.yaml`, stage `cdo` references `tool_id: "build_cdo"`, but the tool registered in `ToolRegistry` is `construct_canonical_document`. In addition, `scanned_document_pipeline.yaml` stage `validate` references `tool_id: "validate_cdo"` instead of `validate_canonical_document`. Consequently, executing either pipeline results in immediate runtime failure with `ToolNotFoundError: Tool 'build_cdo' not found in registry`.

3. **Silent Persistence Checkpoint Failures & Absence of Crash Resumption (Finding 2E-04 - High):**
   - In `DocumentIntelligencePipeline._checkpoint_stage`, when `context.task_id` is `None`, it passes `task_id=""` to `document_jobs.task_id`. Because SQLite enforces foreign keys (`REFERENCES tasks(task_id)`), inserting an empty string violates the foreign key constraint. The resulting `sqlite3.IntegrityError` is swallowed into a warning log (`Failed to checkpoint stage 'ingest' to repository: FOREIGN KEY constraint failed`), silently discarding all checkpoints.
   - Even when foreign keys are satisfied, `_checkpoint_stage` hardcodes `result_json=""` (empty string), saving zero intermediate state or outputs.
   - Neither `DocumentIntelligencePipeline` nor `PipelineAPIService` provides any mechanism to restore context or resume pipeline execution from prior checkpoints after a process crash. Server restart completely purges `PipelineAPIService` execution history (`KeyError`).

4. **TableExtractionScorer CDO Tabular Reconstruction Failure (Finding 2E-05 - High):**
   In `TableExtractionScorer._extract_tables`, when candidate input is a `CanonicalDocumentObject` whose tables contain `cells` (as defined in `CDOTable`), the method returns `{"headers": headers, "rows": []}`. Because `rows` is empty, `calculate_table_cell_accuracy` compares ground truth against empty rows and evaluates to `0.00%` cell accuracy for every valid CDO.

5. **EvidenceIntegrityScorer Incompatibility with CDO (Finding 2E-06 - Medium):**
   `EvidenceIntegrityScorer` only searches for top-level `candidate.citations` or `candidate.evidence_refs`. In `CanonicalDocumentObject`, citations are embedded within entities, tables, and extracted values. Passing a CDO to `EvidenceIntegrityScorer` extracts 0 references and yields a score of `0.0`.

6. **Mathematical Flaws in Evaluation Metrics (Finding 2E-07 - Medium):**
   - `calculate_table_cell_accuracy`: The formula `matched / total_ref_cells` ignores spurious/hallucinated rows produced by candidate extractions beyond the ground truth row count. A model producing 10 hallucinated rows achieves 100% cell accuracy.
   - `calculate_structured_value_accuracy`: Matching by raw text uses bidirectional substring containment (`r_raw in h_raw or h_raw in r_raw`). A short 2-character string such as `"in"` matches `"Audit Horizons Limited Financial Statement"`, incorrectly awarding 100% precision and recall.

7. **FastAPI Route Handlers Uninvoked & Error Leakage (Finding 2E-08 - Medium):**
   FastAPI is not installed in the standard environment (`ImportError` caught, returning standalone service). Route decorators were mocked in unit tests without invoking the handler functions, leaving lines 50–93 of `routes.py` untested (55% module coverage). Route handlers also disclose raw internal exception strings via `HTTPException(detail=str(e))`.

8. **Linter and Formatting Regressions (Finding 2E-09 - Medium):**
   Implementation commit `33af4d4` introduced 5 linter violations and 1 formatting violation in `tests/`, violating strict repository zero-warning quality gates.

9. **Sub-threshold Phase 2E Code Coverage (Finding 2E-10 - Medium):**
   Overall test coverage for Phase 2E modules was **88%**, below the mandatory $\ge 90\%$ acceptance threshold.

10. **Synthetic Non-Representative Evaluation Dataset (Finding 2E-11 - Low):**
    `tests/evaluation/datasets/dataset_financial_filings.json` references only two single-sentence `.txt` files. There are zero real PDFs, zero scanned image documents, and zero multi-page table filings.

### Acceptance Verdict
- **Audit Verdict:** **NOT ACCEPTED (REMEDIATION REQUIRED)**
- **Phase 2F Authorization:** **WITHHELD / NOT AUTHORISED**
  Phase 2F may NOT proceed until all findings in the Findings Register are fully remediated on a dedicated remediation branch and verified by an independent re-audit.

---

## 2. Git Baseline, Branch Discipline & Verified Ancestry

### Baseline Verification
The audit was initialized strictly from the Phase 2E implementation commit on branch `feature/phase-2e-document-pipelines-evaluation`:

```bash
$ git checkout -b audit/phase-2e-acceptance 33af4d4
Switched to a new branch 'audit/phase-2e-acceptance'

$ git log -n 5 --oneline --graph
* 33af4d4 (HEAD -> audit/phase-2e-acceptance, feature/phase-2e-document-pipelines-evaluation) feat(phase-2e): implement document intelligence pipelines, task recipes, evaluation harness and benchmark suite
* dd158a1 (fix/phase-2d-acceptance-remediation) fix(phase-2d): remediate acceptance audit findings 2D-M01 through 2D-L03
* bb1580b (feature/phase-2d-document-transformation-export) feat(phase-2d): implement document transformation, report generation and export engine
* 0618747 (audit/phase-2c-remediation-reaudit) docs(audit): add Phase 2C remediation independent technical re-audit report and verification suite
* 73f68a0 (fix/phase-2c-acceptance-remediation) fix(phase-2c): remediate acceptance audit findings 2C-H01 through 2C-L04
```

### Ancestry Confirmation
- Commit `33af4d4` directly inherits from parent `dd158a1` (the accepted Phase 2D remediation baseline).
- Working tree at audit initialization: clean (0 uncommitted modifications).
- Audit modifications are strictly isolated to:
  - `tests/unit/test_phase2e_audit_pipeline.py` (audit regression test suite)
  - `docs/milestones/PHASE_2E_TECHNICAL_ACCEPTANCE_AUDIT.md` (this report)
  - Graphify local cache updates (`graphify-out/`)
- Zero modifications have been made to production code in `src/`.

---

## 3. Graphify Architecture Analysis & Structural Overview

Graphify was executed to analyze architectural dependencies, god nodes, cross-module couplings, and structural cohesion.

### Graph Statistics
- **Total Nodes:** 5,171
- **Total Edges:** 13,058
- **Communities:** 235
- **AST Cache Hit Rate:** 99% (328/330 files cached)

### Subgraph Traversal: PipelineAPIService
```bash
$ .venv/bin/python -m graphify query "PipelineAPIService"
Graph: graphify-out/graph.json (5171 nodes) | Traversal: BFS depth=2 | Start: ['PipelineAPIService'] | 257 nodes found

Key Coupled Nodes:
- PipelineAPIService [src/docagent/api/service.py]
  ├── ToolRegistry [src/docagent/tools/registry.py]
  ├── ToolExecutionEngine [src/docagent/tools/executor.py]
  ├── PipelineFactory [src/docagent/document_intelligence/pipeline/pipeline_factory.py]
  ├── StageRegistry [src/docagent/document_intelligence/pipeline/stage_registry.py]
  ├── RecipeRegistry [src/docagent/document_intelligence/recipes/registry.py]
  ├── EvaluationRunner [src/docagent/evaluation/evaluation_runner.py]
  ├── BenchmarkRunner [src/docagent/evaluation/benchmark/runner.py]
  └── DocumentRepository [src/docagent/persistence/repository.py]
```

### Architectural Observations
1. **API Service Centrality:** `PipelineAPIService` serves as an integration hub tying together `PipelineFactory`, `StageExecutor`, `RecipeRegistry`, `BenchmarkRunner`, and `EvaluationRunner`. However, as revealed in Finding 2E-01, its instantiation coupling with `ToolExecutionEngine` failed to include `SubprocessRunner`.
2. **Dual Registry Mapping:** `StageRegistry` introduces parameter mapping between `PipelineContext` and underlying tools, acting as an adapter layer. However, coupling between `PipelineStageDefinition.tool_id` and `ToolRegistry.tool_id` was misaligned in two pipeline configuration files.

---

## 4. Pipeline Engine Architecture & DAG Validation (Dimension A)

### Directed Acyclic Graph (DAG) Validation
`PipelineValidator` implements Kahn's algorithm for topological sorting and cycle detection.
The auditor independently probed topological validation edge cases in `test_phase2e_audit_pipeline.py`:
- **Self-referencing cycle (`A -> A`):** Detected successfully (`Cycle detected in stage dependencies`).
- **Multi-node cycle (`A -> B -> C -> A`):** Detected successfully.
- **Non-existent dependency (`A -> ghost`):** Detected successfully.
- **Duplicate stage ID (`stage_x`, `stage_x`):** Detected successfully.

### Architectural Vulnerability in PipelineValidator (Finding 2E-03)
In `PipelineValidator.validate` (lines 80–86):
```python
if self.tool_registry:
    for s in pipeline_def.stages:
        meta = self.tool_registry.get_metadata(s.tool_id)
        if not meta:
            warnings.append(
                f"Stage '{s.stage_id}' references tool '{s.tool_id}' not found in registry"
            )
```
Referencing a non-existent `tool_id` is recorded merely as a **warning**, not an error. As a result:
- `PipelineFactory.load_from_directory` loaded `scanned_document_pipeline.yaml` and `pdf_extraction_pipeline.yaml` without raising `PipelineValidationError`.
- The failure was deferred until actual stage execution, where `ToolExecutionEngine` raised an unhandled `ToolExecutionError`.

### Stage Execution & Timeout Enforcement
`StageExecutor` enforces deadlines via `deadline = time.monotonic() + stage.timeout_seconds`.
- When deadline is exceeded, `StageTimeoutError` is correctly raised and captured by `pipeline.py`.
- Cooperative cancellation via `context.request_cancellation()` halts execution cleanly prior to the next stage, setting pipeline status to `CANCELLED`.
- Condition evaluation via `stage_def.condition.evaluate(snapshot)` correctly skips unneeded stages and emits `STAGE_SKIPPED` observability events.

---

## 5. Persistence, State Checkpointing & Process Recovery (Dimension B)

### Checkpoint Persistence Analysis (Finding 2E-04)
ADR-0009 and the milestone design require pipeline stages to checkpoint state to the SQLite repository for crash safety and auditable execution history.

Inspection of `DocumentIntelligencePipeline._checkpoint_stage` (lines 248–271):
```python
def _checkpoint_stage(
    self, stage_id: str, stage_exec: StageExecution, context: PipelineContext
) -> None:
    try:
        doc_id = str(context.get("document_id", ""))
        job_record = DocumentJobRecord(
            job_id=f"job_{context.execution_id}_{stage_id}",
            document_id=doc_id,
            task_id=context.task_id or "",
            stage=stage_id,
            status=stage_exec.status.value,
            started_at=stage_exec.start_time.isoformat() if stage_exec.start_time else "",
            completed_at=stage_exec.end_time.isoformat() if stage_exec.end_time else "",
            error_json=stage_exec.error_message or "",
            retry_count=stage_exec.retry_count,
            config_version=self.definition.version,
            result_json="",
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
        self.repository.save_document_job(job_record)
    except Exception as e:
        logger.warning("Failed to checkpoint stage '%s' to repository: %s", stage_id, e)
```

### Critical Deficiencies Identified:
1. **Foreign Key Violation on Empty Task ID:**
   When `context.task_id` is `None`, `context.task_id or ""` evaluates to `""`. SQLite enforces `task_id TEXT REFERENCES tasks(task_id)`. Because `""` is not a valid task ID in table `tasks`, SQLite aborts with `FOREIGN KEY constraint failed`. The error is caught by `except Exception` and logged as a warning, meaning **checkpoints are silently never written**.
2. **Discarded Execution Data (`result_json=""`):**
   `result_json` is hardcoded to `""` (empty string). None of the stage outputs, intermediate tokens, bounding boxes, or CDO references are preserved.
3. **Absence of Pipeline Resumption Logic:**
   In `DocumentIntelligencePipeline.execute`, `completed_stage_ids = set()` is initialized to empty. There is zero logic to query `self.repository.get_document_jobs(document_id)` and resume a pipeline from its last successful checkpoint.
4. **Volatile Service State:**
   `PipelineAPIService._execution_history` and `_active_contexts` reside entirely in Python heap memory. If the server restarts, querying `get_execution_status(execution_id)` immediately raises `KeyError`.

---

## 6. Task Recipes & Intent Routing (Dimension C)

### Recipe Inventory & Validation
All 8 YAML recipes in `config/recipes/` were loaded and verified:
1. `extract_document_text.yaml` (intent: `extract_text`)
2. `extract_tables_and_values.yaml` (intent: `extract_tables`)
3. `identify_type_and_sections.yaml` (intent: `identify_sections`)
4. `summarise_document.yaml` (intent: `summarize`)
5. `generate_analytical_report.yaml` (intent: `analytical_report`)
6. `generate_extraction_report.yaml` (intent: `extraction_report`)
7. `compare_documents_structurally.yaml` (intent: `compare_documents`)
8. `export_structured_findings.yaml` (intent: `export_findings`)

### Findings & Limitations
- **Exact Lowercase Matching Only:** `RecipeRegistry.find_by_intent` executes `r.user_intent.lower() == normalized`. Phrasing such as `"please extract text"` or `"summarize document"` returns empty results. There is no fuzzy matching or NLP intent parsing.
- **Parameter Override Safety:** In `PipelineAPIService.submit_pipeline_execution`, user-supplied parameters correctly take precedence over `recipe.default_parameters`.
- **Workspace Path Confinement:** Input paths provided via recipes or API requests are checked against `validate_workspace_path`. Attempting to pass `/etc/passwd` correctly triggers `PermissionError`.

---

## 7. Evaluation Harness, Metric Correctness & Scorer Evaluation (Dimension D)

### Scorer Breakdown & CDO Defects (Findings 2E-05, 2E-06)
1. **`TableExtractionScorer` Failure on CDO (Finding 2E-05):**
   `CDOTable` contains a flat list of `cells: list[TableCell]`. Lines 238–242 of `scorers.py`:
   ```python
   elif hasattr(t, "cells"):
       headers = getattr(t, "headers", [])
       res.append({"headers": headers, "rows": []})
   ```
   The scorer appends `rows: []`. When `calculate_table_cell_accuracy` compares ground truth against empty candidate rows, it calculates `0 / total_ref_cells = 0.0`. Evaluating an end-to-end pipeline that outputs a valid CDO with tables produces **0.00% cell accuracy**.
2. **`EvidenceIntegrityScorer` Failure on CDO (Finding 2E-06):**
   `EvidenceIntegrityScorer` inspects `candidate.citations` and `candidate.evidence_refs`. In `CanonicalDocumentObject`, citations are embedded inside components (`table.evidence_ref`, `value.evidence_ref`, `entity.evidence_ref`). Because top-level attributes do not exist, the scorer finds 0 citations and awards a score of `0.0`.

### Mathematical Metric Vulnerabilities (Finding 2E-07)
The auditor probed metric edge cases in `test_phase2e_audit_pipeline.py`:
1. **Table Cell Accuracy with Hallucinated Rows:**
   ```python
   ref = [["Revenue", "1000"], ["Profit", "200"]]
   hyp = [["Revenue", "1000"], ["Profit", "200"]] + [["SPURIOUS", "HALLUCINATED"] for _ in range(10)]
   assert calculate_table_cell_accuracy(ref, hyp) == 1.0  # PASSES!
   ```
   The metric evaluates cell *recall*, completely ignoring extra spurious cells.
2. **Structured Value Substring False Positives:**
   ```python
   ref = [{"raw_text": "in", "normalized_value": None}]
   hyp = [{"raw_text": "Audit Horizons Limited Financial Statement", "normalized_value": None}]
   prec, rec, f1 = calculate_structured_value_accuracy(ref, hyp)
   assert prec == 1.0 and rec == 1.0  # PASSES!
   ```
   Bidirectional substring inclusion (`"in"` in `"financial"`) produces false 1.0 precision and recall.

---

## 8. Benchmark Suite, Resource Profiling & macOS ru_maxrss Verification (Dimension E)

### Memory Profiling (`ru_maxrss`)
In `src/docagent/evaluation/benchmark/runner.py`:
```python
def get_current_rss_mb() -> float:
    rusage = resource.getrusage(resource.RUSAGE_SELF)
    raw = rusage.ru_maxrss
    if platform.system() == "Darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0
```
- **macOS (Darwin):** `getrusage.ru_maxrss` returns bytes. Dividing by $1024 \times 1024$ correctly yields megabytes. On this test host (Apple Silicon M-series, macOS Darwin), `get_current_rss_mb()` returned values between 40 MB and 85 MB, confirming mathematical accuracy.
- **Linux:** `getrusage.ru_maxrss` returns kilobytes. Dividing by $1024$ yields megabytes.

### Statistical Percentiles (`compute_latency_distribution`)
- Tested on empty lists (`sample_count=0`, zeroed percentiles).
- Tested on single-sample lists (`median == p90 == p99 == sample`).
- Tested on multi-sample latency distributions. Percentile calculations round indices accurately.

---

## 9. REST API Operability, FastAPI Integration & Security Controls (Dimension F)

### API Service Default Engine Vulnerability (Finding 2E-01)
In `src/docagent/api/service.py`:
```python
def __init__(
    self,
    tool_registry: ToolRegistry | None = None,
    tool_engine: ToolExecutionEngine | None = None,
    ...
) -> None:
    self.tool_registry = tool_registry or register_all_document_tools()
    self.tool_engine = tool_engine or ToolExecutionEngine(self.tool_registry)
```
- `ToolExecutionEngine` is initialized with `subprocess_runner=None`.
- Under ADR-0017 and ADR-0021, tools marked `ToolExecutionMode.SUBPROCESS_ISOLATED` demand an active `SubprocessRunner`.
- When any request is submitted to `/api/v1/pipelines/execute`, execution aborts on stage 1:
  `StageExecutionError: Tool 'ingest_document' requires subprocess isolation with hard-kill step timeout enforcement per ADR-0017, but no subprocess worker adapter is active.`

### Untested Route Handlers & Information Disclosure (Finding 2E-08)
- FastAPI is not installed in the standard environment (`ImportError` caught, returning standalone service).
- In the implementation test suite, route handlers in `routes.py` (lines 50–93) were mocked at the decorator level and never executed, resulting in **55% code coverage**.
- The auditor directly exercised all 7 route handlers in `test_audit_fastapi_route_handlers_direct_invocation`.
- **Information Disclosure:** Route handlers catch generic exceptions and re-raise them with `detail=str(e)`. This risks leaking internal file paths, SQLite errors, or subprocess stack traces to API consumers.

---

## 10. Tool Adapter Contracts, Subprocess IPC & Governance Compliance (Dimension G)

### Pipeline Tool ID Mismatches (Finding 2E-02)
In `config/pipelines/scanned_document_pipeline.yaml` and `config/pipelines/pdf_extraction_pipeline.yaml`:
- Stage `cdo` declares `tool_id: "build_cdo"`. The registered tool is `construct_canonical_document`.
- In `scanned_document_pipeline.yaml`, stage `validate` declares `tool_id: "validate_cdo"`. The registered tool is `validate_canonical_document`.
- At runtime, `ToolExecutionEngine.execute("build_cdo", ...)` raises:
  `ToolExecutionError: Tool 'build_cdo' not found in registry`

### Parameter Serialization Across Subprocesses
All tool adapters serialize parameters into JSON-safe dictionaries for IPC with isolated worker subprocesses. In Phase 2D/2E, CDO Pydantic instances were replaced with `cdo_path` and `document_id` file-based handoffs, preventing IPC serialization crashes.

---

## 11. Observability, Structured Logging & Event Catalog Completeness (Dimension H)

### Event Catalog Verification
The observability subsystem was checked against `src/docagent/observability/events.py`. All Phase 2E pipeline events are registered:
- `PIPELINE_STARTED`
- `PIPELINE_COMPLETED`
- `PIPELINE_FAILED`
- `STAGE_STARTED`
- `STAGE_COMPLETED`
- `STAGE_FAILED`
- `STAGE_SKIPPED`
- `STAGE_RETRY`

### Telemetry Safety & Redaction
In `PipelineContext.get_safe_summary()`, large raw text and binary blobs (`raw_text`, `full_text`, `document_bytes`) are redacted to `<N bytes omitted>`. Values longer than 1000 characters are safely summarized, preserving privacy and memory bounds.

---

## 12. Milestone Regression Analysis (Phases 2A, 2B, 2C, 2D) (Dimension I)

Full regression verification was executed across the existing test suite:
- Total pre-existing tests: **434 passed**.
- Audit regression tests: **26 passed**.
- Combined test suite: **460 passed in 27.37s**.
- Foundation checks (`scripts/verify_phase0.py`): **ALL PASSED**.
- No regressions detected in Phase 2A ingestion, Phase 2B OCR/layout, Phase 2C understanding, or Phase 2D transformation/export engines.

---

## 13. Real Local Execution Scenarios (Dimension J)

The auditor executed 5 real local end-to-end scenarios using actual PDF inputs and real subprocess execution:

| Scenario | Objective | Observed Result | Status |
| :--- | :--- | :--- | :--- |
| **Scenario 1: Digital PDF** | Ingest, parse, classify, CDO, report, export | Status `COMPLETED`, deliverable artifact generated with valid SHA-256 | **PASS** |
| **Scenario 2: Scanned PDF & OCR** | Execute `scanned_document_pipeline` on scanned PDF | Failed at stage `cdo` with `Tool 'build_cdo' not found in registry` (Finding 2E-02) | **FAIL (Finding 2E-02 Verified)** |
| **Scenario 3: Mixed PDF Routing** | Page-level routing on mixed digital/scanned PDF | Status `COMPLETED`, modality detected as `MIXED`, digital text parsed without OCR | **PASS** |
| **Scenario 4: Analytical Recipe** | Execute `generate_analytical_report` with active `SubprocessRunner` | Status `COMPLETED`, all 8 stages executed, deliverable report validated | **PASS** |
| **Scenario 5: Fault Injection & Crash** | Inject simulated failure in optional vs required stages | Optional failure -> `PARTIALLY_COMPLETED`; Required failure -> `FAILED` | **PASS** |

---

## 14. Code Quality, Linter, Typing & Architecture Verification (Dimension K)

### Static Typing (`mypy`)
```bash
$ .venv/bin/mypy src tests scripts
Success: no issues found in 231 source files
```
Mypy passed with zero errors across all source, test, and script files.

### Linter & Formatting Failures in Implementation Baseline (Finding 2E-09)
Running `ruff check` and `ruff format` on commit `33af4d4` revealed **5 linter violations and 1 formatting violation** in the Phase 2E test files:
- `tests/unit/test_task_recipes.py:59`: unformatted line violating `ruff format`.
- `tests/unit/test_task_recipes.py:39`: `B010` `setattr` anti-pattern.
- `tests/unit/test_benchmark_suite.py:18`: `F401` unused import `LatencyDistribution`.
- `tests/unit/test_evaluation_harness.py:3`: `I001` unsorted imports.
- `tests/unit/test_pipeline_api.py:3`: `I001` unsorted imports.
- `tests/integration/test_end_to_end_pipeline.py:24`: `UP043` unnecessary default type arguments.

The production codebase in `src/` is cleanly formatted, but the test suite in commit `33af4d4` violated the zero-warning rule.

---

## 15. Test Coverage Assessment (Dimension K)

### Initial Implementation Baseline Coverage
Running test coverage prior to adding audit tests yielded **88%** total coverage across Phase 2E modules (below the mandatory 90% threshold):

```
Name                                                                Stmts   Miss  Cover
---------------------------------------------------------------------------------------
src/docagent/api/routes.py                                             53     24    55%
src/docagent/api/service.py                                           114     12    89%
src/docagent/document_intelligence/pipeline/pipeline.py                93     28    70%
src/docagent/document_intelligence/pipeline/pipeline_factory.py        55      8    85%
src/docagent/document_intelligence/pipeline/stage_executor.py          81     11    86%
src/docagent/document_intelligence/pipeline/stage_registry.py         241     38    84%
src/docagent/evaluation/evaluation_runner.py                           78     15    81%
src/docagent/evaluation/exceptions.py                                  22      5    77%
src/docagent/evaluation/scorers.py                                    203     47    77%
---------------------------------------------------------------------------------------
TOTAL                                                                2015    236    88%
```

With the addition of the independent audit suite `test_phase2e_audit_pipeline.py`, coverage increased to **90%** (1,819/2,015 statements). However, remediating Findings 2E-01 through 2E-08 will be necessary to ensure sustained $\ge 90\%$ coverage across all production modules on the remediation branch.

---

## 16. Security & Sandboxing Audit

1. **Subprocess Isolation:** Verified. Tools marked `SUBPROCESS_ISOLATED` execute in separated child worker processes with OS-level pipe boundaries and timeout alarms.
2. **Path Traversal Defenses:** `PipelineAPIService` and `PipelineContext` enforce `validate_workspace_path`. Relative paths resolve against the workspace root, and attempts to access `/etc/passwd` or traverse outside `data/` raise `PermissionError`.
3. **Formula Injection Defense:** Inherited from Phase 2D; exported spreadsheets prepend single quotes `'` to formulas starting with `=`, `+`, `-`, or `@`.
4. **Information Disclosure in API Routes (Finding 2E-08):** `routes.py` discloses unredacted error messages via `HTTPException(detail=str(e))`. A sanitized error wrapper must be introduced.

---

## 17. ADR & Architectural Conformance Review

| Decision Record | Requirement | Assessment | Conformance |
| :--- | :--- | :--- | :--- |
| **ADR-0001** | Modular Monolith architecture | Clean package separation between `pipeline`, `recipes`, `evaluation`, `api` | **CONFORMANT** |
| **ADR-0005** | Lossless Canonical Document Object | CDO models used throughout pipeline and transformation stages | **CONFORMANT** |
| **ADR-0009** | SQLite WAL Persistence | Checkpointing attempted to SQLite `document_jobs` table | **NON-CONFORMANT (Finding 2E-04)** |
| **ADR-0013** | Evidence Grounding vs Correctness | Evidence references validated (`page:N#anchor`) | **CONFORMANT** |
| **ADR-0017** | Subprocess Step Timeout Enforcement | Step-level timeouts enforced; isolation gate enforced | **CONFORMANT (Service Defect 2E-01)** |
| **ADR-0021** | Isolated Subprocess Execution Runner | Runner executes isolated commands via IPC JSON stdin/stdout | **CONFORMANT** |

---

## 18. Dataset & Ground Truth Representativeness Review (Finding 2E-11)

`tests/evaluation/datasets/dataset_financial_filings.json` was examined for real-world representativeness:
- **Total entries:** 2 entries (`annual_report_fy25.txt`, `audit_report_fy25.txt`).
- **File modality:** Both files are plain text `.txt` files containing a single synthetic sentence.
- **Deficiencies:**
  - Zero actual PDF documents.
  - Zero scanned images requiring OCR rasterization.
  - Zero multi-page document structures.
  - Zero complex financial tables (only 1 synthetic table in ground truth metadata, not in an actual file).
- **Recommendation:** Expand benchmark dataset in Phase 2F to include at least 5 representative documents (1 digital PDF, 1 scanned PDF, 1 mixed PDF, 1 multi-page financial filing, 1 legal agreement).

---

## 19. Performance & Resource Consumption Assessment

- **Full Test Suite Execution Time:** 460 tests executed in **27.37 seconds** locally on macOS.
- **Pipeline Single-Document Throughput:** Digital PDF standard pipeline completes end-to-end (ingest $\to$ export) in **0.15s – 0.35s**.
- **Memory Footprint:** Peak RSS during benchmark execution remained under **85 MB**, well within the 1 GB local runtime limit.

---

## 20. Findings Register & Remediation Categorisation

| Finding ID | Severity | Category | Description | Remediation Requirement |
| :--- | :--- | :--- | :--- | :--- |
| **2E-01** | **High** | Functionality / API | `PipelineAPIService` instantiates `ToolExecutionEngine` without `SubprocessRunner`. All API pipeline executions fail on isolated tools. | Default `tool_engine` in `PipelineAPIService` to `ToolExecutionEngine(self.tool_registry, subprocess_runner=SubprocessRunner())`. |
| **2E-02** | **High** | Pipeline Config | Broken tool IDs `build_cdo` and `validate_cdo` in `scanned_document_pipeline.yaml` and `pdf_extraction_pipeline.yaml`. | Update pipeline YAML configs to use canonical tool IDs `construct_canonical_document` and `validate_canonical_document`. |
| **2E-03** | **Medium** | Pipeline Engine | `PipelineValidator` treats missing `tool_id` as a warning instead of an error, allowing invalid pipelines to pass validation. | Treat non-existent `tool_id` as an error in `PipelineValidator.validate` when `raise_on_error=True`. |
| **2E-04** | **High** | Persistence / Recovery | `_checkpoint_stage` passes `task_id=""`, failing SQLite foreign key constraint; hardcodes `result_json=""`; no crash resumption mechanism. | Pass `None` (NULL) when `task_id` is empty; serialize stage outputs into `result_json`; implement pipeline restart resumption. |
| **2E-05** | **High** | Evaluation Harness | `TableExtractionScorer` fails to build tabular rows from `CDOTable.cells`, resulting in 0.0% cell accuracy for CDO inputs. | Implement row reconstruction from `TableCell` (`row_index`, `col_index`, `text`) in `TableExtractionScorer._extract_tables`. |
| **2E-06** | **Medium** | Evaluation Harness | `EvidenceIntegrityScorer` only inspects top-level `citations`/`evidence_refs`, missing citations in CDO tables and values. | Extract nested citations from CDO tables, figures, and values in `EvidenceIntegrityScorer._extract_evidence_refs`. |
| **2E-07** | **Medium** | Evaluation Metrics | Table cell accuracy ignores hallucinated rows; structured value accuracy allows false positive substring matches. | Penalize extra rows in cell accuracy; require token/boundary matching in `calculate_structured_value_accuracy`. |
| **2E-08** | **Medium** | API / Security | FastAPI route handlers unexecuted in tests; unredacted error strings disclosed in `HTTPException(detail=str(e))`. | Unit-test route handlers directly; sanitize error messages to prevent internal information disclosure. |
| **2E-09** | **Medium** | Code Quality | 5 linter violations and 1 formatting violation in `tests/` on commit `33af4d4`. | Run `ruff check --fix` and `ruff format` on `tests/`. |
| **2E-10** | **Medium** | Code Coverage | Phase 2E baseline test coverage was 88%, failing the $\ge 90\%$ threshold. | Add integration tests covering uncovered branches in `routes.py`, `pipeline.py`, and `scorers.py`. |
| **2E-11** | **Low** | Evaluation Harness | Dataset contains only two 1-sentence `.txt` files; no PDFs or scanned filings. | Add representative multi-page and scanned PDF test entries to the evaluation dataset. |
| **2E-12** | **Low** | Tool Adapter | `ocr_strategy: "ocr_first"` passed to `extract_document` tool is dropped by `ExtractDocumentInput` model. | Expose `ocr_strategy` in `ExtractDocumentInput` and propagate to `DocumentExtractionService.extract_document`. |

---

## 21. Recommended Remediation Plan

The remediation engineer must create a dedicated remediation branch `fix/phase-2e-acceptance-remediation` based on `33af4d4` and execute the following targeted repairs:

1. **Fix API Service Runner Initialization (Finding 2E-01):**
   In `src/docagent/api/service.py`, update `PipelineAPIService.__init__`:
   ```python
   runner = SubprocessRunner()
   self.tool_engine = tool_engine or ToolExecutionEngine(
       self.tool_registry, subprocess_runner=runner
   )
   ```
2. **Correct Pipeline Tool Identifiers (Finding 2E-02, 2E-03):**
   - Update `config/pipelines/scanned_document_pipeline.yaml` and `pdf_extraction_pipeline.yaml` to reference `construct_canonical_document` and `validate_canonical_document`.
   - Update `PipelineValidator` to record missing tools as errors when validating registered pipelines.
3. **Remediate Checkpoint Persistence & Crash Recovery (Finding 2E-04):**
   - In `DocumentIntelligencePipeline._checkpoint_stage`, pass `task_id=context.task_id if context.task_id else None`.
   - Serialize `stage_exec.output_keys` and context values into `result_json`.
   - Add a `resume_execution` capability in `DocumentIntelligencePipeline` to skip already completed stages recorded in `DocumentRepository`.
4. **Fix Scorer CDO Extraction Logic (Finding 2E-05, 2E-06):**
   - In `TableExtractionScorer._extract_tables`, group `TableCell` items by `row_index` sorted by `col_index` to reconstruct `rows: list[list[str]]`.
   - In `EvidenceIntegrityScorer._extract_evidence_refs`, collect `evidence_ref` strings from `candidate.tables`, `candidate.values`, and `candidate.entities`.
5. **Harden Evaluation Metrics (Finding 2E-07):**
   - Update `calculate_table_cell_accuracy` to penalize extra candidate rows.
   - Update `calculate_structured_value_accuracy` to require exact string or word-token matching rather than raw substring inclusion.
6. **Clean Quality Gates & Fix Linter Warnings (Finding 2E-09, 2E-10):**
   - Reformat and fix linter issues in `tests/`.
   - Bring audit tests from `test_phase2e_audit_pipeline.py` into the remediation test suite to ensure sustained $\ge 90\%$ coverage.

---

## 22. Phase 2F Authorization Decision & Prerequisites

### Authorization Decision
**PHASE 2F IS NOT AUTHORISED.**

Under the governance rules of DocAgent, Phase 2F (Advanced Agent Workflows, Orchestration, and Autonomous Reasoning) may not commence while core pipeline execution through the API is broken, pipeline YAML configs fail at runtime, and evaluation scoring on Canonical Document Objects evaluates to zero.

### Prerequisites for Phase 2F Authorization:
1. Completion of all remediations outlined in Section 21 on `fix/phase-2e-acceptance-remediation`.
2. Independent technical re-audit verifying that:
   - All 12 findings in the register are resolved.
   - End-to-end API pipeline submission succeeds with active subprocess isolation.
   - `scanned_document_pipeline` and `pdf_extraction_pipeline` execute without tool ID errors.
   - Table cell accuracy on CDO extractions scores accurately.
   - Zero linter or formatting errors exist across `src/` and `tests/`.
   - Module test coverage exceeds $90\%$.

---

## 23. Audit Sign-off & Metadata

- **Auditor:** Independent Technical Acceptance Auditor (Principal Architect & Security Auditor)
- **Audit Branch:** `audit/phase-2e-acceptance`
- **Audit Commit Baseline:** `33af4d4`
- **Audit Status:** Complete
- **Final Verdict:** **NOT ACCEPTED (REMEDIATION REQUIRED)**
- **Audit Sign-off Timestamp:** `2026-11-02T02:35:00+05:30`

---

## 24. Appendix: Graphify Query & Subgraph Evidence

### Query: Pipeline Engine & API Integration Subgraph
```
$ .venv/bin/python -m graphify query "PipelineContext"
Graph: graphify-out/graph.json (5171 nodes) | Traversal: BFS depth=2 | Start: ['PipelineContext'] | 449 nodes found

NODE PipelineContext [src=src/docagent/document_intelligence/pipeline/pipeline_context.py loc=L18 community=api/service.py]
NODE DocumentIntelligencePipeline [src=src/docagent/document_intelligence/pipeline/pipeline.py loc=L32 community=api/service.py]
NODE StageExecutor [src=src/docagent/document_intelligence/pipeline/stage_executor.py loc=L33 community=api/service.py]
NODE PipelineAPIService [src=src/docagent/api/service.py loc=L48 community=PipelineAPIService]
NODE StageRegistry [src=src/docagent/document_intelligence/pipeline/stage_registry.py loc=L55 community=api/service.py]
NODE PipelineDefinition [src=src/docagent/document_intelligence/pipeline/models.py loc=L123 community=api/service.py]
NODE PipelineExecution [src=src/docagent/document_intelligence/pipeline/models.py loc=L205 community=api/service.py]
NODE BenchmarkRunner [src=src/docagent/evaluation/benchmark/runner.py loc=L73 community=benchmark/runner.py]
NODE EvaluationRunner [src=src/docagent/evaluation/evaluation_runner.py loc=L33 community=tracking.py]
NODE test_audit_dag_cycle_detection_self_loop() [src=tests/unit/test_phase2e_audit_pipeline.py loc=L105 community=api/service.py]
NODE test_audit_pipeline_api_service_default_runner_vulnerability() [src=tests/unit/test_phase2e_audit_pipeline.py loc=L665 community=PipelineAPIService]
NODE test_audit_table_extraction_scorer_cdo_cells_reconstruction_bug() [src=tests/unit/test_phase2e_audit_pipeline.py loc=L480 community=evaluation_runner.py]
NODE test_audit_scenario_2_scanned_pdf_tool_id_failure() [src=tests/unit/test_phase2e_audit_pipeline.py loc=L795 community=api/service.py]
```
