# DocAgent — Phase 2F Product & Agent Intelligence Blueprint

**Document ID:** BLUEPRINT-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Architecture Blueprint (Planning Phase)  
**Target Platform:** Local-First Apple Silicon (MacBook Air M5, 16GB Unified Memory)  
**Parent Architecture:** `docs/architecture/DocAgent_Final_Architecture.md`  
**Governing ADRs:** ADR-0001 through ADR-0025  

---

## 1. Product Vision & Operational Identity

DocAgent is a **general-purpose, autonomous, persistent, local-first document intelligence agent**. It is neither a simple OCR utility nor a rigid, static collection of predefined document pipelines.

DocAgent enables knowledge workers, compliance auditors, financial analysts, and legal professionals to supply:
1. One or more documents (PDF, raster scans, multi-page filings, contracts).
2. A natural-language objective (e.g., *"Extract EBITDA and reconcile it against operating cash flows for FY24 and FY25, highlighting any discrepancy greater than 5%"*).
3. Documents and an objective combined with explicit operational constraints (e.g., *"Report only in Markdown, do not run OCR if native text is valid, require approval before saving final deliverable"*).

DocAgent autonomously interprets the user's intent, formulates a deterministic and verifiable plan, discovers and selects the appropriate tools, pipelines, or skills, executes them through governed isolated runners, validates all intermediate findings against source evidence, and synthesizes verifiable deliverables grounded in source page citations.

```
+---------------------------------------------------------------------------------------------------------+
|                                        USER INTERACTION SURFACE                                         |
|  [ Natural Language Objective ] + [ Documents: PDF / Scans / Filings ] + [ Deliverable & Time Bounds ]  |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
|                                    PHASE 2F AGENT INTELLIGENCE LAYER                                    |
|                                                                                                         |
|  1. Intent Understanding      --> Dissects objective, identifies domains, extracts constraints, bounds  |
|  2. Dynamic Task Planning     --> Generates DAG plan of steps, dependencies, criteria & evidence goals  |
|  3. Capability Discovery      --> Discovers tools, recipes, declarative pipelines, skills, and models   |
|  4. Hybrid Orchestration      --> Dispatches deterministic tools, pipelines, or LLM-assisted analysis   |
|  5. Execution Monitoring      --> Emits real-time state transitions, step telemetry & audit events      |
|  6. Evaluation & Replanning   --> Validates completion criteria, detects gaps, triggers bounded replan   |
|  7. Evidence-Backed Findings  --> Traces findings: EXTRACTED, CALCULATED, INFERRED, CORRECTED, UNVERIFIED|
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
|                                   UNDERLYING GOVERNED INFRASTRUCTURE                                    |
|  - Agent Core (TaskManager, Runtime, PlanValidator)     - Tool Isolation (SubprocessRunner)             |
|  - Governance (PolicyEngine, Constitution, Broker)      - Model Gateway (Ollama, MLX, ResourceManager)   |
|  - Document Intelligence (Extraction, CDO, Pipelines)   - Persistence (SQLite WAL, TaskRepository)      |
+---------------------------------------------------------------------------------------------------------+
```

---

## 2. Target User Personas & Core Workflows

### 2.1 Target Personas
1. **Financial & Investment Analyst:** Needs to ingest multi-period quarterly reports (10-Q/10-K), extract line items with Indian or US numeric formatting, compute financial ratios, and flag restatements across periods.
2. **Legal & Compliance Auditor:** Reviews contracts, leases, and regulatory filings to verify standard clauses, calculate termination deadlines, inspect jurisdiction clauses, and highlight compliance deviations.
3. **Corporate Controller:** Ingests invoices, vendor agreements, and tax statements to verify mathematical balancing, tax code compliance, and reconcile accounts receivable/payable.
4. **General Enterprise Knowledge Worker:** Processes mixed-modality scanned and digital documents to produce executive summaries, tabular extraction dumps, and cross-document comparison reports.

### 2.2 Core Interaction Workflows

#### Workflow 1: Single Document Ad-Hoc Investigation
- **Input:** Single PDF + Natural language prompt: *"What are the material litigation risks mentioned in Note 14, and what is the total potential monetary liability?"*
- **Agent Action:** Ingests document $\to$ classifies document $\to$ locates "Notes to Accounts" $\to$ extracts Note 14 $\to$ parses legal risk entities and monetary values $\to$ grounds each claim in `page:N#anchor` $\to$ emits structured analytical summary.

#### Workflow 2: Multi-Document Cross-Reconciliation
- **Input:** Two documents (Annual Report FY25 + Independent Auditor Report) + Prompt: *"Compare the revenue figures reported in the director report against the auditor opinion. Verify if the opinion is modified or unmodified."*
- **Agent Action:** Ingests both files $\to$ binds `compare_documents_structurally` recipe $\to$ executes parsing and table extraction on both $\to$ reconciles revenue values $\to$ checks auditor statement $\to$ outputs reconciliation matrix with discrepancy flags.

#### Workflow 3: Batch Extraction & Governed Deliverable Export
- **Input:** 10 mixed scanned and digital invoices + Prompt: *"Extract vendor, invoice date, line items, and total amount. Export as CSV to workspace artifacts."*
- **Agent Action:** Evaluates autonomy policy (Level 2: artifact creation in approved workspace allowed) $\to$ routes scanned pages through OCR and digital pages through native parser $\to$ extracts tabular rows $\to$ validates mathematical balance (line items sum == total) $\to$ exports CSV deliverable.

---

## 3. Intent Understanding Model

The Intent Understanding component parses user requests into a strongly-typed `TaskSpecification`:

```python
class TaskIntentType(StrEnum):
    EXTRACTION = "EXTRACTION"          # Pure tabular / text / entity extraction
    ANALYSIS = "ANALYSIS"              # Computation, trend analysis, ratio calculation
    RECONCILIATION = "RECONCILIATION"  # Cross-document comparison and discrepancy checking
    VALIDATION = "VALIDATION"          # Compliance, schema, or integrity checking
    REPORTING = "REPORTING"            # Analytical synthesis and deliverable generation
    MULTI_STAGE = "MULTI_STAGE"        # End-to-end composite workflow

class TaskSpecification(BaseModel):
    objective: str
    intent_type: TaskIntentType
    input_document_ids: list[str]
    target_domains: list[str]          # financial, legal, corporate, regulatory, general
    required_operations: list[str]     # e.g., ["extract_tables", "calculate_ratios", "verify_balances"]
    expected_deliverables: list[DeliverableSpec]
    constraints: list[str]
    completion_criteria: list[str]
    required_evidence_level: str       # STRICT_ANCHORED | BOUNDED_PAGE | INFERRED_ALLOWED
    ambiguities: list[str]
    risk_level: str                    # LOW (read-only) | MEDIUM (workspace export) | HIGH (external/financial commitment)
```

The user is never burdened with internal pipeline names (`standard_document_pipeline`) or tool IDs (`construct_canonical_document`). The intent analyzer maps natural-language goals to these primitives deterministically using domain taxonomy and semantic matching.

---

## 4. Evidence-Backed Findings & Grounding Discipline

In accordance with ADR-0013 and DocAgent core principles, **valid citation syntax is not proof of semantic correctness**. Phase 2F mandates clear provenance tagging for every analytical finding:

| Provenance Marker | Definition | Verification Standard |
|---|---|---|
| `EXTRACTED` | Content extracted directly from native PDF text or OCR stream without alteration. | Bounding box on page coordinates, exact character match with source document. |
| `CALCULATED` | Value computed mathematically from extracted inputs. | Exact mathematical formula, input values, units, reporting period, and input citations. |
| `INFERRED` | Qualitative finding or classification derived through reasoning or model synthesis. | Listed source citations, reasoning trace, confidence score $\in [0.0, 1.0]$. |
| `CORRECTED` | Value modified by schema repair, OCR error normalization, or user edit. | Original raw text, applied transformation rule, rationale, and timestamp. |
| `UNVERIFIED` | Claim or value where direct grounding in document evidence could not be established. | Explicit limitation warning, flagged in deliverable as ungrounded. |

### Calculation Audit Trail Schema
```json
{
  "finding_id": "find_ebitda_margin_fy25",
  "provenance": "CALCULATED",
  "metric_name": "EBITDA Margin",
  "result_value": 0.184,
  "unit": "percentage",
  "formula": "EBITDA / Total Revenue",
  "inputs": [
    {"name": "EBITDA", "value": 2450000.0, "currency": "INR", "source": "page:14#tbl_income_01"},
    {"name": "Total Revenue", "value": 13315217.0, "currency": "INR", "source": "page:14#tbl_income_01"}
  ],
  "reporting_period": "FY2024-25",
  "evidence_refs": ["page:14#tbl_income_01"],
  "verified": true
}
```

---

## 5. Governance, Autonomy & Approval Boundaries

DocAgent enforces defense-in-depth autonomy boundaries via `PolicyEngine` and `PermissionBroker`:

```
+---------------------------------------------------------------------------------------+
| LEVEL 1: INFORMATIONAL & ANALYTICAL (Full Autonomy)                                  |
| - Read document files from approved workspace storage.                               |
| - Inspect PDF binaries, detect modality, render preview pages.                       |
| - Execute OCR and parsing through isolated sandboxed subprocesses.                    |
| - Extract entities, tables, structures, and construct CDO in memory.                 |
| - Run calculations, formula evaluations, and ground-truth metrics.                    |
+---------------------------------------------------------------------------------------+
                                           |
                                           v
+---------------------------------------------------------------------------------------+
| LEVEL 2: WORKSPACE ARTIFACT CREATION (Bounded Autonomy)                               |
| - Write intermediate checkpoints to SQLite database (WAL mode).                       |
| - Persist extraction records and CDO JSON in `data/artifacts/`.                       |
| - Generate deliverables in `data/artifacts/` (Markdown, JSON, CSV).                   |
| - CANNOT write outside workspace boundary (triggers HTTP 403 / PermissionError).      |
+---------------------------------------------------------------------------------------+
                                           |
                                           v
+---------------------------------------------------------------------------------------+
| LEVEL 3: CONSEQUENTIAL & EXTERNAL ACTIONS (Strict Human Approval Required)            |
| - Overwriting existing final deliverable files with different contents.               |
| - Attempting external model calls outside local host boundaries.                      |
| - Re-evaluating tasks where confidence falls below configured threshold.             |
| - Actions classified as HIGH risk in the TaskSpecification.                          |
| --> Transitions task status to WAITING_FOR_APPROVAL, emits event, and pauses loop.    |
+---------------------------------------------------------------------------------------+
```

### Prohibited Autonomous Behaviors
- **Zero Arbitrary Shell Execution:** No tool or agent may spawn shell commands (`sh`, `bash`, `zsh`). Tool isolation is strictly mediated through `SubprocessRunner` invoking whitelisted Python entrypoints with fixed parameter schemas (ADR-0012, ADR-0021).
- **No Automatic External Communications:** DocAgent does not send emails, invoke webhooks, or upload data to remote cloud services without explicit user authorization.
- **No Autonomous Policy Alterations:** Neither `constitution.yaml` nor runtime limit files may be modified by agent execution.
- **No Unvetted Memory Promotion:** Working task outputs cannot be written to curated long-term knowledge without human verification.

---

## 6. Local-First Target Environment & Resource Constraints

### 6.1 Hardware Profile
- **Target Platform:** Apple Silicon MacBook Air M5 (ARM64).
- **Unified Memory:** 16 GB LPDDR5X (shared between CPU, GPU, and Neural Engine).
- **Storage:** Local SSD (fast NVMe read/write).

### 6.2 Resource Budgets & Enforcement
1. **Model Concurrency:** Exactly **one concurrent model inference** by default (`max_concurrent_inferences=1` in `ResourceManager`). Prevents GPU/Neural Engine memory thrashing and system OOM crashes.
2. **Context Window Bounds:** Bounded model context limit of 8,192 tokens per prompt. Document content exceeding prompt budgets must be routed through deterministic summarizers or structured chunking rather than dumped raw into prompt contexts.
3. **Execution Memory Limits:** Tool subprocesses bounded to 512 MB per execution. PDF decompression streams bounded to 5 MB per stream and 50 MB cumulative per document.
4. **Zero Mandatory Cloud APIs:** Local inference providers (`OllamaProvider`, `MLXProvider`, and deterministic rule engines) are fully functional offline. Remote API providers (e.g., Gemini, Claude) are optional pluggable adapters configured only with explicit user credentials.
5. **No Automatic Model Downloads:** DocAgent will never download large LLM weights automatically. It inspects already available local models via Ollama (`http://localhost:11434`) or MLX and selects the best capable model based on registered capabilities (`ModelCapability.REASONING`, `ModelCapability.EXTRACTION`).

---

## 7. Frontend User Experience Wireframes & Two-Pane Architecture

The frontend is an incremental companion to the REST API (`src/docagent/api/`). It provides a clean, two-pane workspace for document intelligence review.

### 7.1 Primary Workspace Layout
```
+-----------------------------------------------------------------------------------------------------------+
| DocAgent Workspace  | Task: "FY25 Balance Sheet Review"  | Status: [RUNNING: Step 3/5]  | [Cancel] [Approve] |
+-----------------------------------------------------------------------------------------------------------+
| LEFT PANE: Document Visual Inspection (50%)     | RIGHT PANE: Extracted Intelligence & Deliverables (50%) |
|                                                 |                                                         |
| [ Page 1 of 2 ] [ Zoom: 100% ] [ Highlights ON ] | [ Plan & Progress ] [ Findings ] [ Tables ] [ Report ] |
| +---------------------------------------------+ | ------------------------------------------------------- |
| |  =========================================  | | ACTIVE PLAN:                                            |
| |  APEX MANUFACTURING LTD                     | | [x] 1. Ingest and identify modality     (0.12s)         |
| |  Balance Sheet as at 31st March 2025        | | [x] 2. Extract tabular assets/liabilities (1.45s)       |
| |                                             | | [>] 3. Reconcile balances & compute ratios (Running...) |
| |  [Particulars        | FY25 (INR) | FY24]   | | [ ] 4. Validate deliverable deliverable   (Pending)     |
| |  [Non-Current Assets | 25,00,000  | 20,00]  | | [ ] 5. Export Markdown report             (Pending)     |
| |  [Current Assets     | 20,67,890  | 18,50]  | | ------------------------------------------------------- |
| |                                             | | EXTRACTED FINDINGS (Grounded):                          |
| |  Total Assets stood at *₹ 45,67,890.00*      | | - Total Current Assets: ₹ 20,67,890.00                   |
| |  (Click to inspect citation anchor)         | |   [EXTRACTED] Source: [page:1#tbl_bs_01] -> Highlights  |
| |                                             | | - Total Current Liabilities: ₹ 12,34,000.00             |
| |  Current Liabilities: *₹ 12,34,000.00*      | |   [EXTRACTED] Source: [page:1#tbl_bs_01] -> Highlights  |
| |                                             | | - Current Ratio: 1.68                                   |
| |                                             | |   [CALCULATED] Formula: CA / CL | Source: [page:1]     |
| +---------------------------------------------+ | ------------------------------------------------------- |
| < Independent Smooth Scroll >                 | < Independent Smooth Scroll & Synchronized Highlighting > |
+-----------------------------------------------------------------------------------------------------------+
| FOOTER: Activity Stream: "Step 3: Calculating liquidity ratios from extracted CDO..." | Memory: 420 MB    |
+-----------------------------------------------------------------------------------------------------------+
```

### 7.2 Two-Pane UX Invariants
1. **Independent Scrolling:** Scrolling the left PDF inspection pane does not force erratic jumps in the right analytical panel, and vice versa.
2. **Bi-Directional Highlighting:** Clicking an evidence citation link (e.g. `[page:1#tbl_bs_01]`) in the right pane scrolls the left pane to Page 1 and draws a bounding-box visual focus around the table. Clicking a table in the left pane filters the right pane findings to that entity.
3. **No Chain-of-Thought Leaks:** The activity stream and status panels display clean operational summaries (tool names, step progress, verified findings), completely suppressing verbose or sensitive model reasoning tokens.

---

## 8. Summary of Phase 2F Deliverable Interfaces

To support this blueprint, Phase 2F introduces four primary architectural abstractions:
1. `TaskIntentAnalyzer` (`src/docagent/agent_core/intent/`): Translates prompts + documents into `TaskSpecification`.
2. `DynamicTaskPlanner` (`src/docagent/agent_core/planning/`): Generates verifiable DAG plans from intent specifications.
3. `CapabilityCatalog` (`src/docagent/agent_core/capabilities/`): Unifies discovery across tools, pipelines, recipes, and skills.
4. `AgentOrchestrator` (`src/docagent/agent_core/orchestrator/`): Coordinates execution, monitoring, replanning, and grounded deliverable synthesis.
