# Phase 0 Architecture Review & Technical Feasibility Report

**Project:** DocAgent  
**Date:** 2026-10-30 (Updated in Phase 0.1)  
**Status:** Approved & Audited Baseline  
**Reviewer:** Lead Software Architect & Founding Engineer  

---

## 1. Scope of Review

This architecture review evaluates the approved DocAgent baseline package against the target development environment:
- **Authoritative Documents Reviewed:**
  - `docs/blueprint/DocAgent_Product_Blueprint.md`
  - `docs/architecture/DocAgent_Final_Architecture.md`
  - `docs/architecture/DocAgent_Workflow_Diagrams.md`
  - `docs/governance/DocAgent_Graphify_Development_Protocol.md`
- **Target Hardware / Environment:**
  - Apple Silicon MacBook Air M5 (ARM64)
  - 16 GB Unified Memory
  - macOS Darwin
  - Local-first, zero mandatory cloud/paid API budget

---

## 2. Technical Feasibility Assessment

### 2.1 Runtime Environment & Python Version Strategy
- **Status:** **VERIFIED & CONSTRAINED (PYTHON 3.13)**
- **Audit Findings:**
  - The initial environment assessment observed Python 3.15.1 (`python@3.15` via Homebrew), which represents an unreleased alpha build of Python lacking broad pre-compiled wheel support.
  - Homebrew also provides a stable, mature production installation of Python 3.13.17 (`/opt/homebrew/bin/python3.13`).
  - **Decision:** Constrain project Python compatibility in `pyproject.toml` to `requires-python = ">=3.12,<3.14"`. Python 3.13.17 is the designated baseline development runtime, ensuring full Apple Silicon acceleration and pre-compiled wheel availability across the ecosystem.

### 2.2 Dependency Architecture & Milestone Decoupling
- **Status:** **OPTIMIZED & MINIMAL FOOTPRINT**
- **Audit Findings:**
  - Heavy application frameworks (FastAPI, PyMuPDF, OCR libraries) should not be installed prematurely during initial foundation milestones.
  - **Decision:** Split dependencies into:
    - **Core Foundation:** `pydantic>=2.7.0`, `pyyaml>=6.0.1` (installed and verified).
    - **Development:** `pytest>=8.2.0`, `pytest-cov>=5.0.0`, `ruff>=0.5.0`, `mypy>=1.10.0`, `types-pyyaml>=6.0.12` (installed and verified).
    - **Milestone-Deferred:** `api` (FastAPI/Uvicorn/HTTPX for Phase 1), `pdf` (PyMuPDF for Phase 3), `ocr` (layout models for Phase 5).

### 2.3 Local Database & Search (SQLite WAL + FTS5)
- **Status:** **FEASIBLE & DIRECTLY TESTED**
- **Verification:**
  - Executed tests on Python 3.13.17 and SQLite 3.54.1.
  - Confirmed native Write-Ahead Logging (`PRAGMA journal_mode=WAL`) operates seamlessly on filesystem storage.
  - Confirmed native Full-Text Search 5 (`fts5`) virtual table creation and indexing succeed out-of-the-box.
- **Architectural Fit:**
  - Eliminates external database processes (PostgreSQL, Redis).
  - Single-writer serialization with short transactions and a 30s busy timeout satisfies local POC concurrency requirements.

### 2.4 Memory Budget Analysis (16 GB Unified Memory)
- **Status:** **FEASIBLE WITHIN STRICT BOUNDS**
- **Analysis:**
  - macOS and system UI overhead consume approximately 4.0 – 5.0 GB unified memory.
  - Available memory for DocAgent processes: ~10.0 – 11.0 GB.
  - DocAgent Python runtime, SQLite cache, and background processes consume ~150 – 350 MB.
  - Quantized Local LLMs:
    - 3B parameter model (e.g., Qwen2.5 3B Q4_K_M): ~2.0 – 2.5 GB RAM.
    - 7B parameter model (e.g., Qwen2.5 7B Q4_K_M): ~4.5 – 5.2 GB RAM.
  - **Budget Envelope:** Running a single 7B model or 3B model locally leaves 5.0 – 6.0 GB headroom, preventing OS memory thrashing or swap degradation.
  - **Constraint:** Running multiple concurrent large models or loading a heavy Vision-Language Model (VLM) concurrently with heavy OCR models will exceed the 16 GB budget. Sequential execution and model offloading must be enforced.

### 2.5 Document Parsing & Library Licensing (PyMuPDF / fitz)
- **Status:** **FEASIBLE WITH ADAPTER ISOLATION**
- **Analysis:**
  - PyMuPDF provides high-speed C-based text and coordinate extraction on Apple Silicon.
  - **Licensing Consideration:** PyMuPDF is licensed under GNU AGPL v3 (and commercial Artifex license). AGPL v3 is fully compliant for local execution, open-source projects, and internal research. If DocAgent is distributed commercially as a closed-source service in the future, an AGPL dependency could create copyleft distribution obligations.
  - **Mitigation:** The parsing adapter architecture in `document_intelligence/parsing/` cleanly isolates extraction calls behind an abstract interface, allowing drop-in substitution of permissive alternatives (such as `pypdfium2` [Apache-2.0] or `pdfplumber` [MIT]) without altering Canonical Document Object (CDO) structures.
  - Deferred to Phase 3.

### 2.6 Local Model Runtimes (Ollama vs. MLX)
- **Status:** **PENDING EMPIRICAL BENCHMARKING (PHASE 1)**
- **Analysis:**
  - Both Ollama and MLX-LM run natively on Apple Silicon Metal.
  - Ollama provides standard OpenAI-compatible REST endpoints and reliable structured JSON outputs.
  - MLX provides unified memory zero-copy inference with direct Metal acceleration.
  - **Decision:** As specified in ADR-0010, the Model Gateway abstracts runtime details. Benchmarking will be executed during Phase 1 under controlled task scenarios.

---

## 3. Architectural Risks & Mitigations

| Risk | Impact | Architectural Mitigation |
|---|---|---|
| **Python Version Drift** | Incompatible C-extension binary wheels or unstable builds. | Constrain `requires-python = ">=3.12,<3.14"` and standardize on Python 3.13.17. |
| **Premature Dependency Bloat** | Heavy build times and dependency conflicts. | Decouple core foundation (`pydantic`, `pyyaml`) from deferred milestone groups (`api`, `pdf`, `ocr`). |
| **Prompt Injection via Untrusted Documents** | Malicious PDF instructions manipulate agent tools. | Hardened Permission Broker enforces autonomy tiers outside LLM context. No arbitrary shell/code execution permitted. Untrusted document strings isolated in structured CDO blocks. |
| **Runaway Agent Loops** | Agent repeatedly replans without terminating. | `config/runtime/runtime_limits.yaml` enforces hard bounds: max 25 iterations per task, max 3 replans per step, and 300s task timeouts. |
| **Memory Leak in Long-Running Workflows** | Parsing large 300+ page PDFs could accumulate large object trees in RAM. | Process pages in bounded batches; flush intermediate extraction structures to disk/SQLite; maintain garbage collection discipline. |

---

## 4. Validated Decisions vs. Open Decisions

### Validated & Approved Decisions
- [x] Python 3.13 baseline with `requires-python = ">=3.12,<3.14"`.
- [x] Minimal dependency footprint: core vs milestone-deferred dependencies.
- [x] Modular monolith architecture organized under `src/docagent/` (ADR-0001).
- [x] Agent Core as sole autonomous orchestrator (ADR-0002).
- [x] Strict tri-layer document understanding separation (ADR-0003).
- [x] Externalized multi-label taxonomy in YAML (ADR-0004).
- [x] Versioned Pydantic CDO with SQLite relational indexing (ADR-0005).
- [x] Three-store memory architecture (ADR-0006).
- [x] Permission Broker gating all tool executions (ADR-0007).
- [x] Hybrid execution: bounded loop + deterministic functions (ADR-0008).
- [x] SQLite WAL persistence with single-writer concurrency (ADR-0009).
- [x] Provider-independent Model Gateway (ADR-0010).
- [x] Digital PDF first; OCR/scanned deferred to Phase 5 (ADR-0011).
- [x] Prohibition of arbitrary shell execution tools (ADR-0012).
- [x] Evidence grounding decoupled from correctness status (ADR-0013).
- [x] Single source of truth for external resources (ADR-0014).
- [x] Incremental frontend approach (ADR-0015).
- [x] Graphify activation and zero-cycle knowledge graph (Phase 0.1).

### Open Decisions Requiring Future Milestone Benchmarking
1. **Default Local Inference Engine**: Ollama vs. MLX benchmark results on M5 (scheduled for Phase 1).
2. **Default OCR/Layout Library**: Evaluation between Docling, PP-Structure, MinerU, and Surya (scheduled for Phase 5).
3. **PyMuPDF Permissive Backend Alternative**: Evaluation of `pypdfium2` as a drop-in permissive alternative (scheduled for Phase 3).
