# DocAgent — Document Intelligence Engine Architecture & Implementation Blueprint

**Document Reference:** `docs/blueprint/DOCUMENT_INTELLIGENCE_ENGINE_BLUEPRINT.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Date:** 2026-11-06 (Revised)  
**Status:** Approved Architectural Blueprint  
**Baseline Git Commits:** `3c8976f` (Baseline), `ffd695d` (Model Layer), `90f068b` (Audit Report), `8f24fda` (Draft Blueprint)  
**Target Hardware:** Apple Silicon MacBook Air M5, 16 GB Unified Memory (Local-First, Zero-Budget)

---

## Executive Overview

DocAgent has achieved a hardened, verified foundation:
1. **Model Layer:** Centralized Ollama runtime, 3-tier capability validation (`SMOKE_TESTED`, `BENCHMARKED`, `PRODUCTION_APPROVED`), single-heavy-model unified memory safety, and empirical benchmarks on Qwen 2.5 7B, Qwen 2.5 3B, and Gemma 3 4B.
2. **Governed Infrastructure:** Bounded `AgentCore` execution loop, permission-brokered tools, task lifecycle state machine, SQLite transactional persistence, and Graphify AST code intelligence.
3. **Extraction & Reconstructed View:** Native PDFium parsing, vector ruling line layout analysis, enhanced 2D table reconstruction, multi-processor reconciliation, and page-by-page synchronized workspace viewer.

This refined blueprint establishes the next major capability: **a general-purpose autonomous Document Intelligence Engine**.

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture) through [ADR-0031](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0031-domain-knowledge-governance-via-declarative-schema), the architecture enforces:
- **Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2):** Separates Source Evidence (Layer A), Reconstructed Document (Layer B), Derived Data (Layer C), and Domain Interpretation (Layer D). Rejecting hardcoded domain structures preserves universal applicability across financial, legal, technical, and regulatory documents.
- **Workflow Engine Compiled into Agent Core:** Workflow templates are compiled into `AgentCore` `TaskPlan` DAGs, reusing existing task governance without duplicating runtimes or loops.
- **Dimension-Specific Active QA Gatekeeper:** Evaluates six independent quality dimensions with bounded escalation, ensuring high prose completeness cannot conceal a dropped financial metric or invalid citation.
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
| **Enhanced Table Reconstructor** (`tables/enhanced_reconstructor.py`) | Claim: 2D grid reconstructor combining lines and alignment.<br>Codebase: Fully verified; supports spanning and baseline clustering. | **VERIFIED** | Direct reuse; cell model extended to CDO v1.2. |
| **CDO Assembly vs CDO Transformer** (`document_understanding/service.py` vs `transformation/transformer.py`) | Claim: Blueprint previously referred to `CDOTransformer` as creating CDO from extraction.<br>Codebase: `DocumentUnderstandingService.build_canonical_document()` actually assembles CDO; `CDOTransformer` exports CDO to JSON/Markdown. | **PARTIALLY VERIFIED (Naming Refined)** | Clarified roles: `DocumentUnderstandingService` assembles CDO; `CDOTransformer` handles downstream export. |
| **Legal Clause in Core CDO** (`canonical_document/models.py`) | Claim: Blueprint draft suggested embedding `LegalClauseNode` in `DocumentStructure`.<br>Codebase: Core CDO v1.1.0 is domain-neutral; hardcoding legal clauses violates domain neutrality. | **INCORRECT (Architectural Gap Closed)** | Refined via ADR-0027: Domain-neutral 4-layer CDO using `DomainAnnotation` container; zero hardcoded domain models in core CDO. |
| **Workflow Engine** (`src/docagent/workflows/`) | Claim: Reusable N8N-style workflow pipeline.<br>Codebase: Directory contains only `__init__.py` stub; `DocumentIntelligencePipeline` is a fixed stage list. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0028: WorkflowEngine designed as declarative DAG compiler targeting `AgentCore` `TaskPlan`. |
| **Active QA Gatekeeper** (`validation/`) | Claim: Active quality gates driving escalation.<br>Codebase: `LayeredDocumentValidator` and `PageFidelityValidator` generate passive audit reports; no active escalation gatekeeper exists. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0029: `ActiveQualityAssuranceGate` with 6 dimension gates and bounded escalation. |
| **Domain Knowledge Base** (`knowledge_base/`) | Claim: Curated domain knowledge.<br>Codebase: Subdirectories exist, but only `knowledge_template.yaml` is present; no active domain YAMLs. | **UNVERIFIED (Actual Gap)** | Refined via ADR-0031: Standardized knowledge metadata schema; domain knowledge populated in Phase 5. |
| **Model Gateway & Safety** (`models/`) | Claim: Ollama inference, single-heavy-model safety, 3-tier capability validation.<br>Codebase: Fully audited and verified in commit `ffd695d`. | **VERIFIED** | Direct reuse without modification. |

---

## 2. Refined Domain-Neutral CDO Architecture (v1.2.0)

In accordance with [ADR-0027](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture), the CDO is structured into four domain-neutral, decoupled layers:

```mermaid
flowchart TB
    subgraph CDO ["Canonical Document Object (CDO v1.2.0)"]
        direction TB
        
        subgraph LA ["Layer A: Source Evidence Layer (Immutable)"]
            EF["EvidenceFragment<br>• evidence_id: str<br>• page_number: int<br>• raw_text: str (exact casing, whitespace, punctuation)<br>• bbox: BoundingBox (72 DPI pt)<br>• word_boxes: list[WordBox]<br>• processor_name / version / method<br>• confidence: float<br>• uncertainty_flags: list[str]"]
        end

        subgraph LB ["Layer B: Reconstructed Document Layer (Immutable)"]
            DP["CDOPage (margins, columns, geometry)"]
            DSE["DocumentSequenceElement<br>• element_id, type, reading_order<br>• heading_level, raw_text, bbox<br>• evidence_refs: list[str]"]
            DT["CDOTable<br>• table_id, rows, cols, headers<br>• cells: list[CDOTableCell]"]
            DTC["CDOTableCell<br>• row_idx, col_idx, row_span, col_span<br>• raw_text: str (un-normalized)<br>• is_blank: bool (blanks preserved)<br>• is_merged: bool, bbox, evidence_refs"]
        end

        subgraph LC ["Layer C: Derived Data Layer"]
            NV["NormalizedValue<br>• value_id, value_type (NUMERIC, MONETARY, DATE)<br>• normalized_number, currency, unit, standardized_date<br>• status: EXTRACTED / CALCULATED / INFERRED<br>• evidence_refs: list[str]"]
            EE["ExtractedEntity / EntityRelationship"]
        end

        subgraph LD ["Layer D: Domain Interpretation Layer"]
            DA["DomainAnnotation (Generic Typed Container)<br>• annotation_id: str<br>• domain: 'legal' | 'financial' | 'corporate'<br>• annotation_type: 'legal_clause' | 'balance_sheet_equation'<br>• target_element_ids: list[str]<br>• evidence_refs: list[str]<br>• status: VerificationStatus<br>• payload: dict[str, Any] (domain schema)"]
            IR["InconsistencyReport<br>• description, severity, conflicting_element_ids"]
        end

        LA --> LB
        LA --> LC
        LB --> LD
        LC --> LD
    end
```

### Layer Responsibilities
1. **Layer A (Source Evidence Layer):** Records every raw string fragment, exact casing, punctuation, line breaks, 72 DPI bounding boxes, extraction engine, and processor version. Identifies unreadable/ambiguous regions via `uncertainty_flags`. Immutable.
2. **Layer B (Reconstructed Document Layer):** Domain-neutral physical and logical page reconstruction. Preserves multi-column reading order, headings, paragraphs, lists, and full table grids. Blank cells are explicitly preserved (`is_blank=True`), and merged spans (`col_span`, `row_span`) are preserved. Immutable.
3. **Layer C (Derived Data Layer):** Parsed facts, normalized numbers (e.g. `28871.0`), standard currencies (`INR`), ISO dates, and entity mentions. Every derived value references one or more Layer A `evidence_id`s. Raw text is never overwritten.
4. **Layer D (Domain Interpretation Layer):** Generic typed annotation container (`DomainAnnotation`). Legal clause hierarchies, financial balance sheet equations, accounting ratio checks, risk flags, and cross-section inconsistencies attach as typed annotations referencing Layer B element IDs and Layer A evidence IDs.

### Immutability & Provenance Contract
- All models configure Pydantic `frozen=True`.
- Re-processing or escalating a page creates a new monotonic CDO revision (`rev_1` -> `rev_2`), persisting the prior revision as an immutable artifact in `data/processed/{doc_id}/cdo_rev_{N}.json`.
- Complete provenance is maintained from byte-level coordinates to final analytical assertions.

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
- **Reused Without Modification:** [`TaskManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/task_manager/manager.py#L30) (state machine transitions), [`AgentRuntime`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/runtime/runtime.py#L88) (bounded loop, retry limits, crash recovery), [`PlanValidator`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/planning/planner.py#L32) (Kahn's algorithm DAG validation), [`PermissionBroker`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_core/permissions/broker.py) (permission checks), and [`SQLiteTaskRepository`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py#L215) (atomic checkpoints).
- **New / Extended:** `WorkflowEngine` (consumes declarative YAML templates and compiles them into `TaskPlan` instances) and `WorkflowStepAdapter` (bridges plan step operations to governed tools).

### Execution Semantics
- **Sequential Execution:** Steps with direct dependencies execute in strict order.
- **Conditional Branching:** Steps with conditions evaluate boolean expressions; steps evaluating to `False` transition to `StepStatus.SKIPPED` without halting the pipeline.
- **Page-Level Map-Reduce:** Page extraction steps run independently (Map) up to available CPU cores, while heavy AI inferences pass through [`ResourceManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/resource_manager.py#L32) ensuring strict single-heavy-model concurrency (`max_concurrent_requests: 1`). The Reduce step aggregates outputs into the CDO.
- **Crash Recovery:** `AgentRuntime.resume_task()` reads completed step outputs from SQLite and resumes from the first uncompleted step without re-executing completed work.
- **Human Approval Checkpoints:** Steps requiring review transition the task to `TaskStatus.WAITING_FOR_APPROVAL`, safely exiting the execution loop without holding locks until approved via API.
- **Reproducibility Manifest:** Every execution immutably logs template hash, config hash, document content hash, CDO schema version, execution ID, and timestamps.

---

## 4. Active Quality Assurance & Bounded Escalation

In accordance with [ADR-0029](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0029-dimension-specific-quality-gates-with-bounded-escalation), quality assurance operates as an active decision gate with six independent dimension checks:

```mermaid
flowchart TD
    CDO[Assembled CDO Page] --> QAG[ActiveQualityAssuranceGate]
    
    subgraph GATES ["6 Independent Quality Gates"]
        G1[1. Content Completeness >= 0.95]
        G2[2. Reading Order Kendall's tau >= 0.90]
        G3[3. Structural Preservation >= 0.90]
        G4[4. Table Geometry & Cell Fidelity == 1.0]
        G5[5. Source Mapping Coverage == 1.0]
        G6[6. Extraction Confidence >= 0.70 & Ambiguity == 0]
    end
    
    QAG --> GATES
    
    GATES -- All Gates Satisfied --> PASS[PASS: Proceed to Reasoning]
    GATES -- Recoverable Deficiency --> ESC[ESCALATE: Bounded Processor Escalation]
    GATES -- Unresolved Critical Error --> PAUSE[PAUSE_FOR_HUMAN_REVIEW: WAITING_FOR_APPROVAL]
    GATES -- Fatal Format Corruption --> FAIL[FAIL: Terminal Extraction Failure]
    
    ESC --> NATIVE_TO_TESS[Native -> Tesseract OCR]
    ESC --> TESS_TO_SURYA[Tesseract -> Surya 2.5 OCR]
    ESC --> UNRULED_TO_VLM[Un-ruled Table -> Gemma 3 4B Multimodal]
```

### Escalation Bounds
- **Maximum Escalation Depth:** Exactly 1 per page. Once escalated, a page cannot be escalated a second time, preventing infinite processing loops.
- **No Masking of Critical Failures:** High overall prose completeness (e.g. 0.98) cannot override a failed Table Fidelity or Source Mapping check.
- **Disclosure of Ambiguity:** Degraded or unreadable regions are explicitly marked with `UNVERIFIED` status and flagged in `uncertainty_flags` rather than being silently synthesized.

---

## 5. Faithful Reconstruction vs Document Reasoning Boundary

In accordance with [ADR-0030](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding), the system enforces a strict unidirectional contract:

```
┌─────────────────────────────────────────────────────────────┐
│  Contract 1: Faithful Reconstruction                        │
│  - Deterministic parsing (PDFium, Layout Engine, Tables)    │
│  - Zero summarisation, normalization, or grammar fixing     │
│  - Exact original casing, punctuation, and blank cells      │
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

## 6. Domain Knowledge Base Governance

In accordance with [ADR-0031](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md#adr-0031-domain-knowledge-governance-via-declarative-schema), all domain resources in `knowledge_base/` must conform to the reusable metadata schema defined in `knowledge_template.yaml`:

```yaml
knowledge_resource:
  id: "kb-ind-as-schedule-iii-v1"
  title: "Ind AS Schedule III Division II Presentation Standards"
  version: "1.0.0"
  status: "active"  # active | superseded | draft

  governance:
    authority: "Ministry of Corporate Affairs (MCA) / ICAI"
    jurisdiction: "IN"
    effective_date: "2016-04-01"
    superseded_by: null
    reviewed_at: "2026-10-30"
    verification_status: "VERIFIED"    # VERIFIED | UNVERIFIED | PROVISIONAL

  domain: "accounting"  # accounting | legal | corporate | financial | investment
  topic: "balance_sheet_presentation"
  applicability:
    document_types: ["annual_report", "financial_statement"]
    document_subtypes: ["standalone_results", "consolidated_results"]

  classification: "mandatory"          # mandatory | advisory | illustrative
  confidence: 1.0

  rules:
    - rule_id: "RULE-BS-01"
      name: "Balance Sheet Accounting Equation"
      specification: "Total Assets == Total Equity and Liabilities"
      severity: "CRITICAL"
```
No unverified legal or regulatory claims are populated during this refinement phase; generic modules load these definitions dynamically.

---

## 7. Protection of Document Workspace UX

The Document Intelligence Engine preserves all existing Document Workspace contracts:
- **Left Pane:** Original document PDF rendered via `PDFViewer.tsx`.
- **Right Pane:** Reconstructed document page rendered via `ExtractedContent.tsx` as the **default view**.
- **Page-by-Page Synchronization:** Page N on the left corresponds to Page N on the right.
- **Structural Preservation:** Preserves headings, paragraphs, tables, rows, columns, blank cells, merged cells, lists, footnotes, and reading order.
- **Bidirectional Coordinate Mapping:** Clicking an extracted element or citation navigates to and highlights the corresponding bounding box in the original PDF.
- **Secondary Diagnostics:** Technical metadata, processing plans, and layout overlays remain secondary inspection tabs.
- **Zero AI Replacement:** No summary, interpretation, or Markdown dump may replace the faithful reconstructed page.

---

## 8. Revised 7-Milestone Implementation Roadmap

The implementation roadmap is refined into seven independently testable milestones:

```mermaid
timeline
    title DocAgent Document Intelligence Engine Roadmap
    Phase 1A : CDO Source Evidence, Provenance & Immutability : 4-Layer CDO v1.2 : TableCell Blanks : Migration Adapter
    Phase 1B : DocumentIntelligenceEngine Facade : Unified Ingestion : Pre-Flight Probing : API Integration
    Phase 2A : Intelligent Strategy Planner : Pre-Flight Heuristics : Per-Page Tool Selection : Resource Awareness
    Phase 2B : Declarative Workflow Compiler : Workflow YAML to TaskPlan : Map-Reduce : Resumption
    Phase 3 : Active QA Gates & Bounded Escalation : 6 Dimension Gates : Bounded Escalation : WAITING_FOR_APPROVAL
    Phase 4 : Grounded Domain Reasoning Subsystems : Financial Analyzer : Legal Clause Analyzer : Inconsistency Engine
    Phase 5 : Governed Knowledge Base & Final Benchmarking : Populate Knowledge YAML : E2E Validation : Deliverables
```

### Milestone Specifications

#### Phase 1A: CDO Source Evidence, Provenance & Immutability
- **Scope:** Implement 4-layer CDO v1.2.0 (`CDOSourceEvidence`, `CDOReconstructedDocument`, `CDODerivedData`, `CDOInterpretation`), `is_blank` table cell preservation, `ConfigDict(frozen=True)` immutability, revision tracking, and `CDOMigrationAdapter` for v1.1.0 records.
- **Reused Modules:** `BoundingBox`, `DocumentIdentity`, `DocumentMetadata`.
- **New Modules:** `migration.py` (legacy v1.1.0 up-converter).
- **Extended Modules:** `canonical_document/models.py`, `extraction/models.py` (`TableCell`).
- **Dependencies:** None (foundation milestone).
- **Tests:** `test_cdo_v12_models.py`, `test_cdo_legacy_migration.py`, serialization round-trip, immutability checks.
- **Acceptance Criteria:** All 796 existing tests pass; 100% blank table cells preserved; legacy CDO records load cleanly.

#### Phase 1B: DocumentIntelligenceEngine Facade
- **Scope:** Create top-level `DocumentIntelligenceEngine` facade unifying ingestion, format detection, extraction coordination, and CDO persistence.
- **Reused Modules:** `IngestionService`, `FileFormatDetector`, `DocumentExtractionService`, `DocumentUnderstandingService`.
- **New Modules:** `src/docagent/document_intelligence/engine.py`.
- **Extended Modules:** `api/service.py` (`PipelineAPIService`).
- **Dependencies:** Phase 1A.
- **Acceptance Criteria:** Unified API endpoint `POST /api/v1/documents/process` coordinates end-to-end extraction and persists CDO v1.2.

#### Phase 2A: Intelligent Strategy Planner
- **Scope:** Consolidate `PageProcessingPlanBuilder` and `IntelligentProcessorRouter` into an engine-level deterministic strategy planner. Probes modality, text density, and ruling lines to decide whether to skip OCR or invoke specialized processors.
- **Reused Modules:** `PDFModalityDetector`, `VisualLayoutEngine`, `ProcessorRouterThresholds`.
- **New Modules:** `src/docagent/document_intelligence/planning/engine_planner.py`.
- **Dependencies:** Phase 1B.
- **Acceptance Criteria:** Clean digital pages bypass OCR; complex tabular pages route to vector table reconstructor; scanned pages route to OCR.

#### Phase 2B: Declarative Workflow Compiler Using Agent Core
- **Scope:** Build `WorkflowEngine` to compile declarative workflow YAMLs into `AgentCore` `TaskPlan` DAGs. Implement page map-reduce expansion and checkpoint resumption.
- **Reused Modules:** `TaskManager`, `AgentRuntime`, `PlanValidator`, `PermissionBroker`, `SQLiteTaskRepository`.
- **New Modules:** `src/docagent/workflows/engine.py`, `WorkflowStepAdapter`.
- **Dependencies:** Phase 2A.
- **Acceptance Criteria:** Workflow executes end-to-end on test documents; pause/resume verified; crash recovery verified; zero duplicate runtimes.

#### Phase 3: Active QA Gates & Bounded Escalation
- **Scope:** Build `ActiveQualityAssuranceGate` evaluating 6 dimension gates. Implement bounded escalation (max depth 1) to secondary processors and pause for approval on unresolved errors.
- **Reused Modules:** `LayeredDocumentValidator`, `PageLevelFidelityValidator`.
- **New Modules:** `src/docagent/document_intelligence/validation/gatekeeper.py`.
- **Dependencies:** Phase 2B.
- **Acceptance Criteria:** Degraded synthetic pages escalate to secondary processors; critical table errors trigger `WAITING_FOR_APPROVAL`; zero infinite loops.

#### Phase 4: Grounded Domain Reasoning Subsystems
- **Scope:** Build `GroundedReasoningEngine` with `FinancialStatementAnalyzer` (balance sheet equation verification), `LegalClauseAnalyzer` (clause hierarchy, exceptions, liability caps), `InconsistencyDetector`, and Grounded Q&A Citation Engine.
- **Reused Modules:** `ModelGateway`, `ResourceManager`, CDO v1.2 Layer D.
- **New Modules:** `src/docagent/document_intelligence/reasoning/` (`engine.py`, `financial.py`, `legal.py`, `inconsistency.py`).
- **Dependencies:** Phase 3.
- **Acceptance Criteria:** Balance sheet equations verified on Jio Statements; legal clauses extracted on Founders' Agreement; 100% answers citation-anchored.

#### Phase 5: Governed Knowledge Base & End-to-End Validation
- **Scope:** Populate `knowledge_base/` with curated YAML knowledge definitions (`accounting/ind_as_schedule_iii.yaml`, `legal/contract_clause_taxonomy.yaml`, `corporate/annual_report_components.yaml`). Run full benchmark suite against financial, legal, and technical datasets. Update Graphify.
- **Reused Modules:** `KnowledgeBase`, all prior phases.
- **Dependencies:** Phase 4.
- **Acceptance Criteria:** 100% test pass rate across all suites; Graphify synchronized with final commit; complete autonomous document intelligence verified.

---

## 9. Verification & Git State

- **Blueprint Deliverables:**
  - [`docs/blueprint/DOCUMENT_INTELLIGENCE_ENGINE_BLUEPRINT.md`](file:///Users/anurag/Projects/DocAgent/docs/blueprint/DOCUMENT_INTELLIGENCE_ENGINE_BLUEPRINT.md) (Revised master architecture)
  - [`docs/blueprint/ARCHITECTURE_DECISIONS.md`](file:///Users/anurag/Projects/DocAgent/docs/blueprint/ARCHITECTURE_DECISIONS.md) (ADR-0027 through ADR-0031)
  - [`docs/blueprint/CDO_SCHEMA_DESIGN.md`](file:///Users/anurag/Projects/DocAgent/docs/blueprint/CDO_SCHEMA_DESIGN.md) (4-layer domain-neutral CDO v1.2 specification)
  - [`docs/blueprint/WORKFLOW_ENGINE_DESIGN.md`](file:///Users/anurag/Projects/DocAgent/docs/blueprint/WORKFLOW_ENGINE_DESIGN.md) (Workflow compiler contract targeting Agent Core)
  - [`docs/blueprint/PHASE_1A_IMPLEMENTATION_PLAN.md`](file:///Users/anurag/Projects/DocAgent/docs/blueprint/PHASE_1A_IMPLEMENTATION_PLAN.md) (Implementation-ready Phase 1A specification)
- **Git Baseline:** `8f24fda`
- **Execution Boundary Preserved:** Zero production code modified in `src/` or `frontend/`.
- **Recommendation:** **Phase 1A is fully specified, architecturally hardened, and READY FOR IMPLEMENTATION.**
