# DocAgent — Architectural Decision Records (ADRs)

**Document Reference:** `docs/blueprint/ARCHITECTURE_DECISIONS.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Approved Architecture Decisions  
**Date:** 2026-11-06  
**Context:** Document Intelligence Engine Architecture Refinement & Phase 1A Readiness

---

## Index of Decisions

- [ADR-0027: Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2) Architecture](#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture)
- [ADR-0028: WorkflowEngine Compilation to AgentCore TaskPlan DAGs](#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags)
- [ADR-0029: Dimension-Specific Quality Gates with Bounded Escalation](#adr-0029-dimension-specific-quality-gates-with-bounded-escalation)
- [ADR-0030: Strict Separation of Faithful Reconstruction and Document Understanding](#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding)
- [ADR-0031: Domain Knowledge Governance via Declarative Schema](#adr-0031-domain-knowledge-governance-via-declarative-schema)

---

## ADR-0027: Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2) Architecture

### Status
**Approved**

### Context
The initial draft of the Document Intelligence Engine Blueprint proposed adding specialized models (such as `LegalClauseNode`) directly into the core `DocumentStructure` of the Canonical Document Object (CDO). While legal clause understanding is a required capability, embedding legal-specific structures directly into the generic CDO schema violates domain neutrality. If legal clauses are hardcoded into the core CDO, then financial tables, tax forms, engineering diagrams, and medical records would each demand schema extensions, resulting in schema bloat, high coupling, and fragility.

Furthermore, faithful extraction requires that raw extracted text, exact casing, punctuation, and empty table cells be preserved immutably, while downstream analytical workflows require normalized numbers, standardized currencies, and domain annotations.

### Decision
1. Refactor the CDO into four distinct, decoupled, domain-neutral layers:
   - **Layer A: Source Evidence Layer (`CDOSourceEvidence`):** Immutable record of raw extracted text, exact casing, whitespace, 72 DPI bounding boxes, character/word coordinates, extraction method, processor name, processor version, and stable `evidence_id`.
   - **Layer B: Reconstructed Document Layer (`CDOReconstructedDocument`):** Domain-neutral structural representation of the original document: pages, sections, headings, paragraphs, lists, tables (including explicit blank cells, merged cells, row/col indices), figures, captions, footnotes, and reading sequences.
   - **Layer C: Derived Data Layer (`CDODerivedData`):** Normalized numeric, monetary, date, currency, and entity values. Every derived value references one or more Layer A `evidence_id`s. Source text is never overwritten.
   - **Layer D: Domain Interpretation Layer (`CDOInterpretation`):** Domain-neutral typed annotation container (`DomainAnnotation`). Specialized legal clause hierarchies, financial balance sheet equations, accounting ratio checks, risk indicators, and cross-section inconsistencies are modeled as typed annotations referencing Layer B elements and Layer A evidence IDs.
2. Do not hardcode domain-specific models into the core CDO schema.
3. Enforce immutability: Layers A and B are frozen (`ConfigDict(frozen=True)`). Updates or re-processing produce a new versioned CDO revision.

### Alternatives Considered
- **Alternative 1: Domain-Specific Polymorphic Subclasses (e.g. `LegalCDO`, `FinancialCDO`):** Rejected. Documents frequently cross domains (e.g. an Annual Report contains financial statements, legal governance clauses, directors' reports, and technical auditor notes). Polymorphism fails for multi-domain documents.
- **Alternative 2: Core Schema Embedding (Original Draft):** Rejected. Embedding `LegalClauseNode` into `DocumentStructure` couples generic extraction to legal semantics.

### Consequences
- **Positive:** Universal applicability across financial, legal, technical, regulatory, and general documents. Clean separation between immutable source facts and derived interpretations. Zero risk of normalization destroying raw source evidence.
- **Negative:** Downstream domain consumers must query `DomainAnnotation` collections by domain type rather than accessing direct top-level fields. This is mitigated by helper accessors on the CDO facade.

---

## ADR-0028: WorkflowEngine Compilation to AgentCore TaskPlan DAGs

### Status
**Approved**

### Context
DocAgent requires a reusable, configurable workflow engine with N8N-style flexibility (sequential steps, conditional branching, page-level map-reduce, retries, checkpointing, and human approval). However, DocAgent already contains a fully developed `AgentCore` with `TaskManager`, `AgentRuntime`, `PlanValidator`, `TaskPlan`, `PlanStep`, `PermissionBroker`, and SQLite transactional persistence. Introducing an external workflow engine (e.g. Temporal, Prefect, Celery) or writing a duplicate execution loop would violate architectural boundaries, introduce maintenance overhead, and fragment task governance.

### Decision
1. Implement the `WorkflowEngine` strictly as a **declarative DAG compiler**.
2. The `WorkflowEngine` consumes declarative YAML workflow templates, validates inputs, resolves conditions, expands page-level map-reduce stages, and compiles the workflow directly into an `AgentCore` `TaskPlan` composed of governed `PlanStep`s with explicit `dependencies`.
3. Execution is delegated entirely to the existing `AgentRuntime` and `TaskManager`.
4. No second runtime, execution loop, task repository, or permission mechanism is created.
5. Human approval checkpoints utilize the existing `TaskStatus.WAITING_FOR_APPROVAL` state.
6. Crash recovery and step resumption utilize the existing `SQLiteTaskRepository` checkpoint mechanism.

### Alternatives Considered
- **Alternative 1: External Workflow Orchestrator (Temporal / Celery / Airflow):** Rejected. Incompatible with local-first, zero-budget, 16 GB Apple Silicon constraints. Adds heavy external daemon dependencies.
- **Alternative 2: Independent Custom Workflow Runner in `src/docagent/workflows/`:** Rejected. Duplicates task state transitions, retry loops, permission checks, and database tables. Violates the single-runtime principle.

### Consequences
- **Positive:** Zero duplicate infrastructure. All workflows benefit immediately from governed execution, permission brokerage, audit events, crash resumption, and SQLite persistence.
- **Negative:** Workflow template syntax must conform to capabilities supported by `AgentCore` `TaskPlan` DAG execution. This is a deliberate and beneficial constraint.

---

## ADR-0029: Dimension-Specific Quality Gates with Bounded Escalation

### Status
**Approved**

### Context
Previous pipeline stages utilized a single aggregate fidelity score or passive validation reports. However, a single aggregate score (e.g. 0.92) can dangerously conceal critical extraction failures, such as a dropped Net Profit figure in a financial table, a corrupted liability limitation in a legal agreement, or an invalid source citation. Furthermore, if a page fails validation, blindly re-running processors without bounds risks infinite execution loops or resource exhaustion on a 16 GB Mac.

### Decision
1. Implement an active `ActiveQualityAssuranceGate` that evaluates extraction against six independent, dimension-specific quality gates:
   - **Gate 1: Content Completeness** (coverage of extractable blocks ≥ threshold).
   - **Gate 2: Reading Order Fidelity** (Kendall's tau rank correlation ≥ threshold).
   - **Gate 3: Structural Reconstruction** (preservation of headings, lists, sections).
   - **Gate 4: Table Geometry & Cell Fidelity** (cell count, row/col alignment, 100% preservation of non-empty and blank cells).
   - **Gate 5: Source Mapping & Provenance** (100% of sequence elements must have valid source coordinates).
   - **Gate 6: Extraction Confidence & Ambiguity** (OCR word confidence ≥ threshold; zero unflagged ambiguous regions).
2. The gate produces four explicit decision outcomes:
   - **`PASS`:** All dimension thresholds satisfied; document proceeds to reasoning.
   - **`ESCALATE`:** Specific deficiency detected (e.g. low OCR confidence or un-ruled table); page is escalated to a designated secondary processor (e.g. Native -> Surya OCR).
   - **`PAUSE_FOR_HUMAN_REVIEW`:** Ambiguity persists after escalation or critical financial/legal inconsistency detected; task enters `WAITING_FOR_APPROVAL`.
   - **`FAIL`:** Fatal format corruption or unparseable input.
3. Escalation is strictly **bounded**: maximum escalation depth = 1 per page. Once escalated, a page cannot be escalated a second time.
4. Ambiguities and unreadable regions must be explicitly disclosed with `UNVERIFIED` status rather than silently inferred or guessed.

### Alternatives Considered
- **Alternative 1: Single Aggregate Score Threshold:** Rejected. Permits masking critical field errors behind high prose completeness.
- **Alternative 2: Unbounded Multi-Pass Escalation:** Rejected. Risks infinite processor loops and OOM thrashing on local hardware.

### Consequences
- **Positive:** Guarantees structural and tabular fidelity. Protects critical metrics. Provides transparent disclosure of uncertain extraction.
- **Negative:** Slightly increases planning complexity during verification.

---

## ADR-0030: Strict Separation of Faithful Reconstruction and Document Understanding

### Status
**Approved**

### Context
A primary product failure mode in document intelligence is the silent alteration of document content: an LLM or normalizer silently corrects grammar, simplifies a legal clause, normalizes "INR 28,871 crore" to "288.71B", drops empty table columns, or rearranges paragraphs. In DocAgent, the left pane displays the original PDF and the right pane displays the reconstructed document page. The right pane must be structurally identical to the original; it must never become an interpretation or summary.

### Decision
1. Establish two strictly decoupled contracts with a unidirectional dependency:
   - **Contract 1: Faithful Reconstruction (Deterministic / Pre-LLM):**
     - Represents what is physically and logically present in the source.
     - Preserves original content, casing, punctuation, line breaks, table rows, columns, blank cells, merged cells, headings, and reading order.
     - Generated purely through deterministic parsing, layout geometry, 2D table reconstruction, and multi-processor reconciliation.
     - Strictly executable **without an LLM**.
   - **Contract 2: Document Understanding & Reasoning (Derived / Post-Reconstruction):**
     - Operates downstream of the verified Faithful Reconstruction.
     - Performs classification, financial calculations, legal clause analysis, inconsistency detection, and question answering.
     - Strictly prohibited from mutating, overwriting, or replacing the Faithful Reconstruction.
     - Stores conclusions in Layer C (Derived) and Layer D (Interpretations), with every finding anchored to Layer A source evidence.
2. The default view of the right workspace pane is **always the Faithful Reconstructed Document Page**, never a Markdown dump or AI summary.

### Alternatives Considered
- **Alternative 1: LLM-Driven Reconstructor (e.g. End-to-End VLM OCR to Markdown):** Rejected. High hallucination risk, dropped table cells, altered numerical figures, and loss of exact bounding box coordinates.
- **Alternative 2: In-place Normalized Reconstruction:** Rejected. Destroys legal and financial auditability.

### Consequences
- **Positive:** 100% auditability. Source fidelity guaranteed. Left-right workspace synchronization perfectly preserved.
- **Negative:** Downstream reasoning tasks must explicitly read from derived layers rather than expecting the core text to be pre-normalized.

---

## ADR-0031: Domain Knowledge Governance via Declarative Schema

### Status
**Approved**

### Context
Document intelligence requires domain knowledge (e.g. Ind AS Schedule III financial presentation norms, Indian Contract Act liability rules, MCA filing formats). However, hardcoding accounting or legal rules into generic Python modules creates maintenance debt, prevents customization, and couples document processing to specific jurisdictions.

### Decision
1. All domain knowledge resources must reside in `knowledge_base/` as declarative YAML files conforming to a standard metadata schema:
   - `knowledge_resource_id`, `domain`, `topic`, `authority`, `jurisdiction`, `applicability`, `effective_date`, `version`, `last_reviewed_date`, `verification_status`, and `mandatory_vs_advisory`.
2. Core processing and reasoning engines must load rules dynamically via the `KnowledgeBase` retrieval mechanism.
3. No domain-specific heuristics may be hardcoded into generic extraction, layout, or table modules.
4. Unverified legal or regulatory claims must not be populated into the knowledge base without authoritative verification.

### Alternatives Considered
- **Alternative 1: Hardcoded Rule Dictionaries in Python Modules:** Rejected. Violates configuration governance; requires code changes for regulatory updates.
- **Alternative 2: Unstructured Text Knowledge Base with RAG Vector Embeddings:** Rejected. Introduces vector database dependency, non-deterministic rule retrieval, and floating-point retrieval uncertainty.

### Consequences
- **Positive:** Zero-budget, local-first declarative governance. Audit-ready compliance rules. Clean architectural separation.
- **Negative:** Knowledge authors must write structured YAML definitions conforming to `knowledge_template.yaml`.
