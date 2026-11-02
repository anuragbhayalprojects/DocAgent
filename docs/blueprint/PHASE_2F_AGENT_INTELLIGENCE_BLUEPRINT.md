# DocAgent — Phase 2F Product & Agent Intelligence Blueprint

**Document ID:** BLUEPRINT-PHASE-2F-001  
**Milestone:** Phase 2F — Agent Intelligence & Dynamic Orchestration Layer  
**Status:** Architecture Blueprint (Refined for Governance Alignment)  
**Target Platform:** Local-First Apple Silicon (MacBook Air M5, 16GB Unified Memory)  
**Parent Architecture:** `docs/architecture/DocAgent_Final_Architecture.md`  
**Authoritative Governance Baseline:** `config/policies/constitution.yaml`  
**Governing ADRs:** ADR-0001 through ADR-0025; Proposed ADR-0026 through ADR-0030  

---

## 1. Product Vision & Operational Identity

DocAgent is an **autonomous, persistent, local-first, general-purpose document intelligence agent**. It is neither a simple OCR parser nor a rigid collection of hardcoded extraction scripts. It functions as an intelligent, evidence-grounded analyst that assists knowledge workers, legal auditors, corporate controllers, and compliance teams in comprehending, validating, and cross-reconciling complex multi-page document filings.

### 1.1 The User Problem
Enterprise document analysis is currently polarized:
1. **Traditional OCR & Parser Pipelines:** Fast and deterministic, but completely rigid. Any deviation in document format, page layout, or analytical goal requires writing custom code or brittle regex scripts.
2. **Generic LLM Chat Interfaces:** Flexible and natural-language driven, but plagued by hallucinations, lack of verifiable evidence citations, high memory consumption, token context truncation, and privacy risks associated with mandatory cloud APIs.

### 1.2 The DocAgent Solution
DocAgent unifies deterministic parsing with bounded local agent reasoning:
- **Natural-Language Understanding:** Users provide documents and high-level objectives in plain language (e.g., *"Extract EBITDA and reconcile it against operating cash flows for FY24 and FY25, highlighting any discrepancy greater than 5%"*).
- **Autonomous Intent Decomposition & Planning:** The agent formulates a directed acyclic graph (DAG) plan, selecting appropriate tools, pipelines, or skills from a unified catalog.
- **Strict Evidence Grounding:** Findings trace directly to document coordinates, page numbers, and passage hashes. Valid citation syntax is treated as necessary but distinct from factual truth.
- **Explicit Provenance Hierarchy:** All findings are tagged as `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, or `UNVERIFIED`.
- **Local-First & Resource Bounded:** Operates entirely offline on Apple Silicon hardware (16GB unified memory profile) with single-concurrency model execution, zero mandatory cloud APIs, and zero arbitrary shell execution.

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
|  1. Intent Understanding      --> Decomposes objective, identifies domains, extracts deliverable specs   |
|  2. Capability Discovery      --> Discovers tools, recipes, declarative pipelines, skills, and models   |
|  3. Dynamic Task Planning     --> Generates cycle-free DAG plan of steps, dependencies & evidence goals  |
|  4. Hybrid Orchestration      --> Coordinates deterministic tools, pipelines, skills, and local models  |
|  5. Governance & Permissions  --> Enforces Autonomy Levels 1 & 2; mediates tool calls via PermissionBroker|
|  6. Multi-Dimensional Verify  --> 8-dimension validation: coordinates, calculations, consistency, claims |
|  7. Dual-Pane Artifact Store  --> Coordinates visual document highlights and structured analytical view |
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
1. **Financial & Investment Analyst:** Ingests multi-period financial filings (e.g., Form 10-K, quarterly earnings reports, Indian balance sheets). Requires structured extraction of line items, deterministic calculation of liquidity and solvency ratios, cross-period restatement tracking, and zero hallucination of financial numbers.
2. **Legal & Compliance Auditor:** Reviews commercial contracts, leases, and regulatory disclosures. Verifies standard clause inclusion, calculates termination deadlines, inspects governing law jurisdictions, and identifies compliance deviations with line-level evidence references.
3. **Corporate Controller:** Ingests vendor invoices, receipts, and tax statements. Reconciles line items against stated invoice totals, calculates tax percentages, checks mathematical balancing, and flags discrepancies.
4. **General Enterprise Knowledge Worker:** Processes mixed-modality scanned and digital documents to produce executive summaries, tabular extraction dumps, and cross-document comparison reports.

### 2.2 Core Interaction Workflows

#### Workflow 1: Single Document Ad-Hoc Investigation
- **Input:** Single PDF + Natural language prompt: *"What are the material litigation risks disclosed in Note 14, and what is the total potential monetary liability?"*
- **Agent Action:** Ingests document $\to$ classifies document $\to$ locates "Notes to Financial Statements" $\to$ extracts Note 14 $\to$ parses legal risk entities and monetary values $\to$ grounds each claim in `page:N#anchor` $\to$ emits structured analytical summary.

#### Workflow 2: Multi-Document Cross-Reconciliation
- **Input:** Two documents (Annual Report FY25 + Independent Auditor Report) + Prompt: *"Compare the revenue figures reported in the director report against the auditor opinion. Verify if the opinion is modified or unmodified."*
- **Agent Action:** Ingests both files $\to$ discovers `compare_documents_structurally` recipe $\to$ executes parsing and table extraction on both $\to$ reconciles revenue values $\to$ checks auditor statement $\to$ outputs reconciliation matrix with discrepancy flags.

#### Workflow 3: Batch Extraction & Governed Deliverable Export
- **Input:** 10 mixed scanned and digital invoices + Prompt: *"Extract vendor, invoice date, line items, and total amount. Export as CSV to workspace artifacts."*
- **Agent Action:** Evaluates autonomy policy (Level 1 analysis permitted; Level 2 workspace write in `data/artifacts/` permitted) $\to$ routes scanned pages through OCR and digital pages through native parser $\to$ extracts tabular rows $\to$ validates mathematical balance (line items sum == total) $\to$ exports CSV deliverable.

---

## 3. Intent Understanding Model

The Intent Understanding subsystem (`src/docagent/agent_core/intent/`) parses unconstrained user requests into a strongly-typed `TaskSpecification`:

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
    risk_level: str                    # LEVEL_1 (analysis) | LEVEL_2 (workspace write) | LEVEL_3 (consequential)
```

The user is never burdened with internal pipeline names (`standard_document_pipeline`) or tool IDs (`construct_canonical_document`). The intent analyzer maps natural-language goals to these primitives deterministically using domain taxonomy and semantic matching.

---

## 4. Multi-Dimensional Grounding & Provenance Discipline

In accordance with ADR-0013 and DocAgent core principles, **valid citation syntax is not proof of factual correctness**. Source documents themselves may contain typographical errors, misleading disclosures, or conflicting assertions.

### 4.1 The Eight Validation Dimensions

DocAgent evaluates document findings across eight distinct validation dimensions:

```mermaid
flowchart TD
    subgraph Dimensions ["8-Dimension Validation Framework"]
        D1["1. Reference Syntax Validity<br/>(Regex URI & Anchor Format)"]
        D2["2. Evidence Existence & Doc Identity<br/>(Document ID & Block Presence in CDO)"]
        D3["3. Page, Segment & Coordinate Validity<br/>(Bounding Box Coordinates in Page Bounds)"]
        D4["4. Evidence-to-Claim Consistency<br/>(Verbatim Match vs Semantic Alignment)"]
        D5["5. Extraction Confidence & Validation<br/>(Parser / OCR Confidence Scores >= Threshold)"]
        D6["6. Mathematical Reproducibility<br/>(Deterministic Calculation Recalculation)"]
        D7["7. Cross-Document Consistency<br/>(Values Match Across Filings / Disclosures)"]
        D8["8. Human Validation<br/>(Explicit User Sign-Off Where Required)"]
    end
    
    D1 --> D2 --> D3 --> D4 --> D5 --> D6 --> D7 --> D8
```

1. **Reference Syntax Validity:** Evaluates whether citation strings conform to canonical format (`page:N#bbox:x0,y0,x1,y1` or `page:N#tbl_ID`). Evaluated deterministically by `validate_evidence_reference_format`.
2. **Evidence Existence and Document Identity:** Confirms that referenced `document_id` exists in storage and the cited text block or table actually exists within the CDO.
3. **Page, Segment and Coordinate Validity:** Confirms that page numbers exist within document boundaries and geometric coordinates $(x_0, y_0, x_1, y_1)$ are well-formed PDF points (72 DPI, positive dimensions).
4. **Evidence-to-Claim Consistency:** Assesses whether the cited passage supports the extracted claim. Distinguishes exact character matches (for direct extractions) from semantic inference. If semantic support verification via local LLM is unavailable or uncertain, this limitation is explicitly recorded.
5. **Extraction Confidence and Validation:** Evaluates OCR character confidence, layout confidence, and table reconstruction confidence against configured thresholds.
6. **Mathematical Reproducibility:** Deterministically re-executes formulas for all calculated metrics (e.g. Current Ratio = Current Assets / Current Liabilities) using extracted inputs. Rejects calculated claims that fail recalculation.
7. **Cross-Document Consistency:** Cross-checks assertions across multiple documents (e.g., revenue in Director Report vs Auditor Report), flagging variance or restatements.
8. **Human Validation:** Tracks whether an analyst has reviewed and confirmed or overridden a specific finding.

### 4.2 Structured Provenance Contract

Every material finding generated by DocAgent carries an explicit provenance marker:

| Provenance Marker | Definition | Verification Standard |
|---|---|---|
| `EXTRACTED` | Content extracted directly from native PDF text or OCR stream without alteration. | Bounding box on page coordinates, exact character match with source document. Proves source presence, not factual truth. |
| `CALCULATED` | Value computed mathematically from extracted inputs. | Exact mathematical formula, input values, units, reporting period, tolerance, and input citations. |
| `INFERRED` | Qualitative finding, classification, or synthesis derived through reasoning or model synthesis. | Listed source citations, reasoning rationale, confidence score $\in [0.0, 1.0]$. |
| `CORRECTED` | Value modified by schema repair, OCR error normalization, or user edit. | Original raw text, applied transformation rule, rationale, author, and timestamp. |
| `UNVERIFIED` | Claim or value where direct grounding in document evidence could not be established. | Explicit limitation warning, flagged in deliverable as ungrounded. |

### 4.3 Calculation Audit Trail Schema
All numerical computations must serialize a complete calculation audit trail:
```json
{
  "finding_id": "find_ebitda_margin_fy25",
  "provenance": "CALCULATED",
  "metric_name": "EBITDA Margin",
  "result_value": 0.184,
  "unit": "percentage",
  "formula": "EBITDA / Total Revenue",
  "inputs": [
    {
      "name": "EBITDA",
      "value": 2450000.0,
      "currency": "INR",
      "source_reference": "page:14#tbl_income_01",
      "provenance": "EXTRACTED"
    },
    {
      "name": "Total Revenue",
      "value": 13315217.0,
      "currency": "INR",
      "source_reference": "page:14#tbl_income_01",
      "provenance": "EXTRACTED"
    }
  ],
  "reporting_period": "FY2024-25",
  "evidence_refs": ["page:14#tbl_income_01"],
  "deterministic_check_passed": true,
  "limitations": []
}
```

---

## 5. Governance, Autonomy & Precedence Architecture

DocAgent strictly adheres to the authoritative governance baseline defined in `config/policies/constitution.yaml`. Autonomy levels must **never** be redefined as informal labels (e.g. "Guided" or "Supervised").

### 5.1 Authoritative Autonomy Levels

```
+---------------------------------------------------------------------------------------+
| LEVEL 1: AUTONOMOUS ANALYSIS                                                          |
| - Read documents from authorized storage.                                             |
| - Classify, extract, and analyze information.                                         |
| - Perform deterministic calculations, comparisons, and reconciliations.               |
| - Generate reports and analytical outputs in memory.                                  |
| - Approval Required: FALSE (Fully autonomous within read-only analytical bounds).     |
+---------------------------------------------------------------------------------------+
                                           |
                                           v
+---------------------------------------------------------------------------------------+
| LEVEL 2: CONTROLLED WORKSPACE OPERATIONS                                              |
| - Create and update files in authorized workspaces (data/artifacts/, data/temporary/).|
| - Update permitted task records and checkpoint state in SQLite.                       |
| - Perform explicitly authorized internal operations.                                  |
| - Prohibitions: No directory traversal, no writes outside designated workspace roots. |
| - Approval Required: FALSE for permitted workspace scopes; enforced by PolicyEngine.  |
+---------------------------------------------------------------------------------------+
                                           |
                                           v
+---------------------------------------------------------------------------------------+
| LEVEL 3: CONSEQUENTIAL OR EXTERNAL ACTIONS                                            |
| - External network communications or submissions.                                     |
| - Permanent file deletions or destructive overwrites.                                 |
| - Consequential financial commitments or transactions.                                |
| - Approval Required: TRUE (Mandatory explicit human approval).                        |
| - Initial POC Status: DISABLED_IN_INITIAL_POC (Attempts are rejected or paused).       |
+---------------------------------------------------------------------------------------+
```

### 5.2 Strict Governance Precedence Hierarchy
When evaluating any proposed agent action or tool invocation, the `PolicyEngine` enforces the following strict precedence hierarchy:
1. **System Security Restrictions:** Hardcoded execution limits, workspace path containment, and strict prohibition of arbitrary shell or dynamic code execution (ADR-0012).
2. **Organisation Mandatory Policies:** Regulatory compliance rules, prohibited tools, and organizational restrictions.
3. **Organisation Context and Ethos (Agent Constitution):** Authoritative principles in `config/policies/constitution.yaml`, including evidence grounding, confidentiality, and autonomy tiers.
4. **User Preferences:** Explicit user constraints (can add restrictions, but cannot override higher tiers).
5. **Task Instructions:** Objective-specific instructions.
6. **Skill Procedures:** Domain heuristics and step sequences.

> [!IMPORTANT]
> **Precedence Invariant:** No lower-level instruction (such as a user prompt or skill procedure) may ever override, weaken, or bypass a higher-level restriction.

---

## 6. Three-Store Memory & Persistent Session Model

In accordance with ADR-0006, memory in DocAgent is strictly partitioned into three stores to prevent context poisoning, privacy breaches, and hallucination loops:

```mermaid
flowchart LR
    subgraph MemoryArchitecture ["Three-Store Memory Architecture (ADR-0006)"]
        WM["1. Working / Task Memory<br/>(Ephemeral TaskContext, Step Outputs, Active CDO)<br/><i>Scope: Single Task Execution</i>"]
        EM["2. Episodic Memory<br/>(Append-Only Events, Task Traces, Timings, Errors)<br/><i>Scope: Historical Audit & Debugging</i>"]
        CM["3. Curated Memory<br/>(Validated Policies, Approved Terms, Domain Rules)<br/><i>Scope: Long-Term Enterprise Knowledge</i>"]
    end
    
    WM -.->|Task Completion| EM
    EM -.->|Explicit Human Curation ONLY| CM
```

### 6.1 Memory Partitioning Rules
1. **Working / Task Memory:** Active task context (`TaskContext`), current DAG plan, intermediate step outputs, and in-memory CDO structures. Ephemeral, bounded to task execution, and checkpointed to SQLite WAL for recovery.
2. **Episodic Memory:** Append-only lifecycle events (`TaskEvent`), execution records (`StepExecution`), and finalized task summaries (`TaskResult`). Persisted in SQLite for auditability and post-mortem analysis.
3. **Curated Memory:** Separately maintained organizational knowledge, approved terminology mappings, and user preferences.
   - **Crucial Rule:** A persistent session or completed task **never** automatically promotes raw document text or unverified findings into curated memory.
   - Promotion to curated memory requires explicit human verification and governance review.

### 6.2 Persistent Session Management (`SessionStore`)
A persistent user session allows continuous multi-turn interaction without context poisoning:
- **Session Identity:** Unique `session_id`, associated `user_id`, creation timestamp, and TTL.
- **Document Associations:** List of active document IDs registered in the session workspace.
- **Task Continuity:** Links sequentially executed tasks within the same analytical engagement.
- **Context Selection Heuristic:** To prevent blowing the local model's 8,192 token limit, the session manager does **not** dump entire documents or complete historical chat logs into prompts. Instead, it extracts:
  - Concise summaries of previous turn outcomes.
  - Specific entity keys, table references, or metric findings relevant to the current query.
  - Active document metadata (page count, modality, classification).

---

## 7. Local-First Target Environment & Resource Profile

DocAgent is designed specifically to run reliably and locally on modern Apple Silicon hardware without mandatory cloud connections:

### 7.1 Target Hardware Profile
- **Target Platform:** Apple Silicon MacBook Air M5 (ARM64).
- **Unified Memory:** 16 GB LPDDR5X (shared between CPU, GPU, and Neural Engine).
- **Storage:** Local SSD (APFS).

### 7.2 Resource Bounds & Enforcement

| Resource Dimension | Strict Architectural Limit | Enforcement Mechanism |
|---|---|---|
| **Model Concurrency** | Exactly **1 concurrent model inference** by default | `ModelResourceManager` FIFO acquisition lock. Prevents GPU memory thrashing and Metal kernel panics. |
| **Prompt Token Budget** | Maximum **8,192 tokens** per prompt | Prompt assembler enforces hard token truncations, routing large texts through chunked extractors. |
| **Tool Subprocess Memory** | Maximum **512 MB** per tool subprocess | `SubprocessRunner` resource monitoring and process group memory limits (ADR-0017, ADR-0021). |
| **PDF Decompression** | Max **5 MB** per stream, **50 MB** cumulative | `PDFParser` limits to prevent decompression zip bombs. |
| **External Network** | **Zero mandatory cloud APIs**; offline-first | Local Ollama/MLX inference; remote API providers require explicit optional configuration. |
| **Model Downloads** | **Zero automatic model downloads** | The agent inspects locally installed models via `ModelRegistry` and fails gracefully if none match. |

---

## 8. Document Review Workspace & Interaction Specification

The primary document review workspace preserves the established two-pane inspection requirement.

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

### 8.1 Two-Pane Workspace Architecture & Requirements
1. **Left Pane (Original Document Viewer):**
   - Displays rendered page rasters from `render_pdf_page`.
   - Supports page navigation (Page N of M), zoom, fit-width, fit-page.
   - SVG/Canvas overlay rendering geometric bounding boxes around cited entities and tables.
   - Multi-document task support: document tabs or dropdown selector.
   - Independent scrolling container.
2. **Right Pane (Extracted Intelligence & Deliverables Inspector):**
   - Displays structured extraction results, tabular grids, and generated reports.
   - Badged provenance indicators: `[EXTRACTED]`, `[CALCULATED]`, `[INFERRED]`, `[CORRECTED]`, `[UNVERIFIED]`.
   - Formula inspection tooltips showing complete mathematical audit trails.
   - Independent scrolling container with adjustable divider width.
3. **Conversational Assistant & Approval Drawer:**
   - A collapsible side/bottom drawer or floating interaction surface for entering natural-language prompts, monitoring progress, and approving Level 3 checkpoints.
   - **Crucial Invariant:** Conversational interaction does **not** displace or replace the original document inspection pane.
4. **Bi-Directional Highlighting Interaction:**
   - Clicking an evidence citation link (e.g. `[page:1#tbl_bs_01]`) in the right pane scrolls the left pane to Page 1 and highlights the bounding box.
   - Clicking a highlighted bounding box in the left pane scrolls the right pane to the corresponding finding.

---

## 9. Architectural Primitives Summary

Phase 2F connects the existing DocAgent foundation into an autonomous system through these primary components:
1. `TaskIntentAnalyzer` (`src/docagent/agent_core/intent/`): Translates prompts into typed `TaskSpecification`.
2. `CapabilityCatalog` (`src/docagent/agent_core/capabilities/`): Unified discovery over tools, pipelines, recipes, and skills.
3. `SkillEngine` (`src/docagent/skills/`): Executes declarative YAML skills from `skills_registry/`.
4. `GroundingVerifier` (`src/docagent/agent_core/grounding/`): Evaluates findings across the 8 validation dimensions.
5. `AgentOrchestrator` (`src/docagent/agent_core/orchestrator/`): Coordinates planning, capability invocation, governance, checkpointing, and delivery without duplicating `AgentRuntime`.
6. `SessionStore` & `ArtifactManager` (`src/docagent/agent_core/session/`): Manages multi-turn session state and dual-pane artifacts.
