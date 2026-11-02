# DocAgent

> **Autonomous, persistent, local-first, general-purpose document intelligence agent.**

DocAgent is an agentic document intelligence system designed for local execution. Users provide documents, an objective, or both using natural language. DocAgent interprets the objective, understands the technical format and document types, retrieves domain knowledge, selects appropriate skills and tools, executes a bounded runtime loop, and produces evidence-grounded, verified deliverables.

---

## Key Principles

1. **Agent-First**: Agent Core is the sole orchestrator of intent decomposition, planning, execution, and verification.
2. **Local-First & Zero Paid API Dependency**: Built to operate on local hardware (Apple Silicon M-series) without mandatory cloud dependencies.
3. **Tri-Layer Document Understanding**: Strict conceptual separation between technical *file identification*, semantic *document understanding/classification*, and *user intent*.
4. **Canonical Document Object (CDO)**: Structured, versioned document representation capturing hierarchy, tables, entities, reading order, and coordinates.
5. **Evidence Grounding vs. Correctness**: Every qualitative finding retains source page references; every numerical calculation retains formula, inputs, and units. Source citation does not equal factual validity.
6. **Strict Governance & Privacy**: Untrusted document parsing, zero prompt injection tolerance, bounded execution loops, and no arbitrary code execution. Private chain-of-thought is never exposed in logs or deliverables.

---

## Project Structure

```text
DocAgent/
├── src/docagent/              # Core modular monolith runtime
│   ├── agent_core/            # Sole autonomous planner & execution loop
│   ├── agent_governance/      # Policy evaluation & constitutional guardrails
│   ├── knowledge/             # Knowledge retrieval/indexing mechanisms
│   ├── skills/                # Skill discovery, validation & execution runtime
│   ├── tools/                 # Typed tools & permission broker
│   ├── memory/                # Working, episodic, and curated stores
│   ├── models/                # Provider-independent gateway & capability registry
│   ├── document_intelligence/ # Ingestion, classification, parsing, CDO, evidence
│   ├── workflows/             # Deterministic repeatable execution sequences
│   ├── learning/              # Evaluation & reviewed improvement proposals
│   ├── persistence/           # SQLite WAL persistence & task recovery
│   ├── observability/         # Structured audit logs, metrics & telemetry
│   └── api/                   # FastAPI application & streaming endpoints
├── config/                    # External operational configuration
│   ├── application/           # Server and application runtime settings
│   ├── models/                # Model capability definitions and routing rules
│   ├── tools/                 # Tool registry schemas and permission tiers
│   ├── document_taxonomy/     # Extensible document taxonomy schemas
│   ├── policies/              # Constitution and governance policy files
│   └── runtime/               # Execution timeouts, memory and step limits
├── knowledge_base/            # Domain knowledge resources (Financial, Legal, etc.)
├── skills_registry/           # Declarative skill definitions & procedures
├── data/                      # Local runtime data (Git-ignored: databases, caches, raw uploads)
├── frontend/                  # React + TypeScript user interfaces
├── tests/                     # Unit, integration, security, and evaluation tests
├── docs/                      # Architectural, technical, governance, and milestone documentation
├── scripts/                   # Verification, setup, and maintenance utilities
└── pyproject.toml             # Python packaging, linting, and test configuration
```

---

## Current Status: Milestone 2F.2 Accepted

- **Phase 1 & Phase 2A–2E**: Document Intelligence Foundation, Ingestion, Parsing, CDO Understanding, Transformation, and Evaluation accepted.
- **Phase 2F.1 (Unified Capability Catalog & Discovery Bridge)**: Implemented and audited. Single discovery bridge across 37 unified descriptors (tools, pipelines, recipes, models).
- **Phase 2F.2 (Declarative Skill Engine)**: Implemented, audited, hardened, and accepted. Enables deterministic multi-step skill composition with bounded retries, parameter interpolation, non-idempotent mutation guards, strict level 3 autonomy barriers, and defensive immutability.
- **Next Milestone: Phase 2F.3**: Early Vertical Slice (autonomous goal-directed orchestration integrating Planner, Catalog, and Skill Engine).

### Memory Subsystem Alignment
DocAgent enforces a 4-tier memory model:
1. **Working Memory** (`src/docagent/memory/working/`): In-progress task state, intermediate execution artifacts, and scratchpad.
2. **Episodic Memory** (`src/docagent/memory/episodic/`): Task execution traces, step logs, historical outcomes, and errors persisted in SQLite WAL.
3. **Curated Memory** (`src/docagent/memory/curated/`): Human-verified domain rules, verified facts, user corrections, and institutional knowledge.
4. **Procedural Memory** (`skills_registry/`, `src/docagent/skills/`): Approved declarative skills and recipes, indexed by `SkillRegistry` and safely executed by `SkillEngine`.

---

## Authoritative Baseline Documentation

- [Product Blueprint](file:///Users/anurag/Projects/DocAgent/docs/blueprint/DocAgent_Product_Blueprint.md)
- [Final Architecture](file:///Users/anurag/Projects/DocAgent/docs/architecture/DocAgent_Final_Architecture.md)
- [Workflow Diagrams](file:///Users/anurag/Projects/DocAgent/docs/architecture/DocAgent_Workflow_Diagrams.md)
- [Mandatory Graphify Protocol](file:///Users/anurag/Projects/DocAgent/docs/governance/DocAgent_Graphify_Development_Protocol.md)
- [Phase 0 Architecture Review](file:///Users/anurag/Projects/DocAgent/docs/architecture/PHASE_0_ARCHITECTURE_REVIEW.md)
- [Development Standards](file:///Users/anurag/Projects/DocAgent/docs/technical/DEVELOPMENT_STANDARDS.md)

---

## Development Setup

```bash
# 1. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Configure environment
cp .env.example .env

# 3. Run validation tests
python3 -m pytest tests/unit
python3 -m pytest tests/unit/test_skill_*.py tests/security/test_skill_*.py tests/integration/test_skill_*.py
python3 -m pytest  # Full repository regression suite (700 tests)
```

---

## License

MIT License. See [LICENSE](file:///Users/anurag/Projects/DocAgent/LICENSE) for details.
