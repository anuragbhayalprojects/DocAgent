# DocAgent — Product Blueprint

**Status:** Proposed v1.0 baseline for a new project  
**Date:** 30 October 2026

## 1. Vision

DocAgent is a **general-purpose, autonomous, local-first document intelligence agent**. A user provides documents, an objective, or both in natural language. DocAgent understands the task and available material, plans the work, selects relevant knowledge, skills, models and tools, executes a bounded workflow, verifies its results, and produces evidence-backed deliverables.

DocAgent is not an OCR application with a chatbot attached. Document ingestion, OCR, parsing and extraction are capabilities available to the agent. Financial, accounting, legal, corporate, regulatory and investment documents are priority initial domains, not hard-coded product limits.

## 2. Product principles

1. Agent-first: Agent Core owns task interpretation, planning, orchestration and completion decisions.
2. General-purpose: support multiple document formats, domains and task types; one file need not equal one document type.
3. Local-first and privacy-conscious: initial development and inference work locally without mandatory paid APIs or cloud dependencies.
4. Model-independent: provider/model choice is mediated through a gateway and capability registry.
5. Tool-driven: operations use typed, registered and permission-controlled tools.
6. Progressive context: retrieve only relevant policies, knowledge, skills and memory.
7. Evidence-backed: material findings trace to source evidence; calculations are reproducible.
8. Deterministic where possible: calculations and repeatable transformations use deterministic code.
9. Persistent and recoverable: tasks, events, checkpoints, outputs and errors are recorded.
10. Human-accountable: consequential actions and permission escalation require approval.
11. Extensible: add skills, knowledge, document categories, tools and models without redesigning the runtime.
12. Resource-conscious and observable: bounded execution and inspectable progress, errors and resource use without exposing private chain-of-thought.

## 3. Initial domains and use cases

Priority domains: financial, accounting, legal, corporate, regulatory, investment/due diligence, and general business documents.

Initial use cases:
- Annual report and financial statement analysis.
- Audit report and key audit matter review.
- SHA/SSA and contract review.
- MCA and corporate filing analysis.
- Monthly MIS analysis.
- Cross-document reconciliation.
- Due diligence support.
- Structured extraction with page-level evidence.
- Summarisation, comparison, issue identification and report generation.

The system must also handle unfamiliar material safely.

## 4. Three distinct understanding layers

| Layer | Question | Examples |
|---|---|---|
| File identification | What is the file technically? | PDF, DOCX, XLSX, image; digital/scanned/mixed PDF |
| Document understanding and classification | What does it represent? | Annual report, audit report, SHA, circular, MIS, presentation |
| User intent | What does the user want done? | Summarise, extract, compare, calculate, review, reconcile |

Classification supports primary/secondary labels, domain/type/subtype, multi-label classification, page/segment classification, mixed-document detection, metadata, confidence, evidence and unknown outcomes. Taxonomy is extensible configuration/data, not a closed code enum. Classification informs Agent Core; it does not replace agent planning.

## 5. Core capabilities

### Agent Core
Intent interpretation; task decomposition; planning; context retrieval; skill/tool/model selection; bounded execution; evaluation, replanning and recovery; checkpoints, cancellation and resumption; completion verification.

### Governance
Identity, purpose, limitations, ethos, guardrails, configuration precedence, permission broker, approval gates, audit and versioning.

### Document Intelligence
Ingestion and hashing; digital/scanned/mixed detection; rendering, parsing, OCR and layout analysis; document understanding and classification; segmentation; text/table/image/chart/value extraction; Canonical Document Object (CDO); evidence and layered validation.

### Knowledge
Initial domains: core document intelligence, financial, accounting, legal, corporate, regulatory, investment/due diligence and organisation-specific. Resources carry source, authority, jurisdiction, applicability, effective date, version, supersession and review status. Surface genuine conflicts; do not rely on a simplistic universal source hierarchy.

### Skills
Initial composite target: `annual-report-audit-analysis`. Future skills may include financial statement extraction, ratio/trend analysis, audit review, SHA/SSA analysis, MCA filing analysis, cap-table analysis, related-party review, cross-document reconciliation and due diligence reporting.

Each skill defines purpose, applicability, inputs, required knowledge/tools, procedure, outputs, verification, failure handling, version and approval status. Load skills progressively.

### Tools
Typed contracts define description, input/output schema, permission, dependencies, timeout/resource limits, errors and audit requirements. All tool execution passes through the permission broker. No arbitrary shell/code execution in the initial POC.

### Models
Provider-independent gateway with model registry, capability metadata, structured-output support, routing, retries/fallback, resource limits and version metadata. Benchmark local models/runtimes before choosing defaults.

### Memory
Three stores initially:
1. Working/task memory.
2. Episodic memory.
3. Curated memory, with separately tagged user preferences, organisation preferences, validated facts and reusable knowledge.

Do not automatically promote raw confidential documents or unverified conclusions into curated memory. Record relevant policy, skill, knowledge and configuration versions/hashes. Procedural memory is initially represented by the skills registry.

### Workflows and learning
Use deterministic workflows for repeatable sequences and bounded agent decisions for dynamic planning. Learning initially means evaluation, feedback capture and reviewed improvement proposals—not autonomous self-modification.

## 6. Canonical Document Object and evidence

The CDO is a versioned, extensible representation of source files and extracted content. It captures document identity/hash, metadata, modality, labels, segments, pages, sections, paragraphs, blocks, tables, figures, values, units, periods, entities, relationships, clauses, reading order, coordinates, evidence, extraction method/version, confidence, validation and corrections.

Start with Pydantic-defined structured JSON plus relational metadata in SQLite. Promote selected high-value records to relational tables only when justified.

Evidence grounding is not correctness. Apply:
1. Source grounding and page/coordinate traceability.
2. Extraction validation.
3. Semantic/type validation.
4. Mathematical validation.
5. Cross-document validation.
6. Human validation where risk or uncertainty warrants it.

Classify results as `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED` or `UNVERIFIED`. Calculations retain formula, inputs, units, periods and source references. Qualitative findings retain supporting passages and page references. OCR is not automatically ground truth.

## 7. Autonomy and governance

- Level 1: read, analyse, extract, calculate, compare and report.
- Level 2: permitted operations in an approved workspace, including creating files and updating authorised task records.
- Level 3: external or consequential actions; explicit approval required.

Initial POC: Level 1 autonomous; limited Level 2 in a controlled workspace; Level 3 disabled.

Configuration precedence:
1. System security restrictions.
2. Organisation mandatory policies.
3. Organisation context and ethos.
4. User preferences.
5. Task instructions.
6. Skill procedures.

Lower levels cannot override higher restrictions. Enforce policy in code, tool permissions and policy evaluation—not only prompts.

## 8. Execution and persistence

Use a bounded agent loop with explicit completion criteria and iteration, time, tool, model and resource limits. Hybrid execution:
- Agent loop for dynamic decisions.
- Deterministic functions for calculations and transformations.
- Deterministic workflows for repeatable sequences.
- Persistent task state for long-running work.

Initial persistence: current task-state record, append-only event history, persisted step/tool results, artifacts and checkpoints. Use idempotency keys for retryable writes where appropriate. Start with one worker and SQLite WAL, short transactions and busy timeout. Keep adapters replaceable. Separate pure transformations from I/O, model inference and persistence.

## 9. User experience

The eventual workspace provides conversational task entry/uploads, plan and concise action summaries, live progress, tool/skill activity, results/evidence/unresolved issues, task history, and configuration management.

Document review uses two panes: original document/page on the left; extracted text, tables, values, findings and evidence on the right. Support independent scrolling, adjustable widths and source-linked navigation/highlighting. Do not expose private chain-of-thought.

## 10. Technology direction

Initial direction: Python, FastAPI, Pydantic, React, TypeScript, SQLite WAL, FTS5, PyMuPDF, local model runtime, local filesystem, YAML/JSON/Markdown resources, pytest, structured logs/metrics/traces.

Benchmark Ollama versus MLX and candidate models/libraries before freezing choices. Candidates include Qwen2.5-VL 3B, Qwen2.5 7B, MinerU, PaddleOCR/PP-Structure, Docling, Surya and Marker. Verify Apple Silicon compatibility, quality, peak memory, latency and licensing. VLM is deferred unless validation demonstrates need. Review PyMuPDF and all dependency licences before internal/commercial distribution.

## 11. Initial POC non-goals

No microservices/Kubernetes, Redis/distributed queue, vector database without demonstrated need, multiple concurrent large models, multi-agent architecture, fine-tuning, autonomous self-modification, mandatory paid APIs, unrestricted shell/code execution or full enterprise deployment.

## 12. MVP and acceptance test

MVP: bounded autonomous agent + governance + tool/permission framework + model gateway + task persistence + document understanding + digital PDF intelligence + one composite `annual-report-audit-analysis` skill + evidence-backed report.

Acceptance scenario:
1. Upload annual report and audit report.
2. Identify file formats, document types, periods and mixed sections.
3. Interpret request and create plan.
4. Select skill, knowledge and tools.
5. Extract statements and audit observations.
6. Calculate ratios deterministically.
7. Cross-check figures and identify inconsistencies.
8. Verify evidence and flag uncertainty.
9. Generate structured report with page references and calculation traceability.
10. Persist task history, tool results, versions and artifacts.

## 13. Success criteria

Correctly distinguish file format, document type and user intent; handle multiple/mixed documents; route to skills while handling unknown types safely; produce evidence-grounded outputs with uncertainty; reproduce calculations; resume tasks safely; enforce policy outside prompts; run within local resource limits; and support new domains without runtime redesign.
