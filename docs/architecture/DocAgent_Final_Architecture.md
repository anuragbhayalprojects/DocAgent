# DocAgent — Final Architecture

**Status:** Proposed v1.0 baseline for a new project  
**Date:** 30 October 2026

## 1. Architecture decision

Adopt a **modular monolith** with a Python backend package, separate frontend and editable external resource directories. The architecture is agent-first, local-first, model-independent and extensible. Logical boundaries are authoritative; the directory tree is their implementation organisation.

## 2. High-level logical architecture

```mermaid
flowchart TB
    U[User: objective and/or files] --> FE[Agent Workspace]
    FE --> API[API and Session Interface]
    API --> AR[Agent Core Runtime]
    AR <--> GOV[Governance and Policy Engine]
    AR <--> MEM[Memory Manager]
    AR <--> KNOW[Knowledge Retrieval]
    AR <--> SK[Skills Registry and Loader]
    AR <--> TG[Tool Registry and Permission Broker]
    AR <--> MG[Model Gateway]
    TG --> DI[Document Intelligence Engine]
    TG --> AT[Analysis and Calculation Tools]
    TG --> VT[Verification Tools]
    TG --> FT[File and Export Tools]
    DI --> ID[File Identification]
    ID --> DU[Document Understanding]
    DU --> CL[Classification and Segmentation]
    CL --> PAR[Parsing, OCR and Extraction]
    PAR --> CDO[Canonical Document Object]
    CDO --> EV[Evidence and Validation]
    AR --> WF[Deterministic Workflows]
    AR --> P[Persistence and Checkpoints]
    AR --> OBS[Observability and Audit]
    P --> DB[(SQLite / Filesystem)]
    OBS --> LOG[Logs, Metrics and Traces]
    KNOW --> KB[(Knowledge Base)]
    SK --> SR[(Skills Registry)]
    GOV --> CFG[(Governance and Config Resources)]
    MG --> MR[(Model and Capability Config)]
    MEM --> MS[(Task / Episodic / Curated Memory)]
    AR --> OUT[Verified Deliverables]
    OUT --> FE
```

## 3. Responsibility boundaries

- **Agent Core (`agent_core`):** sole autonomous orchestrator; interprets intent, plans, assembles context, selects skills/tools/models, runs bounded loop, evaluates/replans and verifies completion. No domain-specific document rules and no bypass of permissions.
- **Governance (`agent_governance`):** identity, purpose, ethos, policy evaluation, configuration precedence, permissions, approvals and audit.
- **Document Intelligence (`document_intelligence`):** ingestion, identification, document understanding/classification, mixed-document segmentation, rendering, parsing, OCR, extraction, CDO, evidence and validation.
- **Skills (`skills`):** Python mechanisms to discover, validate, load and execute definitions stored in `skills_registry/`.
- **Knowledge (`knowledge`):** retrieval/indexing mechanisms for resources stored in `knowledge_base/`.
- **Tools (`tools`):** typed registered capabilities; every invocation passes through permission broker.
- **Models (`models`):** provider adapters and gateway; Agent Core requests capabilities rather than hard-coded providers.
- **Memory (`memory`):** working/task, episodic and curated stores.
- **Workflows (`workflows`):** deterministic repeatable sequences invoked by Agent Core.
- **Learning (`learning`):** evaluation, feedback and reviewed improvement proposals; no autonomous production mutation.
- **Persistence and observability:** task state, events, checkpoints, results, artifacts, logs, metrics, traces, resource monitoring and audit.

## 4. Document understanding and routing

Keep three concepts distinct:
1. File identification: format, integrity, digital/scanned/mixed status.
2. Document understanding/classification: domain, type, subtype, metadata, page/segment structure.
3. User intent: requested task, scope and deliverable.

Agent Core combines these with policy, knowledge and available skills to select a plan. Classification supports multi-label, page-level/segment-level labels, confidence, evidence, mixed-document and unknown outcomes. Taxonomy is external configuration, not a closed enum.

## 5. Canonical Document Object

Use a versioned Pydantic schema and structured JSON as the initial content representation, with relational metadata in SQLite. Capture identity, metadata, pages, segments, blocks, reading order, tables, figures, values, entities, clauses, evidence, coordinates, extraction method/version, confidence, validation and corrections. Promote selected records to relational tables only when justified.

## 6. Evidence and validation

Evidence grounding is distinct from correctness. Apply source, extraction, semantic, mathematical, cross-document and human validation as appropriate. Use `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED` and `UNVERIFIED`. Calculations retain formulas, inputs, units, periods and source references; qualitative findings retain passages and page references.

## 7. Runtime

Use a bounded agent loop with explicit completion criteria and iteration/time/tool/model/resource limits. Check policy before every tool invocation. Persist plans, steps, tool results and checkpoints. Support evaluation, bounded replanning, cancellation and safe resumption.

Hybrid approach: agent loop for decisions; pure deterministic functions for calculations; deterministic workflows for repeatable sequences; persistent task state for long-running tasks.

## 8. Persistence

Start with SQLite WAL and one worker, short transactions and busy timeout. Store current task state, append-only event history, step/tool results, checkpoints and artifacts. Use idempotency keys for appropriate retried writes. Cache keys include tool version, document version, normalised input and relevant configuration. Keep adapters replaceable for future PostgreSQL/object storage/queue.

## 9. Security and governance

- No arbitrary shell/code execution as an agent tool in initial POC.
- All tools registered and permission checked.
- Level 1 analysis autonomous; limited Level 2 in approved workspace; Level 3 disabled initially.
- Do not auto-store raw confidential documents or unverified conclusions in curated memory.
- Treat document content as untrusted input and defend against prompt injection.
- Do not log document contents or secrets.
- Apply file size/page limits and safe parsing.
- Maintain audit trails and version references.
- Do not expose private chain-of-thought.

## 10. Physical directory structure

```text
DocAgent/
├── src/
│   └── docagent/
│       ├── agent_core/
│       │   ├── runtime/
│       │   ├── planning/
│       │   ├── reasoning/
│       │   ├── task_manager/
│       │   ├── execution_loop/
│       │   ├── permissions/
│       │   └── orchestration/
│       ├── agent_governance/
│       │   ├── identity/
│       │   ├── ethos/
│       │   ├── guardrails/
│       │   └── configuration/
│       ├── knowledge/                 # retrieval/loading mechanisms only
│       ├── skills/                    # skill loading/validation/execution
│       ├── tools/
│       │   ├── registry/
│       │   ├── document_tools/
│       │   ├── analysis_tools/
│       │   ├── calculation_tools/
│       │   ├── verification_tools/
│       │   └── file_tools/
│       ├── memory/
│       │   ├── working/
│       │   ├── episodic/
│       │   └── curated/
│       ├── models/
│       │   ├── gateway/
│       │   ├── registry/
│       │   ├── capabilities/
│       │   └── providers/
│       ├── document_intelligence/
│       │   ├── ingestion/
│       │   ├── identification/
│       │   ├── document_understanding/
│       │   ├── classification/
│       │   ├── parsing/
│       │   ├── rendering/
│       │   ├── extraction/
│       │   ├── canonical_document/
│       │   ├── evidence/
│       │   └── validation/
│       ├── workflows/
│       ├── learning/
│       ├── persistence/
│       ├── observability/
│       └── api/
├── frontend/
│   ├── agent_workspace/
│   ├── document_review/
│   └── configuration_studio/
├── config/
│   ├── application/
│   ├── models/
│   ├── tools/
│   ├── document_taxonomy/
│   ├── policies/
│   └── runtime/
├── knowledge_base/
│   ├── core/
│   ├── financial/
│   ├── accounting/
│   ├── legal/
│   ├── corporate/
│   ├── regulatory/
│   ├── investment/
│   └── organisation/
├── skills_registry/
│   ├── document_analysis/
│   ├── financial_analysis/
│   ├── legal_analysis/
│   ├── corporate_analysis/
│   └── general/
├── data/
│   ├── raw/
│   ├── processed/
│   ├── database/
│   ├── memory/
│   ├── artifacts/
│   ├── cache/
│   └── temporary/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── evaluation/
│   ├── security/
│   └── fixtures/
├── docs/
│   ├── blueprint/
│   ├── architecture/
│   ├── governance/
│   ├── technical/
│   ├── decisions/
│   ├── milestones/
│   └── user_guide/
├── scripts/
├── pyproject.toml
├── README.md
├── .env.example
├── .gitignore
└── LICENSE
```

### Resource ownership rules

- `src/docagent/knowledge/` is retrieval/loading code; `knowledge_base/` is actual knowledge.
- `src/docagent/skills/` is runtime code; `skills_registry/` contains actual skill definitions.
- `src/docagent/agent_governance/` is governance mechanism code. Keep authoritative constitution/policy resources in one documented location, preferably `config/policies/` for policy configuration and `docs/governance/` for explanatory governance documents. Do not duplicate authoritative policy content.
- `config/` contains editable operational configuration and taxonomy.
- `data/` contains runtime/private data and is excluded from Git.
- `docs/` contains design and user documentation, not runtime policy sources unless explicitly designated.

## 11. Frontend

Initial UI: upload/task entry, plan/progress, result/evidence, task history. Later full workspace: skill/tool activity, Configuration Studio and two-pane document review (original page left, extracted content/findings right), independent scrolling, adjustable panes and evidence-linked navigation.

## 12. Technology and deployment

Initial direction: Python, FastAPI, Pydantic, React, TypeScript, SQLite WAL, FTS5, PyMuPDF, local model runtime and local filesystem. Benchmark Ollama versus MLX and candidate models/OCR libraries for Apple Silicon compatibility, quality, peak memory, latency and licensing. Avoid microservices, Kubernetes, Redis, vector DB and mandatory paid APIs in the initial POC.

## 13. ADRs to record

1. Modular monolith and Python package under `src/`.
2. Agent Core is sole autonomous orchestrator.
3. File identification, document classification and user intent are distinct.
4. Extensible multi-label taxonomy.
5. CDO v1: Pydantic JSON plus relational metadata.
6. Three-store memory.
7. Permission broker is sole tool execution path.
8. Bounded agent loop plus deterministic workflows.
9. SQLite WAL and one worker initially.
10. Provider-independent model gateway; benchmark before model selection.
11. Digital PDF first; scanned/mixed support designed from day one and implemented early.
12. No arbitrary shell/code execution in initial POC.
13. Evidence grounding and correctness are separate.
14. External resources have one authoritative source of truth.
15. Incremental frontend; two-pane review in later milestone.
16. Task FAILED is a terminal state (ADR-0016).
17. Subprocess step timeout and hard-kill execution enforcement (ADR-0017).
18. Capability-aware deterministic model routing (ADR-0018).
19. Structured output validation and schema repair (ADR-0019).
20. Cryptographic document ingestion and modality detection pipeline (ADR-0020).
21. Isolated subprocess execution runner with process-group hard kill (ADR-0021).
22. Permissive PDF inspection and licensing compliance strategy (ADR-0022).

### Authoritative Architecture Specifications
- [Agent Core Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/AGENT_CORE_ARCHITECTURE.md)
- [Agent Governance Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/AGENT_GOVERNANCE_ARCHITECTURE.md)
- [Tool Registry & Permission Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/TOOL_REGISTRY_AND_PERMISSION_ARCHITECTURE.md)
- [Model Gateway Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/MODEL_GATEWAY_ARCHITECTURE.md)
- [Document Ingestion Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/DOCUMENT_INGESTION_ARCHITECTURE.md)
- [Subprocess Isolation Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/SUBPROCESS_ISOLATION_ARCHITECTURE.md)

## 14. Architecture freeze acceptance

Every module has one responsibility; knowledge/skills/policies/configuration have no duplicate ownership; Agent Core is domain-agnostic; new document types and skills need no runtime redesign; tools are permission checked; tasks are bounded/observable/resumable; provenance is preserved; and the design is feasible for the local POC.
