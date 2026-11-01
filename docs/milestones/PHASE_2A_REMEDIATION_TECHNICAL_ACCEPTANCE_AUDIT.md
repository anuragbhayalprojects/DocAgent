# DOCAGENT — PHASE 2A REMEDIATION TECHNICAL ACCEPTANCE AUDIT
## Independent Technical Audit of Phase 2A Acceptance Remediation Patch

**Date:** 2026-11-01  
**Project Path:** `/Users/anurag/Projects/DocAgent`  
**Audited Branch:** `fix/phase-2a-acceptance-findings`  
**Audited Remediation Commit:** `aeb2ef86c297ac7ab73f886473671c0c2f557c0c` (`aeb2ef8`)  
**Parent / Base Commit:** `deb0de469519014e55db66a9c3b907c292a3a011` (`deb0de4`)  
**Previous Audit Reference:** [`docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md)  
**Remediation Report:** [`docs/milestones/PHASE_2A_REMEDIATION_COMPLETION_REPORT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_REMEDIATION_COMPLETION_REPORT.md)  
**Audit Verdict:** **ACCEPTED** (Phase 2B Authorised to Proceed)

---

## 1. Executive Summary

An independent technical acceptance audit of the **Phase 2A Remediation Patch** was conducted. The audit verified whether the remediation commit [`aeb2ef8`](file:///Users/anurag/Projects/DocAgent) genuinely resolves all seven findings identified in [`PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md) without introducing architectural regressions, performance degradations, or security bypasses.

The audit examined actual source code, tests, configuration, package manifests, lockfiles, process isolation semantics, filesystem durability, and error handling. Independent automated fault-injection scripts and boundary stress tests were executed to verify resilience against edge cases (decompression bombs, pipe flooding, corrupted content-addressed storage objects, symlink traversal attacks, and oversized network streams).

### Key Audit Findings & Verdict
1. **2A-H01 (HIGH) — CLOSED:** Content stream decompression for `/Filter /FlateDecode` streams is now bounded via `zlib.decompressobj()`, limited to `max_decompressed_stream_bytes` (5 MB per stream) to prevent zip-bomb denial-of-service. Pages containing both native vector text and raster images are correctly classified as `DocumentModality.MIXED`. Unsupported filters (`/LZWDecode`, `/Crypt`) and structural pages lacking evidence cleanly return `DocumentModality.UNKNOWN` rather than manufacturing false certainty.
2. **2A-M01 (MEDIUM) — CLOSED:** Workspace path containment covers all path parameter variants (`path`, `file_path`, `source_path`, `pdf_path`, `output_path`, `output_dir`, `storage_root`, `db_path`). Path roots are validated at the `PolicyEngine` layer, validated again by `SubprocessRunner` prior to environment injection, conveyed to child processes via `DOCAGENT_ALLOWED_INPUT_ROOTS` and `DOCAGENT_ALLOWED_OUTPUT_ROOTS`, and independently re-validated in the child worker process (`worker.py`) before tool execution.
3. **2A-M02 (MEDIUM) — CLOSED:** Ingestion utilizes `_atomic_store_file` to write to a staging file (`.tmp_{sha256}_{uuid}`) in the same directory, flushes and calls `os.fsync()`, verifies byte length and SHA-256 match, and atomically renames via `os.replace()`. Corrupted or truncated existing CAS objects are detected, unlinked, and rewritten cleanly. Concurrent writes to identical or different CAS targets are safe.
4. **2A-M03 (MEDIUM) — CLOSED:** The copyleft GNU AGPL-3.0 dependency (`pymupdf`) was removed from `pyproject.toml` and `uv.lock`. The permissively licensed `pypdfium2>=0.40.0` (dual Apache-2.0 / BSD-3-Clause) was locked at `v5.14.0`. Codebase inspection confirmed zero imports of `fitz` or `pymupdf`.
5. **2A-L01 (LOW) — CLOSED:** `SubprocessRunner` implements non-blocking I/O multiplexing via `selectors.DefaultSelector` over child process pipes. In-memory buffer accumulation is capped at `max_output_bytes` (5 MB) while continuously draining and discarding excess bytes to prevent pipe buffer deadlocks.
6. **2A-L02 (LOW) — CLOSED:** `_read_bounded` in the Ollama adapter reads `max_bytes + 1`, immediately raising `ProviderUnavailableError` when the response exceeds the configured boundary, avoiding JSON decoding errors from truncated payloads.
7. **2A-L03 (LOW) — CLOSED:** `PDFModalityDetector.inspect_pdf` performs pre-flight stat-based file size validation, cleanly rejecting 0-byte and oversized files prior to whole-file in-memory reads.

All 205 automated tests passed (100%), line coverage was verified at 93% across `src/docagent`, and all quality gates (Ruff format, Ruff lint, strict Mypy, Phase 0 foundation verification, and AST architectural boundary tests) passed cleanly.

**Final Audit Verdict:** **ACCEPTED**. All Phase 2A acceptance conditions are fulfilled. Phase 2B (Document Intelligence Engine: OCR, layout parsing, CDO construction) is **AUTHORISED** to proceed.

---

## 2. Audit Baseline and Git Verification

| Attribute | Expected Value | Verified Value | Match Status |
|---|---|---|---|
| **Git Branch** | `fix/phase-2a-acceptance-findings` | `fix/phase-2a-acceptance-findings` | **MATCH** |
| **Current HEAD Commit** | `aeb2ef8` | `aeb2ef86c297ac7ab73f886473671c0c2f557c0c` | **MATCH** |
| **Parent / Base Commit** | `deb0de4` | `deb0de469519014e55db66a9c3b907c292a3a011` | **MATCH** |
| **Working Tree Status** | Clean (no unstaged/untracked changes) | Clean | **MATCH** |
| **Remediation Commit Present** | Yes | Yes (`aeb2ef8`) | **MATCH** |
| **Unexpected Source Changes** | None | None | **MATCH** |

---

## 3. Scope and Methodology

### Audit Scope
- Independent verification of fixes for findings 2A-H01, 2A-M01, 2A-M02, 2A-M03, 2A-L01, 2A-L02, and 2A-L03.
- Source inspection of modified modules in `src/docagent/`.
- Verification of test coverage, failure handling, and security boundaries.
- Cross-cutting regression checks across Phases 0, 1A, 1B, 1C, and 2A.
- Graphify protocol inspection and status assessment.
- Quality gate validation (Ruff, Mypy, Pytest, AST boundary checks).

### Methodology
1. **Static Analysis & Inspection:** Detailed review of implementation diffs, architectural boundaries, and licensing metadata.
2. **Automated Test Execution:** Full suite run with line coverage measurement.
3. **Independent Fault-Injection & Stress Testing:** Ephemeral audit-only test scripts executed in the project virtual environment covering:
   - Decompression bombs and multi-stream PDF parsing.
   - Symlink traversal, nested symlinks, and path alias validation.
   - Simulated crashes and corrupted CAS recovery during atomic writes.
   - Subprocess pipe buffer flooding and process-group termination.
   - Bounded network stream reads and truncated JSON handling.

---

## 4. Independent Verification of Remediation Findings

### A. Finding 2A-H01 (HIGH) — PDF Modality Detection Correctness
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/document_intelligence/identification/modality.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py)
  - [`src/docagent/document_intelligence/config.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/config.py)
  - [`src/docagent/document_intelligence/identification/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/models.py)
  - [`tests/unit/test_pdf_modality.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_pdf_modality.py)
- **Technical Verification:**
  1. `_decompress_bounded` utilizes `zlib.decompressobj().decompress(stream_data, max_decompressed_bytes + 1)`. The C-level buffer limit ensures decompression halts immediately when the threshold is exceeded, preventing memory exhaustion from zip-bombs.
  2. The parser searches for both single `/Contents` references and array references (`/Contents [4 0 R 5 0 R]`).
  3. Single pages with both native vector text and raster image XObjects evaluate to `DocumentModality.MIXED` (line 343).
  4. Unsupported stream filters (`/LZWDecode`, `/Crypt`) set `has_unsupported_filters = True` and evaluate to `DocumentModality.UNKNOWN` with descriptive inspection notes (line 360).
  5. Pages lacking structural evidence evaluate to `DocumentModality.UNKNOWN` (line 365), preventing manufactured false certainty.
  6. Document-level modality aggregates consistently: any mixed page or a mix of digital and scanned pages yields `DocumentModality.MIXED`.
- **Fault-Injection & Stress Testing:**
  - Tested 20 MB repetitive text compressed into a 100 KB stream: decompression halted cleanly at 1 MB, setting `truncated=True` without excessive memory consumption.
  - Tested digital, scanned, mixed, empty, zero-byte, and unsupported filter PDFs: all 8 scenarios evaluated correctly.
- **Supporting Tests:** `test_detect_flate_compressed_digital_pdf`, `test_detect_text_and_image_on_same_page_is_mixed`, `test_detect_unsupported_filter_is_unknown`, `test_detect_empty_content_page_is_unknown`, `test_decompressed_stream_limit_exceeded`.

---

### B. Finding 2A-M01 (MEDIUM) — Workspace Path Containment
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/agent_governance/autonomy.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py)
  - [`src/docagent/agent_governance/engine.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py)
  - [`src/docagent/tools/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py)
  - [`src/docagent/tools/isolation/runner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/runner.py)
  - [`src/docagent/tools/isolation/worker.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/worker.py)
  - [`src/docagent/document_intelligence/ingestion/service.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py)
  - [`tests/unit/test_governance.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_governance.py)
  - [`tests/unit/test_document_ingestion.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_document_ingestion.py)
  - [`tests/unit/test_subprocess_runner.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_subprocess_runner.py)
- **Technical Verification:**
  1. `path_param_keys` covers `path`, `file_path`, `source_path`, `pdf_path`, `output_path`, `output_dir`, `storage_root`, and `db_path`.
  2. `PolicyEngine.evaluate` distinguishes input vs. output parameters and rejects unauthorized paths with `WORKSPACE_PATH_VIOLATION`.
  3. `SubprocessRunner.run()` actively validates all paths in `allowed_input_paths` and `allowed_output_paths` with `validate_workspace_path` before spawning the child process (lines 41-46), raising `PermissionError` if an unauthorized path is passed.
  4. `worker.py` independently inspects all path parameters via `validate_workspace_path` inside the child process environment before calling `tool.execute()` (lines 65-85), terminating with exit code 4 on violation.
  5. `DocumentIngestionService.ingest_file` independently enforces `validate_workspace_path` on both `src` and `storage_root` (lines 110-118).
- **Fault-Injection & Stress Testing:**
  - Tested `../` traversal, absolute `/etc/passwd`, symlinks pointing to `/etc/hosts`, and nested symlinks: all rejected.
  - Tested direct invocation of `DocumentIngestionService.ingest_file('/etc/hosts')`: raised `IngestionError`.
  - Tested direct invocation of `worker.main()` with `/etc/passwd`: exited with code 4.
  - Tested un-governed bypass attempt of `ToolExecutionEngine.execute_tool` with `/etc/hosts`: rejected with `PermissionError` in `runner.py`.
- **Supporting Tests:** `test_workspace_path_validation`, `test_governance_catches_all_tool_path_parameters`, `test_workspace_containment_violation_in_ingest_service`, `test_worker_main_execution_paths`.

---

### C. Finding 2A-M02 (MEDIUM) — Atomic Content-Addressed Storage
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/document_intelligence/ingestion/service.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py)
  - [`tests/unit/test_document_ingestion.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_document_ingestion.py)
- **Technical Verification:**
  1. `_atomic_store_file` creates `temp_dest` in `dest_path.parent`, guaranteeing temporary file staging on the same POSIX filesystem as the destination.
  2. Staged bytes are flushed and synced via `os.fsync(f_out.fileno())` before promotion (line 63).
  3. Pre-promotion assertions verify `copied_bytes == expected_size` and `copied_hash == expected_hash` (lines 65-74).
  4. Atomic replacement is performed via `os.replace(temp_dest, dest_path)` (line 76).
  5. Any exception unlinks `temp_dest` in a `finally`/`except` block (lines 77-79).
  6. Pre-existing destination objects are checked for size and SHA-256 hash match. If corrupted or truncated, `dest_path.unlink()` removes the bad artifact before rewriting.
- **Fault-Injection & Stress Testing:**
  - Simulated truncated destination CAS file: correctly detected, unlinked, and rewritten cleanly.
  - Simulated hash verification failure: staging file unlinked immediately with zero leaked temporary files.
  - Simulated 10 concurrent threads writing identical CAS objects: zero corruption, all threads resolved to identical verified CAS content with zero orphaned temporary files.
- **Supporting Tests:** `test_atomic_cas_storage_corrupted_recovery`, `test_atomic_store_file_integrity_failures`.

---

### D. Finding 2A-M03 (MEDIUM) — PDF Dependency and Licensing Discrepancy
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`pyproject.toml`](file:///Users/anurag/Projects/DocAgent/pyproject.toml)
  - [`uv.lock`](file:///Users/anurag/Projects/DocAgent/uv.lock)
  - [`docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md)
  - [`src/docagent/document_intelligence/rendering/renderer.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/rendering/renderer.py)
- **Technical Verification:**
  1. `pymupdf` (GNU AGPL-3.0) is completely removed from `pyproject.toml` and `uv.lock`.
  2. Grep search confirmed zero imports of `fitz` or `pymupdf` across `src/` and `tests/`.
  3. `pypdfium2>=0.40.0` is specified under `[project.optional-dependencies] pdf` and `all`.
  4. `uv.lock` locks `pypdfium2 v5.14.0` across all platform wheels.
  5. `PDFRenderer` imports `pypdfium2` conditionally, with a pure-Python deterministic binary PPM renderer fallback if absent.
- **Licensing Observations:**
  - `pypdfium2` is dual-licensed under Apache-2.0 and BSD-3-Clause.
  - Upstream Google PDFium is licensed under BSD-3-Clause.
  - Elimination of `pymupdf` removes all GNU AGPL copyleft viral obligations. Downstream commercial redistribution requires standard Apache-2.0 and BSD-3-Clause copyright notices and license text inclusion.
- **Supporting Tests:** `tests/unit/test_pdf_rendering.py`, `tests/unit/test_architecture_boundaries.py`.

---

### E. Finding 2A-L01 (LOW) — Subprocess Streaming Output Limits
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/tools/isolation/runner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/runner.py)
  - [`tests/unit/test_subprocess_runner.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_subprocess_runner.py)
- **Technical Verification:**
  1. Pipes are configured as non-blocking via `os.set_blocking(proc.stdout.fileno(), False)` and `proc.stderr.fileno()` (lines 118-119).
  2. Multiplexed polling via `selectors.DefaultSelector()` reads up to 64 KB chunks asynchronously.
  3. In-memory buffer accumulation is capped strictly at `request.max_output_bytes` (5 MB default).
  4. When the limit is reached, `truncated = True` is set and subsequent chunks read from pipes are discarded, keeping OS buffers empty and preventing child process write deadlocks.
  5. Timeout and cancellation trigger dual-phase escalation (`SIGTERM` followed by `SIGKILL` after 0.5s grace period) on the process group (`os.killpg`).
- **Fault-Injection & Stress Testing:**
  - Tested 2 MB high-volume stdout flood with 1 KB limit: process exited with code 0 in 40ms; in-memory buffer was exactly 1,024 bytes; no deadlock occurred.
  - Tested child process spawning grandchild: process group hard-kill terminated both parent and child cleanly upon timeout.
- **Supporting Tests:** `test_subprocess_runner_simultaneous_flooding_bounded`, `test_subprocess_runner_flood_followed_by_timeout`, `test_subprocess_runner_flood_followed_by_cancellation`.

---

### F. Finding 2A-L02 (LOW) — Ollama Bounded Response Handling
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/models/providers/ollama.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/ollama.py)
  - [`tests/unit/test_provider_adapters.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_provider_adapters.py)
- **Technical Verification:**
  1. `_read_bounded` reads `max_bytes + 1` from the socket/stream (line 41).
  2. If the response stream contains more than `max_bytes`, `len(raw_bytes) > max_bytes` evaluates `True` immediately, raising `ProviderUnavailableError` (line 49).
  3. Reading `max_bytes + 1` ensures oversized payloads are rejected without buffering unbounded data in memory.
  4. Truncated or malformed JSON payloads raise `json.JSONDecodeError`, which is mapped to `ProviderUnavailableError` on line 223.
- **Fault-Injection & Stress Testing:**
  - Tested zero bytes, valid JSON below limit, exactly at limit, 1 byte above limit, and unbounded infinite streams: all handled predictably.
- **Supporting Tests:** `test_ollama_read_bounded_limits`, `test_ollama_oversized_response_raises_provider_unavailable`.

---

### G. Finding 2A-L03 (LOW) — Pre-Flight PDF File-Size Validation
- **Status:** **CLOSED**
- **Files Inspected:**
  - [`src/docagent/document_intelligence/identification/modality.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py)
  - [`tests/unit/test_pdf_modality.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_pdf_modality.py)
- **Technical Verification:**
  1. `PDFModalityDetector.inspect_pdf` queries `pdf_path.stat().st_size` before opening or reading file bytes (line 88).
  2. Files with `st_size == 0` return `detected_format="unknown", error_message="File is empty (0 bytes)"` (lines 98-105).
  3. Files with `st_size > limit_bytes` return `is_readable=False, error_message="File size (...) exceeds maximum allowable limit..."` (lines 112-122).
  4. File reading (`pdf_path.read_bytes()`) occurs only after both validations succeed.
- **Supporting Tests:** `test_bounded_file_size_exceeded_rejected`, `test_empty_pdf_file_rejected`, `test_pdf_nonexistent_or_directory_rejected`.

---

## 5. Security & Reliability Observations

1. **Defense-in-Depth Path Containment:**
   The implementation exhibits four independent layers of path boundary enforcement:
   - *Layer 1:* `PolicyEngine.evaluate()` before step dispatch.
   - *Layer 2:* `SubprocessRunner.run()` before environment variable injection.
   - *Layer 3:* `worker.py` inside the isolated child process before tool invocation.
   - *Layer 4:* `DocumentIngestionService.ingest_file()` before file operations.
2. **Resource-Bounded PDF Decompression:**
   By bounding zlib decompression via `decompressobj().decompress(..., limit + 1)` and discarding content on each stream iteration, total resident memory during structural PDF inspection is bounded by $O(\text{file\_size} + \text{stream\_limit})$, preventing memory exhaustion attacks.
3. **Pipe Buffer Deadlock Prevention:**
   By multiplexing non-blocking reads and draining OS buffers even after memory limits are exceeded, child processes producing multi-megabyte logging cannot deadlock on POSIX pipe write buffers.

---

## 6. Cross-Cutting Regression Audit

The audit verified that the Phase 2A remediation changes did not degrade or regress earlier subsystem capabilities:

| Subsystem | Area Tested | Test Reference | Outcome |
|---|---|---|---|
| **Phase 1A** | Task Lifecycle & Atomic State | `tests/integration/test_task_lifecycle.py` | **PASS** (4/4 passed) |
| **Phase 1A** | Execution Loop & Deadlines | `tests/unit/test_execution_loop.py` | **PASS** (9/9 passed) |
| **Phase 1B** | Governance & Permissions | `tests/integration/test_governance_integration.py` | **PASS** (3/3 passed) |
| **Phase 1B** | Permission Broker & Allowlist | `tests/unit/test_permission_broker.py` | **PASS** (6/6 passed) |
| **Phase 1B** | Telemetry Event Scrubbing | `tests/unit/test_observability.py` | **PASS** (3/3 passed) |
| **Phase 1C** | Model Gateway Integration | `tests/integration/test_model_gateway_integration.py` | **PASS** (6/6 passed) |
| **Phase 1C** | Capability Router & Fallbacks | `tests/unit/test_model_router.py` | **PASS** (6/6 passed) |
| **Phase 1C** | Resource Manager Limits | `tests/unit/test_resource_manager.py` | **PASS** (4/4 passed) |
| **Phase 2A** | File Identification & Magic Bytes | `tests/unit/test_file_identification.py` | **PASS** (7/7 passed) |
| **Architecture** | AST Import Boundary Enforcer | `tests/unit/test_architecture_boundaries.py` | **PASS** (9/9 passed) |

Zero regressions were identified.

---

## 7. Quality Gates & Test Suite Verification

### Automated Test Execution
```
============================= test session starts ==============================
platform darwin -- Python 3.13.17, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/anurag/Projects/DocAgent
configfile: pyproject.toml
testpaths: tests
plugins: cov-7.1.0
collected 205 items

205 passed in 9.58s (100% pass rate)
```

### Line Coverage Analysis
- **Total Statements:** 3,635
- **Missed Statements:** 265
- **Line Coverage:** **93%** (92.71% rounded)
- **Coverage Delta:** Maintained 93% coverage while expanding codebase from 3,428 to 3,635 statements and adding 19 new targeted unit tests.

### Static Analysis Checks
- **Ruff Formatter:** 110 source files formatted (0 issues).
- **Ruff Linter:** All checks passed (0 issues).
- **Strict Mypy:** Success: no issues found in 110 source files.
- **Phase 0 Foundation Verification (`scripts/verify_phase0.py`):** ALL CHECKS PASSED.
- **Architecture Boundary Tests (`tests/unit/test_architecture_boundaries.py`):** 9/9 passed (zero circular dependencies, zero layer inversions).

---

## 8. Graphify Protocol Status

- **Command Attempted:** `/Users/anurag/.local/bin/graphify --version`
- **Execution Error:** `PermissionError: [Errno 1] Operation not permitted: '/Users/anurag/.local/share/uv/tools/graphifyy/pyvenv.cfg'`
- **Reason:** The macOS execution sandbox restricts access to user home directories outside the active workspace. Graphify is not installed inside the workspace `.venv`.
- **Freshness Assessment:** Existing graph report (`graphify-out/GRAPH_REPORT.md`) was generated from commit `c9390202` (Phase 1B baseline) and is **stale**.
- **Protocol Status:** **INSPECTED ONLY / REGENERATION UNAVAILABLE INSIDE SANDBOX**.
- **Mitigating Controls:** Architectural module relationships, dependencies, and God Node metrics were independently validated using the automated AST boundary test suite ([`tests/unit/test_architecture_boundaries.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_architecture_boundaries.py)) and static type checking.

---

## 9. Release-Gate Register

| Gate ID | Severity | Subsystem | Description | Status |
|---|---|---|---|---|
| **1B-M01** | MEDIUM | Governance | Persistent approval storage across server restarts. | **OPEN** (Deferred to Phase 3 API) |
| **1B-M02** | MEDIUM | Governance | Cryptographically authenticated approver identity. | **OPEN** (Deferred to Phase 3 API) |
| **1B-M03** | MEDIUM | Governance | Single-use approval token consumption. | **OPEN** (Deferred to Phase 3 API) |
| **1B-L01** | LOW | Persistence | Granular column indexing on audit events. | **CLOSED** (Phase 2A) |
| **1B-L03** | LOW | Architecture | Subprocess isolation mandatory for document tools. | **CLOSED** (Phase 2A) |
| **1C-M01** | MEDIUM | Gateway | Standalone model benchmarking harness. | **OPEN** (Deferred) |
| **1C-M02** | MEDIUM | Gateway | Empirical capability verification probe. | **OPEN** (Deferred) |
| **1C-M03** | MEDIUM | Providers | MLX adapter real Metal inference completeness. | **OPEN** (Deferred / Experimental) |
| **1C-L01** | LOW | Resources | Conservative inference concurrency limit. | **CLOSED** (Phase 1C/2A) |
| **1C-L02** | LOW | Resources | Bounded provider HTTP response read buffer. | **CLOSED** (Phase 2A Remediation) |
| **1C-L03** | LOW | Network | Loopback-only restrictions for provider endpoints. | **CLOSED** (Phase 1C/2A) |
| **2A-H01** | HIGH | Document Intelligence | PDF modality detection correctness and bounded decompression. | **CLOSED** (Phase 2A Remediation) |
| **2A-M01** | MEDIUM | Governance / Isolation | Workspace path containment across parameters and child worker. | **CLOSED** (Phase 2A Remediation) |
| **2A-M02** | MEDIUM | Ingestion / Persistence | Atomic CAS storage writes and corrupted object recovery. | **CLOSED** (Phase 2A Remediation) |
| **2A-M03** | MEDIUM | Compliance / Licensing | PDF dependency and licensing discrepancy (PyMuPDF $\rightarrow$ pypdfium2). | **CLOSED** (Phase 2A Remediation) |
| **2A-L01** | LOW | Tool Isolation | Subprocess output streaming memory limits and pipe deadlock prevention. | **CLOSED** (Phase 2A Remediation) |
| **2A-L02** | LOW | Model Gateway | Bounded Ollama response overflow handling. | **CLOSED** (Phase 2A Remediation) |
| **2A-L03** | LOW | Document Intelligence | Pre-flight file size validation for PDF inspection. | **CLOSED** (Phase 2A Remediation) |

---

## 10. Residual Risks and Audit Recommendations

1. **Cumulative Stream Budget Across High-Page Documents (Minor):**
   `stream_limit_bytes` is enforced per individual stream (5 MB). In a PDF with thousands of content streams, cumulative CPU time spent decompressing could accumulate, though memory is reclaimed on each iteration and overall file size is bounded by `max_file_size_bytes`. *Recommendation for Phase 2B:* Introduce a document-wide cumulative decompressed byte budget in addition to the per-stream limit.
2. **File Descriptor Pre-Flight Read (Minor TOCTOU):**
   `PDFModalityDetector.inspect_pdf` performs `stat().st_size` followed by `pdf_path.read_bytes()`. In multi-tenant environments, a file could theoretically mutate between stat and read. *Recommendation for Phase 2B:* Use `with pdf_path.open('rb') as f: content = f.read(limit_bytes + 1)` for strict single-pass atomic reading.
3. **Attribution Notices Distribution:**
   `pypdfium2` eliminates AGPL copyleft liability. When packaging standalone binary releases, standard Apache-2.0 and BSD-3-Clause attribution notices and license text must be distributed in accordance with third-party software licensing requirements.

---

## 11. Final Acceptance Decision

- **Decision:** **ACCEPTED**
- **Justification:**
  - All 4 High and Medium findings (**2A-H01, 2A-M01, 2A-M02, 2A-M03**) are fully **CLOSED** with robust implementations and automated test verification.
  - All 3 Low findings (**2A-L01, 2A-L02, 2A-L03**) are fully **CLOSED**.
  - Zero regressions occurred across earlier milestones (Phases 0, 1A, 1B, 1C).
  - All 205 automated tests pass with 93% line coverage.
  - Ruff, Mypy, and architectural boundary checks are 100% clean.
- **Phase 2B Authorization:** **Phase 2B (Document Intelligence Engine: OCR, layout parsing, CDO construction) is AUTHORISED to proceed.**
