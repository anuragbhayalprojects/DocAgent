# DocAgent Development Standards & Engineering Guidelines

**Target Audience:** Core Contributors, Antigravity AI Agents, and System Architects.

---

## 1. Core Engineering Principles

1. **Architecture Before Implementation:** Never introduce ad-hoc abstractions or cross-module shortcuts that contradict `docs/architecture/DocAgent_Final_Architecture.md`.
2. **Determinism Wherever Possible:** Mathematical operations, ratio calculations, document hash verifications, and parsing transformations must be pure, deterministic Python functions.
3. **Explicit Over Implicit:** Prefer explicit typed dataclasses or Pydantic models over arbitrary dicts or kwargs.
4. **Minimal Footprint by Default:** Do not install future milestone dependencies prematurely. Core foundation requires only `pydantic` and `pyyaml`.

---

## 2. Python Environment & Dependency Standards

### 2.1 Python Version
- **Designated Baseline:** Python 3.13.17 (`python@3.13` via Homebrew).
- **Supported Range:** `requires-python = ">=3.12,<3.14"`.
- Python 3.15 is prohibited for production development due to lack of stable C-extension pre-compiled wheels.

### 2.2 Dependency Structure
- **Core Foundation:** `pydantic>=2.7.0`, `pyyaml>=6.0.1`.
- **Development Tooling:** `pytest>=8.2.0`, `pytest-cov>=5.0.0`, `ruff>=0.5.0`, `mypy>=1.10.0`, `types-pyyaml>=6.0.12`.
- **Deferred Milestone Groups (Install only when implementing that milestone):**
  - `api`: `fastapi`, `uvicorn`, `httpx` (Phase 1).
  - `pdf`: `pymupdf` (Phase 3).
  - `ocr`: Layout parsing engines (Phase 5).

---

## 3. Code Quality & Formatting Standards

### 3.1 Toolchain Commands
All code must pass without warnings before being committed:
```bash
# 1. Formatting check & auto-format
.venv/bin/ruff format src tests scripts config

# 2. Linter check (auto-fixing imports)
.venv/bin/ruff check --fix src tests scripts config

# 3. Static type verification in strict mode
.venv/bin/mypy src tests scripts

# 4. Automated unit tests
.venv/bin/pytest tests/unit -v
```

### 3.2 Linter & Formatter Rules
- **Line Length:** Maximum 100 characters.
- **Quotes:** Double quotes for strings.
- **Rules Enforced:** `E`, `W`, `F`, `I` (isort import sorting), `B` (bugbear), `UP` (pyupgrade), `C4` (comprehensions), `SIM` (simplify).
- **Type Checking:** Strict mode enabled. Untyped function signatures and `Any` types are forbidden unless explicitly justified.

---

## 4. Module Boundaries & Resource Ownership

### 4.1 Import Direction Rules
- `agent_core` may import interfaces from `tools`, `models`, `persistence`, `memory`, `knowledge`, `skills`, and `agent_governance`.
- `document_intelligence` must NOT import from `agent_core`.
- `knowledge` and `skills` must NOT import from `agent_core`.
- Circular imports are strictly forbidden (verified via Graphify).

### 4.2 Resource Single Source of Truth
- **Never embed business or domain rules into Python code.**
- Domain knowledge belongs exclusively in `knowledge_base/`.
- Skill definitions belong exclusively in `skills_registry/`.
- The Agent Constitution belongs in `config/policies/constitution.yaml`.
- All database paths, server configurations, and thresholds must be externalized in `config/` or `.env`.

---

## 5. Security, Privacy & Safety Guardrails

1. **Treat All Document Content as Untrusted:**
   - Ingested files may contain malicious prompt injections designed to hijack the agent loop.
   - All tool parameters must be validated through strict Pydantic schemas before execution.
2. **No Arbitrary Shell or Code Execution:**
   - Tools executing arbitrary shell commands (`os.system`, `subprocess`, `bash`) or dynamic Python `eval()`/`exec()` are prohibited in the POC.
3. **Strict Privacy in Logs and Outputs:**
   - Do NOT log raw document texts, customer records, credentials, or private chain-of-thought tokens.
   - Observability traces must record action summaries, tool signatures, execution durations, and validation outcomes only.

---

## 6. Mandatory Graphify Protocol

Every task, milestone, bug fix, or refactor must comply with `docs/governance/DocAgent_Graphify_Development_Protocol.md`:
1. **Before Changes:** Check Graphify availability and inspect latest `graphify-out/GRAPH_REPORT.md`.
2. **During Changes:** Verify architectural boundaries and avoid unintended coupling or import cycles.
3. **After Changes:** Update the graph via:
   ```bash
   graphify . --code-only
   graphify cluster-only . --no-label
   ```
4. Verify that `graphify-out/GRAPH_REPORT.md` records zero import cycles.
