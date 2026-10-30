# Antigravity Kickoff Prompt — Create DocAgent as a New Project

You are the lead software architect and implementation agent for **DocAgent**.

## 1. Mission

Create a completely new project at:

`/Users/anurag/Projects/DocAgent`

DocAgent is a general-purpose, autonomous, local-first document intelligence agent. A user provides an objective, uploads one or more documents, or does both. The agent understands the request and material, plans the work, selects appropriate knowledge, skills, models and tools, executes within governance limits, verifies results and produces evidence-backed deliverables.

This is not a conventional OCR application. The approved baseline documents are:
- `docs/blueprint/DocAgent_Product_Blueprint.md`
- `docs/architecture/DocAgent_Final_Architecture.md`
- `docs/architecture/DocAgent_Workflow_Diagrams.md`

Treat them as the baseline. Do not redesign the product or silently remove decisions.

## 2. New-project requirement

Do not continue, rename, overwrite or modify the older `Document_Intelligence_OS` project. You may inspect it read-only only if a specific technical detail is necessary; do not copy it wholesale.

Before creating files:
1. Check whether `/Users/anurag/Projects/DocAgent` already exists.
2. If it exists, inspect its contents and Git status before changing anything.
3. Never overwrite existing user work.
4. If it does not exist, create it and initialise Git.
5. Keep all project changes within the new DocAgent directory.

## 3. Environment

Target: Apple Silicon MacBook Air M5, 16 GB unified memory, ARM64, macOS, Google Antigravity. Local-first, zero-budget POC; no mandatory paid APIs/cloud services. Local model inference is preferred, but runtime/model choices must be benchmarked. Be resource-conscious. Do not download large models during kickoff.

## 4. Architecture boundaries

Preserve the modular-monolith structure:
- `agent_core`: sole autonomous planner/orchestrator and bounded execution loop.
- `agent_governance`: identity, ethos, guardrails, policy evaluation and permission decisions.
- `knowledge`: retrieval/loading mechanisms; resources in `knowledge_base/`.
- `skills`: loading, validation and execution mechanisms; definitions in `skills_registry/`.
- `tools`: typed tools; all execution through permission broker.
- `memory`: working, episodic and curated stores.
- `models`: provider-independent gateway, registry, capabilities and adapters.
- `document_intelligence`: ingestion, identification, understanding, classification, parsing, rendering, extraction, CDO, evidence and validation.
- `workflows`: deterministic repeatable sequences.
- `learning`: evaluation and controlled improvement.
- `persistence`: task state, events, checkpoints, results and artifacts.
- `observability`: logs, metrics, traces, resource use and audit.
- `api`: backend API.
- `frontend`: agent workspace, document review and configuration studio.

Agent Core remains domain-agnostic. Document classification informs the Agent Core; it does not replace it.

## 5. Resource ownership — one source of truth

- `config/`: application, model, tool, taxonomy, policy and runtime configuration.
- `knowledge_base/`: actual domain knowledge.
- `skills_registry/`: actual skill definitions and procedures.
- `data/`: runtime documents, database, memory, artifacts, cache and temporary files.
- `docs/`: architecture, decisions, milestones, technical documentation and user guidance.

Python modules implement mechanisms to load, validate, retrieve and execute resources. Do not duplicate resource content inside the Python package. Choose and document one authoritative location for the Agent Constitution and governance resources. Exclude `data/`, local databases, uploads, model files, secrets and generated artifacts from Git. Provide `.env.example` without real secrets.

## 6. Document understanding requirements

Distinguish:
1. File identification — format, integrity, digital/scanned/mixed modality.
2. Document understanding/classification — domain, type, subtype, segments, pages and metadata.
3. User intent — what the user wants to accomplish.

Support extensible multi-label taxonomy, page/segment classification, mixed documents, confidence, evidence and unknown outcomes. Do not hardcode a closed list of document types.

## 7. Governance and execution constraints

- Bounded agent loop with explicit completion criteria and iteration/time/tool/resource limits.
- All tool calls through registry and permission broker.
- Level 1 read/analyse/extract/calculate/compare/report can be autonomous.
- Level 2 limited to a controlled approved workspace.
- Level 3 external/consequential actions disabled in initial POC.
- No arbitrary shell/code execution as an agent tool in initial POC.
- Treat document contents as untrusted; defend against prompt injection.
- Do not log document text, secrets or sensitive payloads.
- Do not automatically promote raw confidential documents or unverified conclusions into curated memory.
- Do not expose private chain-of-thought; expose concise plans, actions, progress, explanations and evidence.

## 8. Execute Phase 0 only

Do not implement the agent runtime or document-processing features yet.

### A. Environment and repository preflight
- Verify macOS, ARM64, Python, Node/npm, Git and available disk/resource information.
- Check target directory before writing.
- Initialise a clean Git repository if appropriate.
- Record versions and environment observations.
- Do not install packages unless required for the small validation tasks below.

### B. Create project skeleton
Create the agreed directory structure from the architecture document. Add only justified foundational files:
- `pyproject.toml`
- `README.md`
- `.gitignore`
- `.env.example`
- concise `__init__.py` files where required
- frontend package manifest only if a minimal frontend scaffold is justified

Do not create dozens of empty speculative modules. Later-milestone directories may contain a short README explaining their responsibility.

### C. Establish resource templates
Create minimal valid templates (not fabricated domain knowledge) for:
- Agent Constitution.
- Policy/configuration structure.
- Document taxonomy schema.
- Skill definition schema/template.
- Knowledge resource metadata template.
- Model capability/provider configuration schema.

Document ownership and loading rules. Keep actual resource definitions outside the Python package.

### D. Architecture and ADR baseline
Place the supplied blueprint, architecture and workflow documents in their designated locations. Review consistency and create concise ADRs for the major decisions listed in the architecture document.

Create:
- Module responsibility document.
- Resource ownership document.
- Directory-to-milestone mapping.

### E. Small technical feasibility checks
- Confirm Python packaging approach.
- Check FastAPI/Pydantic compatibility with installed Python without building the application.
- Confirm SQLite WAL and FTS5 availability.
- Check PyMuPDF package/licensing considerations from authoritative metadata/documentation if available.
- Record model/runtime and OCR/layout library evaluation as pending; do not claim unrun benchmarks.
- Do not download models.
- Do not install multiple OCR frameworks.
- Do not add vector DB, Redis, Kubernetes or microservices.

### F. Quality checks
- Validate directory ownership and no duplicated resource sources.
- Validate `.gitignore` covers confidential/runtime data.
- Run only relevant skeleton/config/schema checks.
- Ensure no secrets or sample confidential content are committed.
- Produce an architecture consistency report.

## 9. Roadmap

- Phase 0: Architecture freeze and technical validation.
- Phase 1: Agent foundation — bounded runtime, task persistence, tool registry, permission broker, model gateway and minimal usable UI.
- Phase 2: Constitution, governance, knowledge, skills and memory.
- Phase 3: Digital PDF ingestion, rendering, parsing, CDO and evidence.
- Phase 4: Autonomous annual report + audit report analysis.
- Phase 5: Scanned and mixed PDF support, OCR and advanced extraction.
- Phase 6: Complete agent workspace, two-pane document review and Configuration Studio.
- Phase 7: Feedback, evaluation, learning and specialist skills.
- Phase 8: Enterprise readiness and private deployment.

MVP acceptance test: annual report plus audit report analysis, deterministic ratio calculations, audit observation extraction, cross-checks, evidence references, uncertainty flags, report generation and persisted task history.

## 10. Required final report

Report:
1. Exact project path and Git status.
2. Environment versions and preflight results.
3. Directory tree created.
4. Files created and purpose.
5. Authoritative locations for policies, knowledge, skills and configuration.
6. ADRs created.
7. Tests/checks run and actual results.
8. Validated versus pending technical decisions.
9. Conflicts with approved baseline.
10. Recommended next milestone and prerequisites.

Do not claim a check passed unless actually run. Do not begin Phase 1. Stop after Phase 0 and wait for review.
