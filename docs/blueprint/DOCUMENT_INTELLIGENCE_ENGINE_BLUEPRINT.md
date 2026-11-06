# DocAgent — Document Intelligence Engine Architecture & Implementation Blueprint

**Document Reference:** `docs/blueprint/DOCUMENT_INTELLIGENCE_ENGINE_BLUEPRINT.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Date:** 2026-11-06 (Revised)  
**Status:** Approved Architectural Blueprint  
**Baseline Git Commits:** `3c8976f` (Baseline), `ffd695d` (Model Layer), `90f068b` (Audit Report), `6a7c83b` (Current Documentation Commit)  
**Target Hardware:** Apple Silicon MacBook Air M5, 16 GB Unified Memory (Local-First, Zero-Budget)

---

## Executive Overview

DocAgent has achieved a hardened, verified foundation:
1. **Model Layer:** Centralized Ollama runtime, 3-tier capability validation (`SMOKE_TESTED`, `BENCHMARKED`, `PRODUCTION_APPROVED`), single-heavy-model unified memory safety, and empirical benchmarks on Qwen 2.5 7B, Qwen 2.5 3B, and Gemma 3 4B.
2. **Governed Infrastructure:** Bounded `AgentCore` execution loop, permission-brokered tools, task lifecycle state machine, SQLite transactional persistence, and Graphify AST code intelligence.
3. **Extraction & Reconstructed View:** Native PDFium parsing, vector ruling line layout analysis, enhanced 2D table reconstruction, multi-processor reconciliation, and page-by-page synchronized workspace viewer.

This refined blueprint establishes the next major capability: **a general-purpose autonomous Document Intelligence Engine**.

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture--deep-immutability) through [ADR-0033](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0033-lossless-cdo-migration-and-strict-asymmetric-downgrade-governance), the architecture enforces:
- **Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2):** Separates Source Evidence (Layer A), Reconstructed Document (Layer B), Derived Data (Layer C), and Domain Interpretation (Layer D). Rejecting hardcoded domain structures preserves universal applicability across financial, legal, technical, and regulatory documents.
- **Deep Immutability & Typed Cell States:** Universal `tuple[T, ...]` sequences, frozen Pydantic models, and explicit `CellState` states (`BLANK_CONFIRMED`, `POPULATED`, `UNKNOWN`, `UNMAPPED`, `EXTRACTION_FAILED`).
- **Workflow Engine Compiled into Agent Core:** Workflow templates are compiled into `AgentCore` `TaskPlan` DAGs, reusing existing task governance without duplicating runtimes or loops.
- **Dimension-Specific Active QA Gatekeeper:** Evaluates six independent quality dimensions with configurable policy thresholds and bounded escalation. Decouples deterministic evaluation from workflow orchestration.
- **Strict Faithful Extraction vs Reasoning Boundary:** Faithful reconstruction represents source truth deterministically without LLM intervention; reasoning runs downstream over verified evidence without mutating original text.
- **Protected Workspace UX:** Left pane original PDF; right pane faithful reconstructed document page by default, with bidirectional coordinate clicking.

---

## 1. Capability Inventory & Discrepancy Audit

Before finalizing this blueprint, an exhaustive audit compared previous claims against actual implementations in the repository:

### 1.1 Discrepancy Audit Matrix

| Subsystem / Component | Blueprint Claim vs Actual Codebase Status | Audit Classification | Architectural Resolution |
| :--- | :--- | :---: | :--- |
| **Ingestion & Modality** (`ingestion/`, `identification/`) | Claim: Formats, hashes, and modality detected.<br>Codebase: `IngestionService` and `FileFormatDetector` implement SHA-256, MIME, and `DocumentModality` (`DIGITAL`, `SCANNED`, `MIXED`). | **VERIFIED** | Direct reuse without modification. |
| **Native Vector Parsing** (`parsing/native_pdf.py`) | Claim: PDFium vector parser extracts text, bboxes, and vector lines.<br>Codebase: Fully verified in unit and integration tests. | **VERIFIED** | Direct reuse without modification. |
| **Layout & Ruling Lines** (`layout/visual_layout_engine.py`) | Claim: Computes margins, columns, ruling lines, layout regions.<br>Codebase: Fully verified; added `from_yaml()` loader for external config. | **VERIFIED** | Direct reuse without modification. |
| **Enhanced Table Reconstructor** (`tables/enhanced_reconstructor.py`) | Claim: 2D grid reconstructor combining lines and alignment.<br>Codebase: Fully verified; supports spanning and baseline clustering. | **VERIFIED** | Direct reuse; cell model extended to CDO v1.2 with `CellState`. |
| **CDO Assembly vs CDO Transformer** (`document_understanding/service.py` vs `transformation/transformer.py`) | Claim: Blueprint previously referred to `CDOTransformer` as creating CDO from extraction.<br>Codebase: `DocumentUnderstandingService.build_canonical_document()` actually assembles CDO; `CDOTransformer` exports CDO to JSON/Markdown. | **PARTIALLY VERIFIED (Naming Refined)** | Clarified roles: `DocumentUnderstandingService` assembles CDO; `CDOTransformer` handles downstream export. |
| **Domain Coupling in Core CDO** (`canonical_document/models.py`) | Claim: Blueprint draft suggested embedding `LegalClauseNode` in `DocumentStructure`.<br>Codebase: Core CDO v1.1.0 is domain-neutral; hardcoding legal clauses violates domain neutrality. | **INCORRECT (Architectural Gap Closed)** | Refined via ADR-0027: Domain-neutral 4-layer CDO using `DomainAnnotation` container; zero hardcoded domain models in core CDO. |
| **Workflow Engine** (`src/docagent/workflows/`) | Claim: Reusable N8N-style workflow pipeline.<br>Codebase: Directory contains only `__init__.py` stub; `DocumentIntelligencePipeline` is a fixed stage list. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0028: WorkflowEngine designed as declarative DAG compiler targeting `AgentCore` `TaskPlan`. |
| **Active QA Gatekeeper** (`validation/`) | Claim: Active quality gates driving escalation.<br>Codebase: `LayeredDocumentValidator` and `PageFidelityValidator` generate passive audit reports; no active escalation gatekeeper exists. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0029: `ActiveQualityAssuranceGate` with 6 dimension gates and bounded escalation. |
| **Domain Knowledge Base** (`knowledge_base/`) | Claim: Curated domain knowledge.<br>Codebase: Subdirectories exist, but only `knowledge_template.yaml` is present; no active domain YAMLs. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0031: Standardized knowledge metadata schema; domain knowledge populated in Phase 4. |
| **Model Gateway & Safety** (`models/`) | Claim: Ollama inference, single-heavy-model safety, 3-tier capability validation.<br>Codebase: Fully audited and verified in commit `ffd695d`. | **VERIFIED** | Direct reuse without modification. |

---

## 2. Refined Domain-Neutral CDO Architecture (v1.2.0)

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture--deep-immutability) and [ADR-0032](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0032-comprehensive-table-cell-state-semantics-and-grid-integrity), the CDO is structured into four domain-neutral, deeply immutable layers:

```mermaid
flowchart TB
    subgraph CDO ["Canonical Document Object (CDO v1.2.0)"]
        direction TB
        
        subgraph LA ["Layer A: Source Evidence Layer (Deeply Immutable)"]
            EF["EvidenceFragment<br>• evidence_id: str<br>• page_number: int<br>• raw_text: str (exact casing, whitespace)<br>• bbox: BoundingBox (72 DPI pt)<br>• word_boxes: tuple[WordBox, ...]<br>• processor_name / version / method<br>• confidence: float<br>• uncertainty_flags: tuple[str, ...]"]
        end

        subgraph LB ["Layer B: Reconstructed Document Layer (Deeply Immutable)"]
            DP["CDOPage (margins, columns, geometry)"]
            DSE["DocumentSequenceElement<br>• element_id, type, reading_order<br>• heading_level, raw_text, bbox<br>• evidence_refs: tuple[str, ...]"]
            DT["CDOTable<br>• table_id, rows, cols, headers<br>• cells: tuple[CDOTableCell, ...]<br>• validate_grid_geometry()"]
            DTC["CDOTableCell<br>• row_idx, col_idx, row_span, col_span<br>• state: CellState (POPULATED, BLANK_CONFIRMED, ...)<br>• raw_text: str (un-normalized)<br>• is_merged: bool, bbox, evidence_refs"]
        end

        subgraph LC ["Layer C: Derived Data Layer"]
            NV["NormalizedValue<br>• value_id, value_type (NUMERIC, MONETARY, DATE)<br>• normalized_number, currency, unit, standardized_date<br>• status: EXTRACTED / CALCULATED / INFERRED<br>• evidence_refs: tuple[str, ...]"]
            EE["ExtractedEntity / EntityRelationship"]
        end

        subgraph LD ["Layer D: Domain Interpretation Layer"]
            DA["DomainAnnotation (Generic Typed Container)<br>• annotation_id: str<br>• domain: 'legal' | 'financial' | 'corporate'<br>• annotation_type: 'legal_clause' | 'balance_sheet_equation'<br>• target_element_ids: tuple[str, ...]<br>• evidence_refs: tuple[str, ...]<br>• status: VerificationStatus<br>• payload: dict[str, Any] (domain schema)"]
            IR["InconsistencyReport<br>• description, severity, conflicting_element_ids"]
        end

        LA --> LB
        LA --> LC
        LB --> LD
        LC --> LD
    end
```

### Layer Responsibilities & Immutability Contracts
1. **Layer A (Source Evidence Layer):** Records every raw string fragment, exact casing, punctuation, line breaks, 72 DPI bounding boxes, extraction engine, and processor version. Identifies unreadable/ambiguous regions via `uncertainty_flags`. Deeply immutable (`tuple[WordBox, ...]`).
2. **Layer B (Reconstructed Document Layer):** Domain-neutral physical and logical page reconstruction. Preserves multi-column reading order, headings, paragraphs, lists, and full table grids with typed `CellState`. Deeply immutable (`tuple[CDOTableCell, ...]`).
3. **Layer C (Derived Data Layer):** Parsed facts, normalized numbers (e.g. `28871.0`), standard currencies (`INR`), ISO dates, and entity mentions. Every derived value references one or more Layer A `evidence_id`s. Raw text is never overwritten.
4. **Layer D (Domain Interpretation Layer):** Generic typed annotation container (`DomainAnnotation`). Legal clause hierarchies, financial balance sheet equations, accounting ratio checks, risk flags, and cross-section inconsistencies attach as typed annotations referencing Layer B element IDs and Layer A evidence IDs.

---

## 3. Workflow Engine Contract (Agent Core DAG Compiler)

In accordance with [ADR-0028](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags), the Workflow Engine is implemented strictly as a **declarative DAG compiler**, eliminating duplicate runtimes:

```mermaid
flowchart LR
    YAML[Workflow YAML Template] --> WFE[WorkflowEngine Compiler]
    INPUTS[Document Path + Parameters] --> WFE
    PRE[Pre-flight Inspection] --> WFE
    
    WFE --> EXP[1. Variable Resolution]
    EXP --> COND[2. Condition Evaluation]
    COND --> MAP[3. Page Map-Reduce Expansion]
    MAP --> VAL[4. Kahn's DAG Cycle Check]
    VAL --> TP[AgentCore TaskPlan]
    
    TP --> AR[AgentRuntime / TaskManager]
    AR <--> PB[PermissionBroker]
    AR <--> SQL[(SQLite Task Repository)]
```

### Reused vs Extended Agent Core Infrastructure
- **Reused Without Modification:** [`TaskManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent/core.py#L45) (state machine transitions), [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent/runtime.py#L35) (bounded loop, retry limits, crash recovery), [`PlanValidator`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent/core.py) (Kahn's algorithm DAG validation), [`PermissionBroker`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent/core.py) (permission checks), and [`SQLiteTaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py#L215) (atomic checkpoints).
- **New / Extended:** `WorkflowEngine` (consumes declarative YAML templates and compiles them into `TaskPlan` instances) and `WorkflowStepAdapter` (bridges plan step operations to governed tools).

---

## 4. Active Quality Assurance & Quality Dimension Gates

In accordance with [ADR-0029](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0029-dimension-specific-quality-gates-with-configurable-policy-thresholds-and-decoupled-orchestration), quality assurance operates as an active decision gate with six independent dimension checks.

> [!IMPORTANT]
> **Policy Threshold Classification:**
> The threshold values listed below are **configurable initial policy values** externalized in `config/quality_gates.yaml`. They represent gating baselines subject to empirical ground-truth calibration, not validated production guarantees.

### 4.1 Detailed Quality Dimensions Matrix

| Quality Dimension | Metric Definition & Formula | Measurement Methodology | Applicable Processors | Nature | Critical Failure Conditions | Escalation Target | Human-Review Conditions | Calibration Requirement |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Content Completeness** | Recall of extractable text tokens vs raw OCR stream: $\frac{\|T_{\text{reconstructed}} \cap T_{\text{source}}\|}{\|T_{\text{source}}\|}$ | Token-level Jaccard & character recall against raw raster OCR | Native PDF, Surya OCR, Tesseract | Deterministic | Recall $< 90.0\%$ (critical text lost) | Escalate Native PDF $\to$ Surya OCR | Unresolved text loss in financial/legal sections | Tokenizer alignment across hyphenated/split words |
| **2. Reading Order Coherence** | Monotonicity of sequence elements: Kendall's rank correlation $\tau$ against topological 2D layout | Pairwise ordering violation count across columns and sections | Native Layout, Surya Layout | Deterministic | $\tau < 0.80$ (severe column interleaving) | Escalate heuristic sorting $\to$ Surya Layout Model | Inverted narrative blocks in multi-column contracts | Reading sequence ground-truth on 2-column & 3-column PDFs |
| **3. Structural Reconstruction** | Hierarchical preservation of headings, lists, tables, figures | Tree-depth preservation & parent-child heading containment | All layout engines | Deterministic | Level-1 heading treated as body prose; dropped tables | Escalate rule-based $\to$ Visual Layout Engine | Missing table or section structure | Heading style font-size threshold calibration |
| **4. Table Geometry & Cell Integrity** | Full compliance with the 5 Geometric Rules (ADR-0032) & 0 overlapping cells | `CDOTable.validate_grid_geometry()` | Enhanced Table Reconstructor, Surya Tables | Deterministic | Cell collision, negative span, unaccounted grid slots | Escalate ruling lines $\to$ ML table transformer | Presence of `UNMAPPED` or `EXTRACTION_FAILED` cells | Benchmark against sparse and merged balance sheets |
| **5. Source Evidence Mapping** | Percentage of reconstructed sequence elements with valid Layer A evidence refs | URI resolution check: $\frac{\|E_{\text{mapped}}\|}{\|E_{\text{total}}\|} == 1.0$ | All parsers | Deterministic | Any sequence element lacks valid bounding box or evidence ID | Escalate to spatial nearest-neighbor aligner | Citation or entity cannot trace to original PDF points | Coordinate space normalization (72 DPI points) |
| **6. Extraction Confidence & Ambiguity** | Model word probability & absence of unflagged ambiguous tokens | Minimum token confidence score & count of unflagged low-confidence tokens | OCR Engines, Model Gateway | Probabilistic | Mean word confidence $< 0.60$ | Escalate Native $\to$ Surya 2.5 $\to$ Gemma 3 4B | Skewed scans, handwriting, or heavy background noise | ROC curve tuning across degraded scans |

### 4.2 Non-Overridability of Critical Failures
Under no circumstances may a high aggregate score override a critical failure in Table Geometry (Gate 4), Source Mapping (Gate 5), or Content Completeness (Gate 1). Any critical dimension failure immediately triggers an `ESCALATE` or `PAUSE_FOR_HUMAN_REVIEW` outcome.

### 4.3 Decoupling Evaluation from Orchestration
- **QA Evaluator:** Pure functional component that evaluates extraction artifacts and returns a structured `GateEvaluation` object. Contains zero retry loops or state mutations.
- **QA Orchestration:** Handled via existing `AgentCore` and `AgentRuntime` task step transitions. When a gate returns `ESCALATE`, the workflow compiler schedules the designated fallback task step. When it returns `PAUSE_FOR_HUMAN_REVIEW`, the task transitions to `TaskStatus.WAITING_FOR_APPROVAL`.

---

## 5. Faithful Reconstruction vs Document Reasoning Boundary

In accordance with [ADR-0030](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding), the system enforces a strict unidirectional contract:

```
┌─────────────────────────────────────────────────────────────┐
│  Contract 1: Faithful Reconstruction                        │
│  - Deterministic parsing (PDFium, Layout Engine, Tables)    │
│  - Zero summarisation, normalization, or grammar fixing     │
│  - Exact original casing, punctuation, and cell states      │
│  - Strictly executable WITHOUT an LLM                       │
│  - Authoritative source for Left-Right Workspace view       │
└──────────────────────────────┬──────────────────────────────┘
                               │ (Read-Only Input)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│  Contract 2: Document Understanding & Reasoning             │
│  - Classification, financial analysis, legal interpretation │
│  - Operates downstream over verified CDO                    │
│  - Strictly prohibited from mutating faithful reconstruction│
│  - Anchors all findings to Layer A evidence IDs             │
│  - Distinguishes facts, calculations, and unverified claims │
└─────────────────────────────────────────────────────────────┘
```

---

## 6. Protection of Document Workspace UX

The Document Intelligence Engine preserves all existing Document Workspace contracts:
- **Left Pane:** Original document PDF rendered via `PDFViewer.tsx`.
- **Right Pane:** Reconstructed document page rendered via `ExtractedContent.tsx` as the **default view**.
- **Page-by-Page Synchronization:** Page N on the left corresponds to Page N on the right.
- **Structural Preservation:** Preserves headings, paragraphs, tables, rows, columns, blank cells, merged cells, lists, footnotes, and reading order.
- **Bidirectional Coordinate Mapping:** Clicking an extracted element or citation navigates to and highlights the corresponding bounding box in the original PDF.
- **Secondary Diagnostics:** Technical metadata, processing plans, and layout overlays remain secondary inspection tabs.
- **Zero AI Replacement:** No summary, interpretation, or Markdown dump may replace the faithful reconstructed page.

---

## 7. Master Document Intelligence Roadmap

The master product roadmap spans seven structured, sequentially verifiable phases:

```
+---------------------------------------------------------------------------------------------------------+
| Phase 1A: Canonical Document Object (CDO v1.2) Core Schema & Deep Immutability                           |
| Deliverables: 4-layer Pydantic models, tuple collections, CellState enum, migration adapter, unit tests |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 1B: Document Understanding Service Integration & Reconstruction Pipeline                          |
| Deliverables: Refactor DocumentUnderstandingService to emit CDO v1.2; wire Layer A evidence tracing     |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 2A: Active Quality Assurance Evaluator & Deterministic Decision Contract                          |
| Deliverables: Pure QA Evaluator, 6 dimension metrics, GateEvaluation model, policy YAML configuration   |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 2B: Declarative Workflow Compiler & AgentCore DAG Execution                                       |
| Deliverables: Workflow YAML compiler targeting TaskPlan, Map-Reduce expansion, SQLite checkpointing     |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 3: Intelligent Processing Planner & Multi-Modal Routing                                           |
| Deliverables: Modality probing, ruling line heuristics, processor router, single-depth escalation       |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 4: Grounded Domain Reasoning Subsystems                                                           |
| Deliverables:                                                                                           |
| - Phase 4A: Financial Statement Analysis & Equation Balance Solvers (Ind AS Schedule III)               |
| - Phase 4B: Legal Document Analysis & Clause Hierarchy Extraction                                       |
| - Phase 4C: Cross-Section Inconsistency Detection & Multi-Document Comparison                           |
+---------------------------------------------------------------------------------------------------------+
                                                     |
                                                     v
+---------------------------------------------------------------------------------------------------------+
| Phase 5: Grounded Document Q&A & Document Intelligence Engine Facade                                    |
| Deliverables: DocumentIntelligenceEngine facade, evidence-anchored Q&A, comprehensive E2E benchmarks    |
+---------------------------------------------------------------------------------------------------------+
```
