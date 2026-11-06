# DocAgent — Document Intelligence Engine Architecture & Implementation Blueprint

**Document Reference:** `docs/blueprint/DOCUMENT_INTELLIGENCE_ENGINE_BLUEPRINT.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Date:** 2026-11-06  
**Status:** Approved Architectural Blueprint  
**Baseline Git Commits:** `3c8976f` (Baseline), `ffd695d` (Model Validation), `90f068b` (Audit Report)  
**Target Hardware:** Apple Silicon MacBook Air M5, 16 GB Unified Memory (Local-First, Zero-Budget)

---

## Executive Overview

DocAgent has achieved a robust foundation:
1. **Model Layer:** Centralized Ollama runtime, 3-tier capability validation (`SMOKE_TESTED`, `BENCHMARKED`, `PRODUCTION_APPROVED`), single-heavy-model unified memory safety, and empirical benchmarks on Qwen 2.5 7B, Qwen 2.5 3B, and Gemma 3 4B.
2. **Governed Infrastructure:** Bounded `AgentCore` execution loop, permission-brokered tools, task lifecycle state machine, SQLite transactional persistence, and Graphify AST code intelligence.
3. **Extraction & Reconstructed View:** Native PDFium parsing, vector ruling line layout analysis, enhanced 2D table reconstruction, multi-processor reconciliation, and page-by-page synchronized workspace viewer.

This blueprint establishes the next major capability: **a general-purpose autonomous Document Intelligence Engine**.

Rather than relying on a collection of document-specific scripts or an uncontrolled LLM agent, this architecture delivers a **modular, reusable, deterministic-first, and evidence-grounded engine**. DocAgent ingests any document, identifies its taxonomy, plans the optimal processing strategy, executes faithful extraction without silent rewriting or loss, actively validates structural fidelity, applies grounded domain reasoning, and produces verified deliverables.

---

## 1. Current Capability Inventory

Before designing new modules, a comprehensive audit of the active codebase was performed. DocAgent already possesses substantial, production-tested capabilities:

| Subsystem | Existing Module / Component | Current Implementation Status & Capabilities |
| :--- | :--- | :--- |
| **Technical Ingestion & Identification** | `src/docagent/document_intelligence/ingestion/`<br>`src/docagent/document_intelligence/identification/` | - SHA-256 content hashing, MIME detection, byte storage.<br>- `FileFormatDetector`: classifies `DocumentModality` (`DIGITAL`, `SCANNED`, `MIXED`).<br>- Page dimension and rotation detection. |
| **Native Parsing & Geometry** | `src/docagent/document_intelligence/parsing/native_pdf.py` | - PDFium deterministic vector parsing.<br>- Extracts characters, text spans, font sizes, bounding boxes (72 DPI point coordinates).<br>- Extracts genuine vector path ruling lines (horizontal and vertical). |
| **Visual Layout & Ruling Lines** | `src/docagent/document_intelligence/layout/visual_layout_engine.py` | - Computes page margins (header/footer margins), column gutters, reading order.<br>- Categorizes layout regions (`HEADER`, `FOOTER`, `TABLE`, `PARAGRAPH`, `LIST`, `CAPTION`).<br>- Configurable thresholds via `config/document_processing/thresholds.yaml`. |
| **OCR Fallback** | `src/docagent/document_intelligence/ocr/router.py`<br>`src/docagent/document_intelligence/ocr/tesseract.py` | - Deterministic raster OCR via local Tesseract binary.<br>- Parses TSV word boxes, confidence levels, line clusters.<br>- Bounding box point coordinate projection. |
| **2D Table Reconstruction** | `src/docagent/document_intelligence/tables/enhanced_reconstructor.py` | - Multi-signal 2D grid reconstructor combining vector ruling lines and text alignment.<br>- Column X-clustering, row baseline clustering, merged cell spanning.<br>- Externalized configuration via `from_yaml()` loader. |
| **Specialized Document AI** | `src/docagent/document_intelligence/processors/` | - `SuryaAdapter` (Datalab Surya 2.5 GGUF) for layout analysis and reading order.<br>- `MarkerAdapter` for markdown and document layout extraction.<br>- `ChandraAdapter` declared and safely retained as inactive (`NOT_INSTALLED`).<br>- `MultiProcessorReconciliationLayer`: resolves conflicting processor outputs against vector ruling line anchors. |
| **Document Classification** | `src/docagent/document_intelligence/classification/` | - `TaxonomyManager`: external YAML-driven hierarchical document taxonomy.<br>- `DocumentClassifier`: deterministic keyword/preamble matching + optional LLM triage.<br>- `PageClassifier`: multi-label page classification (Financial, Legal, Narrative, Cover). |
| **Page-Level Planning** | `src/docagent/document_intelligence/planning/page_processing_planner.py`<br>`src/docagent/document_intelligence/processors/router.py` | - `PageProcessingPlanBuilder`: proposes page operations based on layout signals.<br>- `IntelligentProcessorRouter`: selects minimum necessary processor pipeline (Case A: Clean Digital, Case B: Scanned, Case C: Complex Financial). |
| **Canonical Document Representation** | `src/docagent/document_intelligence/canonical_document/models.py`<br>`src/docagent/document_intelligence/transformation/transformer.py` | - `CanonicalDocumentObject` (CDO v1.1.0): identity, metadata, classification, pages, structure, tables, figures, entities, values, validation report.<br>- `CDOTransformer`: maps raw extractions and layout regions into structured CDO. |
| **Validation & Fidelity** | `src/docagent/document_intelligence/validation/validator.py`<br>`src/docagent/document_intelligence/validation/fidelity_validator.py` | - `LayeredDocumentValidator`: source grounding, extraction integrity, semantic types, math checks.<br>- `PageFidelityReport`: 5-dimensional structural fidelity (content completeness, reading order Kendall's tau, structural preservation, table accuracy, source mapping). |
| **Model Layer & Inference** | `src/docagent/models/gateway/`<br>`src/docagent/models/registry/`<br>`src/docagent/models/providers/ollama.py` | - `ModelGateway`, `ModelRegistry`, `ModelProfile` (`local_balanced`, `local_lightweight`, `local_multimodal`).<br>- `ResourceManager`: Apple Silicon unified memory safety, strict single-heavy-model concurrency (`max_concurrent_requests: 1`), provider health caching, coordinated model switching. |
| **Agent Core & Task Engine** | `src/docagent/agent_core/task_manager/`<br>`src/docagent/agent_core/runtime/`<br>`src/docagent/agent_core/planning/` | - `TaskManager`: full task lifecycle state transitions, event recorder, SQLite persistence.<br>- `AgentRuntime`: bounded execution loop, pause/resume, limits.<br>- `PlanValidator`: DAG validation, Kahn's cycle detection. |
| **Declarative Skills** | `src/docagent/skills/engine.py`<br>`src/docagent/skills/adapters.py` | - `SkillEngine`: declarative YAML skills, variable expressions (`${inputs.foo}`), step adapters (`ToolStepAdapter`, `PipelineStepAdapter`, `ModelStepAdapter`). |
| **Document Workspace UI** | `frontend/src/App.tsx`<br>`frontend/src/components/ExtractedContent.tsx` | - Split-pane interface: Left original PDF, Right reconstructed extracted document.<br>- Page-by-page synchronized navigation, table rendering, source highlight clicking.<br>- Secondary tabs: Layout regions, Table inspector, Fidelity quality report, Raw CDO. |

---

## 2. Gap Analysis

While the underlying primitives are powerful, several critical architectural gaps prevent DocAgent from operating as a unified, autonomous Document Intelligence Engine:

1. **Absence of a Unified Document Intelligence Engine Abstraction:**
   - *Current State:* Workflows are triggered through disparate services (`PipelineAPIService`, `DocumentExtractionService`, `DocumentUnderstandingService`).
   - *Gap:* DocAgent lacks a single, authoritative `DocumentIntelligenceEngine` facade that orchestrates pre-flight inspection, planning, execution, verification, and reasoning.
2. **Disconnected Planning and Execution:**
   - *Current State:* `PageProcessingPlanBuilder` creates proposed operation lists, and `IntelligentProcessorRouter` makes processor recommendations, but neither compiles into an executable plan.
   - *Gap:* The planner must act as an active compiler: generating deterministic-first execution DAGs that selectively invoke only the necessary tools, skipping heavy OCR or specialized models on clean digital pages.
3. **Missing Reusable Workflow Engine (N8N-Style):**
   - *Current State:* `DocumentIntelligencePipeline` is a fixed linear stage list with basic condition checks. `src/docagent/workflows/` is an empty stub.
   - *Gap:* DocAgent needs a declarative, reusable workflow engine that supports sequential steps, conditional branching, page-level mapping, dependencies, retries, checkpointing, and human approval—**implemented strictly on top of `AgentCore`'s `TaskPlan` and `TaskRepository` without creating a second runtime**.
4. **Passive Validation vs Active Quality Gates:**
   - *Current State:* `LayeredDocumentValidator` and `PageFidelityReport` generate descriptive validation reports after extraction finishes.
   - *Gap:* Validation must act as an active quality gate. If fidelity, table cell accuracy, or OCR confidence falls below configured thresholds, the engine must autonomously trigger bounded escalation (e.g. re-running ambiguous pages through Surya OCR) or pause for human approval.
5. **Faithful Extraction Separation (Zero-Normalization Guarantee):**
   - *Current State:* Some transformation steps normalize values or strip empty cells during extraction.
   - *Gap:* The architecture must enforce a strict, immutable boundary between:
     - **Extracted Content (Original):** Zero grammar correction, zero normalization, blank cells preserved, exact original case and punctuation, precise bounding boxes.
     - **Interpreted Layer (Derived):** Normalized numbers, standardized currencies, ISO dates, entity resolution.
6. **Domain-Specific Reasoning Subsystems:**
   - *Current State:* Document chat performs basic LLM prompt completion with text context.
   - *Gap:* Autonomous document intelligence requires structured, domain-specific reasoning engines:
     - *Financial Analyzer:* Balance sheet equation verification, note-to-table cross-reconciliation, variance analysis.
     - *Legal Analyzer:* Clause hierarchy extraction, exception extraction, liability cap calculation, dispute resolution identification.
     - *Inconsistency Detector:* Identifies discrepancies between text narrative, tables, and footnotes across pages.
     - *Document Comparator:* Structural and textual diff between versions.
     - *Citation Engine:* Every assertion strictly anchored to `(page, bbox, element_id)`.
7. **Empty Knowledge Base:**
   - *Current State:* `knowledge_base/` contains directories (`accounting/`, `legal/`, `corporate/`, `financial/`) but only a template file.
   - *Gap:* Curated, declarative YAML knowledge definitions are needed so that generic reasoning components load domain rules dynamically rather than having hardcoded rules.

---

## 3. Proposed Logical Architecture

The Document Intelligence Engine is structured into 8 modular, decoupled layers:

```mermaid
flowchart TB
    subgraph INGEST ["1. Ingestion & Pre-Flight"]
        SRC[Document File] --> DIS[Document Ingestion Service]
        DIS --> FFD[File Format & Modality Detector]
        FFD --> PRE[Pre-Flight Layout & Quality Prober]
    end

    subgraph PLAN ["2. Intelligent Strategy Planner"]
        PRE --> TAX[Taxonomy Classifier]
        TAX --> IPP[Intelligent Processing Planner]
        IPP --> WFC[Workflow Compiler]
    end

    subgraph RUNTIME ["3. Autonomous Workflow Engine (Agent Core)"]
        WFC --> TP[TaskPlan DAG]
        TP --> AR[AgentRuntime / TaskManager]
        AR <--> PB[PermissionBroker]
        AR <--> TR[(SQLite Task Repository)]
    end

    subgraph EXTRACT ["4. Faithful Extraction & Multi-Processor Layer"]
        AR --> NPP[Native PDFium Vector Parser]
        AR --> VLE[Visual Layout Engine]
        AR --> ETR[Enhanced Table Reconstructor]
        AR --> OCR[Tesseract OCR Engine]
        AR --> PROC[Specialized Surya / Marker Processors]
        NPP & VLE & ETR & OCR & PROC --> REC[Multi-Processor Reconciliation Layer]
    end

    subgraph CDO_LAYER ["5. Canonical Document Object (CDO v1.2)"]
        REC --> CDOT[CDO Transformer]
        CDOT --> CDO[(Canonical Document Object)]
        CDO -.-> RAW[Immutable Raw Extracted Layer]
        CDO -.-> DER[Derived Interpreted Layer]
    end

    subgraph QA ["6. Active Quality Assurance & Escalation Gate"]
        CDO --> LVD[Layered Document Validator]
        CDO --> PFV[Page Fidelity Validator]
        LVD & PFV --> QAG[QA Gatekeeper]
        QAG -- "Score < Threshold" --> ESC[Bounded Escalation / Human Approval]
        ESC --> AR
    end

    subgraph REASON ["7. Grounded Document Reasoning Engine"]
        QAG -- "Verified Pass" --> DRE[Document Reasoning Engine]
        DRE --> FIN[Financial Statement Analyzer]
        DRE --> LEG[Legal Clause Analyzer]
        DRE --> INC[Cross-Section Inconsistency Detector]
        DRE --> CMP[Document Comparator]
        DRE --> QNA[Grounded Q&A Citation Engine]
        FIN & LEG & INC & CMP & QNA <--> MG[Model Gateway]
        FIN & LEG & INC & CMP & QNA <--> KB[(Knowledge Base YAML)]
    end

    subgraph DELIVER ["8. Deliverables & Synchronized Workspace"]
        DRE --> DEL[Verified Deliverables / Reports]
        CDO --> WS[Document Workspace UI API]
        WS --> UI[Left: Original PDF | Right: Reconstructed Page]
    end
```

---

## 4. Component Responsibility Matrix

To maintain architectural purity and avoid duplicate abstractions, every component is classified as **REUSE**, **EXTEND**, or **NEW**:

| Component Name | Action | Reference in Codebase | Scope of Responsibilities | Prohibitions / Non-Responsibilities |
| :--- | :---: | :--- | :--- | :--- |
| **`DocumentIntelligenceEngine`** | **NEW** | `src/docagent/document_intelligence/engine.py` | Top-level facade. Ingests documents, orchestrates pre-flight, invokes planner, initiates workflow, coordinates verification and reasoning. | Does not directly parse files, execute tools, or store raw SQLite records. Delegates to specialized subsystems. |
| **`IngestionService`** | **REUSE** | `src/docagent/document_intelligence/ingestion/service.py` | SHA-256 calculation, MIME validation, raw storage, technical metadata creation. | Does not classify documents or extract content. |
| **`FileFormatDetector`** | **REUSE** | `src/docagent/document_intelligence/identification/detector.py` | Determines digital vs scanned vs mixed modality, page counts, page sizes. | Does not perform text extraction. |
| **`TaxonomyManager`** | **REUSE** | `src/docagent/document_intelligence/classification/taxonomy.py` | External YAML taxonomy management, alias indexing, domain hierarchy resolution. | Does not perform document-specific classification logic. |
| **`DocumentClassifier`** | **EXTEND** | `src/docagent/document_intelligence/classification/classifier.py` | Extends with confidence-weighted multi-label classification, title heuristics, and pre-flight triage. | Does not alter taxonomy definitions directly. |
| **`IntelligentProcessingPlanner`** | **NEW** | `src/docagent/document_intelligence/planning/engine_planner.py` | Consolidates `PageProcessingPlanBuilder` and `IntelligentProcessorRouter`. Determines minimal sufficient processing strategy per page/region. Cost, resource, and confidence aware. | Does not execute tools or workflows. Emits declarative execution plans. |
| **`WorkflowEngine`** | **NEW** | `src/docagent/workflows/engine.py` | Compiles declarative workflow templates into `AgentCore` `TaskPlan` DAGs. Supports sequential, conditional, parallel (where allowed), and page-level map-reduce execution. | Does not implement a separate execution loop. Executes strictly via `AgentRuntime`. |
| **`TaskManager` & `AgentRuntime`** | **REUSE** | `src/docagent/agent_core/task_manager/`<br>`src/docagent/agent_core/runtime/` | Governed execution loop, DAG step dependencies, step retries, state machine transitions, crash resumption, pause/approval handling. | Does not implement document extraction logic. |
| **`NativePDFParser`** | **REUSE** | `src/docagent/document_intelligence/parsing/native_pdf.py` | Fast deterministic vector text, font, word, and ruling line extraction via PDFium. | Does not perform OCR or semantic classification. |
| **`VisualLayoutEngine`** | **REUSE** | `src/docagent/document_intelligence/layout/visual_layout_engine.py` | Computes geometric page structure, margins, column count, ruling lines, layout regions. | Does not alter text content. |
| **`EnhancedTableReconstructor`** | **REUSE** | `src/docagent/document_intelligence/tables/enhanced_reconstructor.py` | Multi-signal 2D table reconstruction, ruling lines, column clustering, baseline grouping, merged cell spanning. | Does not normalize numeric figures or drop empty cells. |
| **`MultiProcessorReconciliationLayer`** | **REUSE** | `src/docagent/document_intelligence/processors/reconciliation.py` | Reconciles multi-processor outputs against vector ruling line anchors; produces authoritative sequence elements. | Does not summarize or omit extractable content. |
| **`CDOTransformer`** | **EXTEND** | `src/docagent/document_intelligence/transformation/transformer.py` | Extends to produce CDO v1.2 with strict raw vs interpreted duality, clause trees, and table cell matrices. | Does not overwrite raw text with normalized values. |
| **`CanonicalDocumentObject`** | **EXTEND** | `src/docagent/document_intelligence/canonical_document/models.py` | CDO v1.2: adds `raw_text` vs `normalized_value` duality, legal clause trees, table cell blank/merge matrices, and cross-reference links. | Immutable representation. Modifications produce versioned revisions. |
| **`LayeredDocumentValidator`** | **REUSE** | `src/docagent/document_intelligence/validation/validator.py` | Multi-layer validation: source grounding, extraction integrity, semantic types, mathematical balance. | Does not execute escalation workflows. Emits report. |
| **`PageFidelityValidator`** | **REUSE** | `src/docagent/document_intelligence/validation/fidelity_validator.py` | Computes 5-dimension structural fidelity scores (completeness, reading order Kendall's tau, structure, tables, source mapping). | Does not execute extraction. |
| **`ActiveQualityAssuranceGate`** | **NEW** | `src/docagent/document_intelligence/validation/gatekeeper.py` | Evaluates validation reports against thresholds. Determines PASS, ESCALATE (to secondary processor), or PAUSE (for human review). | Does not perform validation checks directly. |
| **`GroundedReasoningEngine`** | **NEW** | `src/docagent/document_intelligence/reasoning/engine.py` | Central reasoning orchestrator. Provides financial analysis, legal clause analysis, inconsistency detection, and grounded Q&A. | Never alters original CDO extraction. Anchors all conclusions to source citations. |
| **`FinancialStatementAnalyzer`** | **NEW** | `src/docagent/document_intelligence/reasoning/financial.py` | Balance sheet equation verification, table-to-note reconciliation, variance analysis. | Does not perform raw table extraction. |
| **`LegalClauseAnalyzer`** | **NEW** | `src/docagent/document_intelligence/reasoning/legal.py` | Clause hierarchy classification, exception extraction, liability cap analysis, governing law identification. | Does not modify original clause text. |
| **`InconsistencyDetector`** | **NEW** | `src/docagent/document_intelligence/reasoning/inconsistency.py` | Cross-section and cross-page reconciliation; flags numerical, temporal, or factual conflicts. | Does not arbitrarily resolve conflicts. Flags for user inspection. |
| **`ModelGateway` & `ResourceManager`** | **REUSE** | `src/docagent/models/gateway/` | Model profile resolution, Ollama inference, single-heavy-model unified memory safety, token streaming. | Does not implement document business logic. |
| **`KnowledgeBase`** | **EXTEND** | `src/docagent/knowledge/` | Extends retrieval to load domain-specific YAML rules from `knowledge_base/` dynamically. | Contains no executable application code. Pure declarative data. |
| **`PipelineAPIService`** | **EXTEND** | `src/docagent/api/service.py` | Connects workspace API to `DocumentIntelligenceEngine` and `GroundedReasoningEngine`. | Does not bypass governance or permission broker. |

---

## 5. End-to-End Processing Sequence

The execution workflow is strictly deterministic-first, escalating to heavier AI processors only when justified:

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant API as PipelineAPIService
    participant Engine as DocumentIntelligenceEngine
    participant Pre as Pre-Flight & Detector
    participant Planner as IntelligentProcessingPlanner
    participant WF as WorkflowEngine (AgentCore)
    participant Extract as Extraction & Reconciliation
    participant CDO as Canonical Document Object
    participant QA as Active QA Gatekeeper
    participant Reason as GroundedReasoningEngine
    participant UI as Reconstructed Workspace

    User->>API: Ingest Document (PDF)
    API->>Engine: process_document(source_path, objective)
    
    rect rgb(240, 248, 255)
        note over Engine,Pre: Stage 1: Ingestion & Pre-Flight Analysis
        Engine->>Pre: Ingest & Probe File
        Pre-->>Engine: FileModality (Digital/Scanned), PageCount, First-Page Layout
        Engine->>Pre: Classify Taxonomy (Category, Subtype, Confidence)
        Pre-->>Engine: DocumentClassification
    end

    rect rgb(245, 255, 245)
        note over Engine,Planner: Stage 2: Intelligent Strategy Planning
        Engine->>Planner: build_execution_strategy(classification, modality, preflight)
        Planner-->>Engine: ProcessingStrategyPlan (Per-Page Route, Tool Selection, Quality Gates)
        Engine->>WF: compile_workflow(strategy_plan, objective)
        WF-->>Engine: TaskPlan (DAG of governed PlanSteps)
    end

    rect rgb(255, 250, 240)
        note over Engine,Extract: Stage 3: Governed Faithful Extraction
        Engine->>WF: execute_task(task_id)
        loop For each page (Map-Reduce)
            WF->>Extract: Parse Vector PDF / Extract Layout Regions
            alt Scanned or Ambiguous Layout
                WF->>Extract: Invoke Tesseract OCR / Surya Layout
            end
            alt Has Tabular Grid / Ruling Lines
                WF->>Extract: Reconstruct 2D Table (Preserve Blanks, Spanning)
            end
            Extract->>Extract: Multi-Processor Reconciliation (Anchor to Ruling Lines)
            Extract-->>WF: ReconciledPageResult
        end
        WF->>CDO: Transform into CDO v1.2 (Strict Raw vs Derived Separation)
        CDO-->>WF: CanonicalDocumentObject
    end

    rect rgb(255, 240, 245)
        note over WF,QA: Stage 4: Active Quality Assurance
        WF->>QA: validate_fidelity_and_integrity(CDO)
        QA-->>WF: ValidationReport & PageFidelityReport
        alt Quality Deficiencies Detected (Score < Threshold)
            WF->>Extract: Escalate Page (Surya 2.5 / Multimodal Gemma 3 4B)
            Extract-->>CDO: Update CDO Page Reconciled Output
        end
    end

    rect rgb(240, 255, 255)
        note over Engine,Reason: Stage 5: Grounded Domain Reasoning (Optional by Objective)
        opt Objective requires reasoning or Q&A
            Engine->>Reason: analyze_document(CDO, objective, domain)
            Reason->>Reason: Load Domain Knowledge (accounting / legal YAML)
            Reason->>Reason: Execute Financial / Legal / Inconsistency Analysis
            Reason-->>Engine: Verified Reasoning Deliverable (Anchored to Citations)
        end
    end

    Engine->>API: Return Processed Document & Execution Telemetry
    API->>UI: Render Split-View (Left: Original PDF, Right: Reconstructed Faithful Page)
    UI-->>User: Synchronized, Faithful, Citation-Linked Document Intelligence
```

---

## 6. Data Flow & Canonical Document Representation

Data undergoes four authoritative transformations, maintaining strict traceability back to byte coordinates:

```mermaid
flowchart LR
    PDF[Raw PDF Bytes] --> RAW_EXT[ExtractedBlock / TableCell]
    RAW_EXT --> REC_EL[Reconciled SequenceElement]
    REC_EL --> CDO_V12[Canonical Document Object v1.2]
    CDO_V12 --> DERIVED[Derived Semantic & Analysis View]
    
    subgraph S1 ["1. Raw Extraction"]
        RAW_EXT -.-> |Preserves| B1["Exact text, exact case, empty cells, 72 DPI bbox"]
    end
    
    subgraph S2 ["2. Reconciliation"]
        REC_EL -.-> |Anchors to| B2["Ruling lines, reading order, multi-level headers"]
    end

    subgraph S3 ["3. CDO v1.2 Storage"]
        CDO_V12 -.-> |Separates| B3["raw_text (immutable) vs normalized_value (derived)"]
    end

    subgraph S4 ["4. Grounded Reasoning"]
        DERIVED -.-> |Anchors to| B4["(page_num, bbox, element_id) source citations"]
    end
```

---

## 7. Canonical Document Object (CDO v1.2) Enhancements

The existing `CanonicalDocumentObject` (schema v1.1.0) is already robust. To fulfill the stringent faithful extraction and legal/financial reasoning requirements, it will be extended to **CDO v1.2.0** with backward-compatible schema additions:

### 7.1 Duality in `ExtractedValue` and `TableCell`
To ensure zero silent normalization, every extracted metric and cell retains both the raw string and optional parsed typed representation:

```python
class TableCell(BaseModel):
    cell_id: str
    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    raw_text: str = Field(description="Exact immutable extracted text as it appears in source")
    normalized_value: Any | None = Field(default=None, description="Derived numeric, monetary, or date value")
    is_blank: bool = Field(default=False, description="Explicit flag preserving empty cells")
    bbox: BoundingBox | None = None
    confidence: float | None = None
    is_header: bool = False
```

### 7.2 Legal Clause Structure in `DocumentStructure`
Extend `DocumentStructure` to capture nested legal clause hierarchies, exceptions, and cross-references:

```python
class LegalClauseNode(BaseModel):
    clause_id: str
    clause_number: str = Field(description="e.g. '14.2(b)(i)'")
    title: str | None = None
    raw_text: str = Field(description="Complete un-summarized text of the clause")
    clause_type: str = Field(description="limitation_of_liability, governing_law, indemnification, etc.")
    parent_clause_id: str | None = None
    sub_clauses: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list, description="Explicit carve-outs and exceptions")
    cross_references: list[str] = Field(default_factory=list, description="Referenced sections e.g. ['Section 7']")
    page_number: int
    bounding_box: BoundingBox
    evidence_ref: str
```

### 7.3 Processing Provenance and Fidelity in `CDOPage`
Every page captures the exact strategy executed and the resulting quantitative fidelity scores:

```python
class PageProcessingProvenance(BaseModel):
    strategy_applied: str = Field(description="clean_digital, scanned_ocr, complex_table_reconciled")
    primary_processor: str
    secondary_processors: list[str] = Field(default_factory=list)
    escalations_triggered: list[str] = Field(default_factory=list)
    fidelity_overall_score: float = Field(ge=0.0, le=1.0)
    validation_status: str = Field(description="PASSED, PASSED_WITH_WARNINGS, ESCALATED, MANUAL_REVIEW")
```

---

## 8. Configuration and Knowledge Hierarchy

All operational configuration resides strictly within `config/`, while domain knowledge definitions reside in `knowledge_base/`:

```
DocAgent/
├── config/
│   ├── document_intelligence/
│   │   ├── taxonomy.yaml                  # Hierarchical document taxonomy & aliases
│   │   ├── strategies.yaml                # Pre-flight strategy selection heuristics
│   │   ├── routing_policies.yaml          # Modality & layout processor routing thresholds
│   │   └── validation_gates.yaml          # Thresholds for pass, escalate, and human pause
│   ├── workflows/
│   │   ├── standard_extraction.yaml       # Default deterministic extraction workflow
│   │   ├── financial_due_diligence.yaml   # Extraction + balance sheet reconciliation
│   │   ├── legal_contract_audit.yaml      # Extraction + clause analysis & risk check
│   │   └── high_throughput_triage.yaml    # Fast classification & metadata indexing (3B)
│   ├── document_processing/
│   │   ├── processors.yaml                # Native, Surya, Marker, Tesseract engine configs
│   │   └── thresholds.yaml                # Table, layout, and reconciliation thresholds
│   ├── inference/
│   │   ├── providers.yaml                 # Ollama endpoints, timeouts, concurrency
│   │   └── routing.yaml                   # Model capability resolution preferences
│   ├── models/
│   │   ├── registry.yaml                  # Model metadata, context windows, VRAM specs
│   │   ├── model_profiles.yaml            # balanced, lightweight, multimodal profiles
│   │   └── capability_mapping.yaml        # 3-tier capability validation matrix
│   └── resources/
│       └── resource_policy.yaml           # Apple Silicon unified memory safety bounds
│
└── knowledge_base/
    ├── knowledge_template.yaml            # Standardized schema for all domain resources
    ├── accounting/
    │   ├── ind_as_schedule_iii.yaml       # Balance sheet & P&L presentation standards
    │   └── ifrs_presentation_norms.yaml   # IFRS presentation rules and cross-checks
    ├── legal/
    │   ├── contract_clause_taxonomy.yaml  # Standard commercial agreement clause types
    │   └── indian_contract_act_norms.yaml # Indemnity, liability, and dispute rules
    ├── corporate/
    │   ├── mca_filing_structures.yaml     # MCA Form AOC-4 / MGT-7 reporting layout
    │   └── annual_report_components.yaml  # Directors report, MDA, Financials layout
    └── investment/
        ├── sha_standard_covenants.yaml    # Pre-emption, tag-along, liquidation preference
        └── valuation_cap_rules.yaml       # Convertible notes, warrant calculation rules
```

---

## 9. Workflow & Processing-Planner Design

### 9.1 Deterministic-First Strategy Selection
The `IntelligentProcessingPlanner` determines the minimum necessary processing strategy before execution:

```
[Ingested Document]
       │
       ▼
Modality == DIGITAL?
  ├── YES: Character density sufficient? (chars/page > 50)
  │          ├── YES: Ruling lines present? (lines > 10)
  │          │          ├── YES: Strategy = "DIGITAL_NATIVE_WITH_VECTOR_TABLES"
  │          │          └── NO : Strategy = "DIGITAL_NATIVE_FAST"
  │          └── NO : Strategy = "MIXED_PAGE_OCR_FALLBACK"
  └── NO : Modality == SCANNED?
             ├── Clean Scan (Quality > 0.60): Strategy = "RASTER_TESSERACT_OCR"
             └── Complex Scanned Grid: Strategy = "SURYA_SPECIALIZED_OCR"
```

### 9.2 Reusable N8N-Style Workflow Architecture on Agent Core
To avoid duplicating the agent runtime, the `WorkflowEngine` acts as a **DAG Compiler**:
- **Workflow Templates (YAML):** Define input contracts, sequential steps, conditional branches (`if: "${inputs.modality} == 'scanned'"`), step timeouts, and retry limits.
- **Compilation to `TaskPlan`:** The compiler translates workflow YAML nodes directly into `PlanStep` instances with explicit `dependencies` (forming a valid directed acyclic graph).
- **Execution via `AgentRuntime`:** The existing `AgentRuntime` executes the plan step by step, evaluating Kahn's topological sort, recording `TaskEvent` audit entries, persisting state snapshots in SQLite, and honoring `WAITING_FOR_APPROVAL` when human gates are reached.
- **Page-Level Map-Reduce:** Pages are processed independently during extraction (Map) and aggregated into the canonical document object (Reduce).

---

## 10. Model & Processor Routing Strategy

DocAgent strictly enforces local-first, zero-budget execution on a 16 GB Apple Silicon machine:

| Capability / Task | Designated Engine / Model | Active Profile | Concurrency & Resource Bounds |
| :--- | :--- | :--- | :--- |
| **Deterministic Vector Text & Paths** | `NativePDFParser` (PDFium) | Any | Multi-threaded CPU (deterministic, 0 MB VRAM) |
| **Layout & Ruling Lines Analysis** | `VisualLayoutEngine` | Any | Pure CPU (deterministic geometry, 0 MB VRAM) |
| **Tabular Grid Reconstruction** | `EnhancedTableReconstructor` | Any | Pure CPU (clustering algorithms, 0 MB VRAM) |
| **Raster OCR Fallback** | `TesseractOCRAdapter` | Any | Subprocess isolation, bounded CPU |
| **Specialized Layout / Reading Order** | `SuryaAdapter` (Surya 2.5) | Specialized | Max 1,536 MB RAM, invoked only when native fails |
| **High-Throughput Triage & Classification** | `Qwen 2.5 3B Instruct` | `local_lightweight` | Max 1 request, ~1.9 GB VRAM, 2.03x faster |
| **Authoritative Reasoning & Financials** | `Qwen 2.5 7B Instruct` | `local_balanced` | Max 1 request, ~4.7 GB VRAM, strict JSON mode |
| **Multimodal Visual Page Inspection** | `Gemma 3 4B Multimodal` | `local_multimodal` | Max 1 request, ~3.4 GB VRAM, 150 DPI page input |
| **Optional Future Heavy VLM** | `Chandra OCR 2` | Inactive | `NOT_INSTALLED`, `DISABLED`, `UNAVAILABLE` |

---

## 11. Governance, Security and Failure-Handling

1. **Permission Broker Enforced:** All tool invocations must pass through `PermissionBroker`. Tools are assigned read-only Level 1 permissions by default; write operations are restricted to approved workspace subdirectories.
2. **Subprocess Isolation:** Raster image operations and Tesseract OCR run in sandboxed subprocesses with strict timeouts to prevent memory leaks or process crashes.
3. **Crash Recovery & Resume:** If an execution is interrupted, `AgentRuntime.resume_task()` reads completed step outputs from SQLite and resumes exactly at the uncompleted step without re-executing completed work.
4. **Zero Silent Hallucination / Failure:** If extraction confidence or mathematical checks fail, the engine marks the result as `UNVERIFIED` and logs an explicit `ValidationIssue`. Extracted data is never silently modified or synthesized.

---

## 12. Testing and Benchmark Strategy

The testing strategy guarantees that every phase meets strict acceptance criteria before progressing:

1. **Deterministic Unit Suite:** Maintain 100% pass rate across existing unit tests, adding dedicated tests for new components.
2. **Structural Fidelity Benchmark:** Evaluate every page reconstruction against native PDFium using the 5-dimension `PageFidelityReport`:
   - Content completeness ≥ 95%
   - Reading order Kendall's tau ≥ 0.90
   - Table cell precision/recall ≥ 95%
   - Source mapping coverage = 100%
3. **Ground-Truth Capability Benchmark:** Verify models against `data/benchmarks/model_capabilities_benchmark.json` (financial extraction, legal interpretation, grounded QA citations, hallucination prevention).
4. **Concurrency & Resource Regression:** Run `tests/integration/test_resource_manager_runtime.py` to guarantee zero lock leaks, proper model unloading, and unified memory safety under concurrent requests.
5. **AST Graphify Verification:** Regenerate knowledge graph after every implementation phase to ensure 100% graph freshness and architectural alignment.

---

## 13. Phased Implementation Roadmap

To maintain stability and rigorous engineering governance, implementation is structured into 5 sequential phases:

```mermaid
timeline
    title DocAgent Document Intelligence Engine Roadmap
    Phase 1 : Engine Facade & CDO v1.2 Enhancement : Raw/Interpreted Duality : Legal Clause Models : Blank Cell Matrices
    Phase 2 : Intelligent Strategy Planner & Workflow Engine : DAG Workflow Compiler : Pre-Flight Strategy Resolution : Map-Reduce
    Phase 3 : Faithful Extraction Hardening & Active QA : Zero-Normalization Enforcement : Active QA Gatekeeper : Bounded Escalation
    Phase 4 : Grounded Domain Reasoning Subsystems : Financial Statement Analyzer : Legal Clause Analyzer : Inconsistency Detector
    Phase 5 : Domain Knowledge Base & E2E Validation : Populate Accounting/Legal YAML : Complete Ground-Truth Verification : Final Deliverable
```

### Phase 1: Engine Facade & CDO v1.2 Enhancement
- **Scope:**
  - Create `DocumentIntelligenceEngine` facade (`src/docagent/document_intelligence/engine.py`).
  - Upgrade `CanonicalDocumentObject` to v1.2.0 in `canonical_document/models.py` (add `raw_text` vs `normalized_value` duality, `LegalClauseNode`, table cell blank/merge matrices, and `PageProcessingProvenance`).
  - Update `CDOTransformer` to populate CDO v1.2 fields.
- **Dependencies:** Existing `CDOTransformer`, `canonical_document/models.py`.
- **Acceptance Criteria:**
  - All existing CDO tests pass.
  - New unit tests verify serialization, deserialization, and immutability of raw extracted text.

### Phase 2: Intelligent Strategy Planner & Autonomous Workflow Engine
- **Scope:**
  - Build `IntelligentProcessingPlanner` (`src/docagent/document_intelligence/planning/engine_planner.py`), consolidating modality, layout, and cost into an execution strategy.
  - Build `WorkflowEngine` (`src/docagent/workflows/engine.py`), compiling declarative workflow YAMLs into `AgentCore` `TaskPlan` DAGs.
  - Implement page-level map-reduce execution pattern over `TaskManager`.
- **Dependencies:** Phase 1, `AgentRuntime`, `TaskManager`, `StageRegistry`.
- **Acceptance Criteria:**
  - Declarative workflow executes end-to-end on test documents.
  - Native digital pages bypass heavy OCR; complex/scanned pages selectively trigger specialized processors.
  - Checkpoint restoration and crash resumption verified via automated tests.

### Phase 3: Faithful Extraction Hardening & Active QA Gatekeeper
- **Scope:**
  - Enforce zero-normalization guarantee across extraction tools.
  - Build `ActiveQualityAssuranceGate` (`src/docagent/document_intelligence/validation/gatekeeper.py`).
  - Connect `LayeredDocumentValidator` and `PageFidelityValidator` to trigger bounded escalation (Surya OCR fallback) or pause for approval if quality score < threshold.
- **Dependencies:** Phase 2, `fidelity_validator.py`, `validator.py`.
- **Acceptance Criteria:**
  - Reconstructed table cells preserve 100% of blank cells and raw numerical strings without modification.
  - Degraded synthetic pages automatically escalate to secondary processors or emit explicit quality deficiency alerts.

### Phase 4: Grounded Domain Reasoning Subsystems
- **Scope:**
  - Build `GroundedReasoningEngine` (`src/docagent/document_intelligence/reasoning/engine.py`).
  - Implement `FinancialStatementAnalyzer` (balance sheet equation check, table-to-note reconciliation).
  - Implement `LegalClauseAnalyzer` (clause hierarchy, exceptions, liability caps).
  - Implement `InconsistencyDetector` (cross-page conflict detection).
  - Implement Grounded Q&A citation engine with page-level and bounding-box coordinates.
- **Dependencies:** Phase 3, `ModelGateway`, CDO v1.2.
- **Acceptance Criteria:**
  - Financial equations accurately validated on Jio Platforms statements.
  - Legal clauses and exceptions accurately extracted on Founders' Agreement.
  - All answers include verifiable source citations; zero hallucinated citations.

### Phase 5: Domain Knowledge Base Population & End-to-End Validation
- **Scope:**
  - Populate `knowledge_base/` with curated YAML knowledge definitions:
    - `accounting/ind_as_schedule_iii.yaml`
    - `legal/contract_clause_taxonomy.yaml`
    - `corporate/annual_report_components.yaml`
  - Run full benchmark suite against financial, legal, and technical document datasets.
  - Regenerate Graphify knowledge graph and verify architectural alignment.
- **Dependencies:** Phase 4.
- **Acceptance Criteria:**
  - 100% test pass rate across all unit, integration, and benchmark suites.
  - Graphify revision synchronized with final commit.
  - Complete end-to-end autonomous document ingestion, planning, extraction, validation, and reasoning verified.
