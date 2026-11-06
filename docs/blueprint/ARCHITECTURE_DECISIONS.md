# DocAgent — Architectural Decision Records (ADRs)

**Document Reference:** `docs/blueprint/ARCHITECTURE_DECISIONS.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Approved Architecture Decisions  
**Date:** 2026-11-06  
**Context:** Document Intelligence Engine Architecture Refinement & Phase 1A Implementation Gate

---

## Index of Decisions

- [ADR-0027: Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2) Architecture & Deep Immutability](#adr-0027-domain-neutral-4-layer-canonical-document-object-cdo-v12-architecture--deep-immutability)
- [ADR-0028: WorkflowEngine Compilation to AgentCore TaskPlan DAGs](#adr-0028-workflowengine-compilation-to-agentcore-taskplan-dags)
- [ADR-0029: Dimension-Specific Quality Gates with Configurable Policy Thresholds and Decoupled Orchestration](#adr-0029-dimension-specific-quality-gates-with-configurable-policy-thresholds-and-decoupled-orchestration)
- [ADR-0030: Strict Separation of Faithful Reconstruction and Document Understanding](#adr-0030-strict-separation-of-faithful-reconstruction-and-document-understanding)
- [ADR-0031: Domain Knowledge Governance via Declarative Schema](#adr-0031-domain-knowledge-governance-via-declarative-schema)
- [ADR-0032: Comprehensive Table Cell State Semantics and Grid Integrity](#adr-0032-comprehensive-table-cell-state-semantics-and-grid-integrity)
- [ADR-0033: Lossless CDO Migration and Strict Asymmetric Downgrade Governance](#adr-0033-lossless-cdo-migration-and-strict-asymmetric-downgrade-governance)

---

## ADR-0027: Domain-Neutral 4-Layer Canonical Document Object (CDO v1.2) Architecture & Deep Immutability

### Status
**Approved** (Updated with Deep Immutability Specification)

### Context
The initial draft of the Document Intelligence Engine Blueprint proposed adding specialized models (such as `LegalClauseNode`) directly into the core `DocumentStructure` of the Canonical Document Object (CDO). While legal clause understanding is a required capability, embedding legal-specific structures directly into the generic CDO schema violates domain neutrality. If legal clauses are hardcoded into the core CDO, then financial tables, tax forms, engineering diagrams, and medical records would each demand schema extensions, resulting in schema bloat, high coupling, and fragility.

Furthermore, faithful extraction requires that raw extracted text, exact casing, punctuation, and table geometry be preserved immutably. However, simply setting Pydantic's `ConfigDict(frozen=True)` on top-level models is insufficient to guarantee true immutability:
1. If fields use mutable Python collections (`list[T]` or `dict[str, T]`), consumers can perform in-place mutations (e.g. `doc.reconstruction.pages[0].blocks.append(...)` or `cell.evidence_refs.clear()`) without triggering Pydantic's frozen attribute assignment check.
2. Direct references to internal nested structures can leak mutable state across pipeline stages.
3. Downstream analytical workflows require versioned revisions rather than destructive in-place edits.

### Decision
1. **Four-Layer Decoupling:** Refactor the CDO into four distinct, domain-neutral layers:
   - **Layer A: Source Evidence Layer (`CDOSourceEvidence`):** Immutable record of raw extracted text, exact casing, whitespace, 72 DPI bounding boxes, character/word coordinates, extraction method, processor name, processor version, and stable `evidence_id`.
   - **Layer B: Reconstructed Document Layer (`CDOReconstructedDocument`):** Domain-neutral structural representation of the original document: pages, sections, headings, paragraphs, lists, tables (with explicit cell states, row/col spans), figures, captions, footnotes, and reading sequences.
   - **Layer C: Derived Data Layer (`CDODerivedData`):** Normalized numeric, monetary, date, currency, and entity values. Every derived value references one or more Layer A `evidence_id`s. Source text is never overwritten.
   - **Layer D: Domain Interpretation Layer (`CDOInterpretation`):** Domain-neutral typed annotation container (`DomainAnnotation`). Specialized legal clause hierarchies, financial balance sheet equations, accounting ratio checks, risk indicators, and cross-section inconsistencies are modeled as typed annotations referencing Layer B elements and Layer A evidence IDs.
2. **Domain Neutrality:** Do not hardcode domain-specific models into the core CDO schema.
3. **Deep Immutability Contract:**
   - **Immutable Collections:** All collection fields across all models in Layers A, B, C, and D must use immutable sequence types (`tuple[T, ...]`) instead of `list[T]`. Mapping collections must use frozen mappings or immutable key-value tuples (`tuple[tuple[str, T], ...]`).
   - **Universal Model Freezing:** All nested models (`WordBox`, `EvidenceFragment`, `CDOTableCell`, `CDOTable`, `CDOPage`, `DocumentSequenceElement`, `NormalizedValue`, `DomainAnnotation`) must explicitly declare `model_config = ConfigDict(frozen=True, extra="forbid")`.
   - **Defensive Reference Protection:** Model accessors return immutable tuples. Any mutation attempt on attributes or nested collection elements must raise `ValidationError` or `TypeError`.
   - **Append-Only Source Evidence:** Layer A evidence fragments are strictly append-only across revisions. A new revision adds fragments to a new revision record or references existing evidence fragments by immutable `evidence_id`.
   - **Versioned Snapshots:** Any analytical correction or enrichment produces a new versioned CDO snapshot (`revision_number: int`, `parent_cdo_hash: str`), preserving audit history.
   - **Serialization Semantics:** Deserialization into `tuple[T, ...]` ensures parsed instances are immediately deeply immutable. When exporting to JSON/dict, tuples serialize to standard JSON arrays natively.

### Alternatives Considered
- **Alternative 1: Top-Level `frozen=True` with Mutable `list` Types:** Rejected. Allows accidental in-place mutation of nested lists and maps, breaking audit trails.
- **Alternative 2: Domain-Specific Polymorphic Subclasses (`LegalCDO`, `FinancialCDO`):** Rejected. Multi-domain documents (e.g. Annual Reports with legal governance and financial statements) break single-inheritance models.

### Consequences
- **Positive:** Universal domain neutrality, 100% thread-safe immutable sharing across pipeline tasks, guaranteed auditability.
- **Negative:** Code constructing models must pass tuples or use helper builders rather than mutating lists in-place. Mitigated by convenience constructors in Phase 1A.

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
- **Alternative 1: External Workflow Orchestrator (Temporal / Celery / Airflow):** Rejected. Incompatible with local-first, zero-budget, 16 GB Apple Silicon constraints.
- **Alternative 2: Independent Custom Workflow Runner in `src/docagent/workflows/`:** Rejected. Duplicates task state transitions, retry loops, permission checks, and database tables.

### Consequences
- **Positive:** Zero duplicate infrastructure. All workflows benefit immediately from governed execution, permission brokerage, audit events, crash resumption, and SQLite persistence.
- **Negative:** Workflow template syntax must conform to capabilities supported by `AgentCore` `TaskPlan` DAG execution.

---

## ADR-0029: Dimension-Specific Quality Gates with Configurable Policy Thresholds and Decoupled Orchestration

### Status
**Approved** (Updated with Policy Threshold Semantics and Decoupled Orchestration)

### Context
Previous pipeline stages utilized a single aggregate fidelity score or passive validation reports. However, a single aggregate score (e.g. 0.92) can dangerously conceal critical extraction failures, such as a dropped Net Profit figure in a financial table, a corrupted liability limitation in a legal agreement, or an invalid source citation. Furthermore:
1. Quality thresholds (e.g. 98% completeness, 95% reading order) are **configurable initial policy values**, not empirically validated production guarantees.
2. Hardcoding thresholds in application code violates configuration governance and prevents empirical tuning.
3. QA evaluation (measuring metrics and returning a deterministic decision) must not be entangled with QA orchestration (retries, fallback dispatching, pause transitions, and resumption).

### Decision
1. **Decouple QA Evaluation from QA Orchestration:**
   - **QA Evaluator (Pure Functional Logic):** Evaluates extracted pages/tables against defined quality dimensions and returns a deterministic `GateEvaluation(score, status, outcome, dimension_failures)`. Has no side effects and does not trigger retries or state changes.
   - **QA Orchestrator (`AgentCore` Integration):** Governs workflow retries, processor escalation, approval pauses, and resumptions using existing `AgentRuntime` mechanisms.
2. **Dimension-Specific Quality Dimensions:**
   Evaluate extraction against six independent dimensions:
   - **Dimension 1: Content Completeness** (character/token recall vs raw OCR source text).
   - **Dimension 2: Reading Order Fidelity** (sequence monotonicity across blocks and columns).
   - **Dimension 3: Structural Reconstruction** (preservation of headings, lists, sections, figures).
   - **Dimension 4: Table Geometry & Cell Integrity** (row/column alignment, span validation, cell states).
   - **Dimension 5: Source Evidence Mapping** (bidirectional coordinate traceability).
   - **Dimension 6: Extraction Confidence & Ambiguity** (model confidence, explicit uncertainty flagging).
3. **Non-Overridability of Critical Failures:**
   A critical missing value, invalid source mapping, or contradictory table grid must **never** be overridden by a high aggregate score. Any single gate failure triggers an explicit non-PASS outcome.
4. **Deterministic Gate Outcomes:**
   - **`PASS`:** All dimension thresholds satisfied; document proceeds to reasoning.
   - **`ESCALATE`:** Specific deficiency detected (e.g. low OCR confidence); page escalated to secondary processor. Maximum escalation depth = 1.
   - **`PAUSE_FOR_HUMAN_REVIEW`:** Ambiguity persists after escalation or critical inconsistency detected; task enters `WAITING_FOR_APPROVAL`.
   - **`FAIL`:** Fatal format corruption or unparseable input.
5. **Externalized Policy Configuration:**
   Thresholds, processor mappings, and escalation targets are externalized in `config/quality_gates.yaml` and classified as initial policy values pending empirical ground-truth calibration.

### Alternatives Considered
- **Alternative 1: Single Aggregate Score Threshold:** Rejected. Masks critical field errors behind high prose completeness.
- **Alternative 2: Entangled QA Engine with Embedded Task Loops:** Rejected. Duplicates task state machines and execution loops.

### Consequences
- **Positive:** Prevents silent hallucinations, separates verification logic from orchestration, allows dynamic threshold tuning via YAML.
- **Negative:** Requires initial ground-truth calibration benchmarks to refine policy thresholds across diverse document types.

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
- **Alternative 1: LLM-Driven Reconstructor (VLM OCR to Markdown):** Rejected. High hallucination risk, dropped table cells, altered numerical figures, and loss of exact bounding box coordinates.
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
- **Alternative 2: Unstructured Text Knowledge Base with RAG Vector Embeddings:** Rejected. Introduces vector database dependency and non-deterministic retrieval.

### Consequences
- **Positive:** Zero-budget, local-first declarative governance. Audit-ready compliance rules. Clean architectural separation.
- **Negative:** Knowledge authors must write structured YAML definitions conforming to `knowledge_template.yaml`.

---

## ADR-0032: Comprehensive Table Cell State Semantics and Grid Integrity

### Status
**Approved**

### Context
In tabular document extraction, an empty string `""` can represent fundamentally different scenarios:
1. The source document genuinely contains an empty cell at that grid location (e.g. a company reporting no preferred dividends).
2. The grid coordinate was unmapped due to an irregular layout, misaligned OCR box, or sparse table parsing.
3. The extractor attempted to parse the cell but timed out, clipped bounding boxes, or failed OCR.

Treating all non-text cells as a binary `is_blank=True` or `is_blank=False` causes severe defects:
- An unmapped or failed cell silently masquerades as a confirmed blank, corrupting financial balance sheets and audit calculations.
- Extraction failures are concealed rather than flagged for active QA escalation.
- Table grid geometries can become contradictory (overlapping spans, cells exceeding table bounds, missing coordinates).

### Decision
1. **Explicit Typed Cell State (`CellState` Enum):**
   Replace the binary `is_blank` boolean with an explicit typed enumeration:
   ```python
   class CellState(StrEnum):
       POPULATED = "POPULATED"
       BLANK_CONFIRMED = "BLANK_CONFIRMED"
       UNKNOWN = "UNKNOWN"
       UNMAPPED = "UNMAPPED"
       EXTRACTION_FAILED = "EXTRACTION_FAILED"
   ```
   - `BLANK_CONFIRMED`: Source document explicitly contains an empty cell at this grid position, verified by geometric whitespace evidence or cell delimiters.
   - `POPULATED`: Cell contains extracted text and references valid Layer A evidence IDs.
   - `UNKNOWN`: The extractor did not evaluate or could not determine content at this coordinate (e.g. clipped image boundary).
   - `UNMAPPED`: Grid coordinate exists in the $(R \times C)$ matrix, but no segment or token was aligned to it. **An unmapped cell must never silently become a confirmed blank.**
   - `EXTRACTION_FAILED`: Extraction was explicitly attempted on this cell, but the processor encountered an OCR error, parsing exception, or decoding fault.
2. **Backward-Compatible Property:**
   To maintain non-breaking compatibility with legacy consumers:
   ```python
   @property
   def is_blank(self) -> bool:
       """Returns True if and only if cell state is confirmed blank."""
       return self.state == CellState.BLANK_CONFIRMED
   ```
3. **Table Grid Geometric Integrity Rules:**
   Every `CDOTable` must validate against 5 mandatory geometric rules:
   - **Rule 1 (Coordinate Bounds):** $0 \le \text{row\_index} < \text{row\_count}$ and $0 \le \text{col\_index} < \text{col\_count}$.
   - **Rule 2 (Positive Spans):** $\text{row\_span} \ge 1$ and $\text{col\_span} \ge 1$.
   - **Rule 3 (Boundary Containment):** $\text{row\_index} + \text{row\_span} \le \text{row\_count}$ and $\text{col\_index} + \text{col\_span} \le \text{col\_count}$.
   - **Rule 4 (Collision & Overlap Rejection):** In the expanded grid, no two cells may claim the same coordinate $(r, c)$.
   - **Rule 5 (Full Grid Coverage Accounting):** Every position in the $\text{row\_count} \times \text{col\_count}$ matrix must be explicitly accounted for: either by an origin cell, a merged spanned cell (`is_merged=True`), an `UNMAPPED` cell, or a `BLANK_CONFIRMED` cell.

### Alternatives Considered
- **Alternative 1: Boolean `is_blank` with separate `is_unmapped` and `is_failed` flags:** Rejected. Leads to invalid states (e.g. `is_blank=True` and `is_failed=True` simultaneously). A single enum enforces mutual exclusivity.
- **Alternative 2: Permissive Silent Default to Blank:** Rejected. Destroys financial auditability and disguises OCR bugs.

### Consequences
- **Positive:** Accurate table reconstruction, prevents silent data corruption, enables Active QA Gate 4 to detect grid defects reliably.
- **Negative:** Requires table reconstructors to explicitly assign cell states. Legacy migration maps unmapped/unknown states conservatively.

---

## ADR-0033: Lossless CDO Migration and Strict Asymmetric Downgrade Governance

### Status
**Approved**

### Context
DocAgent has existing persisted CDO v1.1.0 records in SQLite databases, disk caches, and unit test fixtures. Upgrading to CDO v1.2.0 requires seamless migration. However, claims of "bidirectional compatibility" can be deceptive:
- Up-converting from v1.1 to v1.2 is additive (synthesizing evidence wrappers and mapping legacy structures into Layers A-D).
- Down-converting from v1.2 to v1.1 is inherently **lossy** if v1.2 contains granular token evidence, `UNMAPPED`/`EXTRACTION_FAILED` cell states, Layer C normalized entities, or Layer D domain annotations. Silently dropping this information during a downgrade destroys audit integrity.

### Decision
1. **Asymmetric Migration Governance:**
   - **Up-Conversion (v1.1 $\to$ v1.2): Fully Supported and Automatic.**
     - Up-conversion synthesizes `EvidenceFragment` records for legacy text blocks, marks them with `extraction_method="legacy_synthetic"` and `uncertainty_flags=["missing_legacy_provenance"]`.
     - Maps legacy `is_blank=True` to `state=CellState.BLANK_CONFIRMED`; non-blank empty strings become `state=CellState.UNKNOWN`.
     - Preserves the raw original v1.1 payload in `metadata.legacy_payload_archive` for auditability and rollbacks.
     - Records `cdo_version="1.2.0"`, `migrated_from="1.1.0"`, and `migration_timestamp`.
   - **Down-Conversion (v1.2 $\to$ v1.1): Permitted ONLY When 100% Lossless.**
     - Downgrade is permitted if and only if Layer C contains no derived entities, Layer D contains no domain annotations, and all table cells are either `POPULATED` or `BLANK_CONFIRMED`.
     - Any downgrade attempt that would discard evidence, provenance, non-trivial cell states, or annotations must **fail fast** by raising `IncompatibleSchemaDowngradeError` (or returning `DowngradeResult(success=False, loss_reasons=[...])`).
     - **Silent discarding of information is strictly prohibited.**
2. **Multi-Boundary Compatibility Contract:**
   Compatibility is explicitly established and tested across 6 distinct system boundaries:
   - **Boundary 1 (Python Property Accessors):** `cdo.pages`, `cdo.tables`, `cdo.blocks`, and `cdo.metadata` provide instant backward compatibility for legacy Python call sites.
   - **Boundary 2 (Pydantic Models):** `CanonicalDocumentObject` validates natively as v1.2; incoming v1.1 dictionaries are routed through `CDOMigrationAdapter`.
   - **Boundary 3 (SQLite Persistence):** `CanonicalDocumentRecord` tracks `cdo_version`. On read, legacy v1.1 records are up-converted on-the-fly.
   - **Boundary 4 (JSON Serialization):** Standard `model_dump_json()` emits v1.2. Legacy export methods can emit v1.1 format only if lossless checks pass.
   - **Boundary 5 (REST API Responses):** `GET /api/v1/documents/{id}/cdo` serves v1.2 natively with legacy field aliases, ensuring zero breaking changes for existing API clients.
   - **Boundary 6 (Frontend Workspace UI):** Reconstructed page views consume `reconstruction.pages` and `elements` through existing TypeScript interfaces without modification.

### Alternatives Considered
- **Alternative 1: Permissive Silent Lossy Downgrade:** Rejected. Dropping evidence or entity relationships silently violates DocAgent's core tenet of auditability.
- **Alternative 2: In-Place Database Migration Script:** Deferred. Rewriting historic SQLite records on disk is risky; on-the-fly adapter migration with lazy writes is safer and non-destructive.

### Consequences
- **Positive:** Guaranteed auditability, safe evolution of schemas, zero breakage of existing test fixtures or frontend consumers.
- **Negative:** Requires thorough test coverage across all 6 boundaries.
