# DOCAGENT — PHASE 2A REMEDIATION COMPLETION REPORT
## Document Ingestion, File Identification & Subprocess Isolation Remediation Patch

**Date:** 2026-10-31  
**Project:** `/Users/anurag/Projects/DocAgent`  
**Branch:** `fix/phase-2a-acceptance-findings`  
**Base Audit Commit:** `deb0de4`  
**Audit Reference:** [`docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md)  
**Remediation Verdict:** **ALL FINDINGS RESOLVED (READY FOR PHASE 2B)**  

---

## 1. Executive Summary

Following the independent technical acceptance audit of **Phase 2A: Document Ingestion, File Identification & Subprocess Isolation**, a focused reliability, security, and licensing remediation patch was implemented on branch `fix/phase-2a-acceptance-findings`.

Every finding was remediated following strict Test-Driven Development (TDD) discipline: automated failing tests were written first, reproducing the specific failure condition, before implementing the architectural fix.

### Key Remediation Accomplishments
1. **FlateDecode Content Stream Decompression (2A-H01):** Implemented memory-bounded stream decompression using `zlib.decompressobj()`, bounded by `max_decompressed_stream_bytes` (5 MB per stream) to prevent zip-bomb denial-of-service. Single pages containing both vector text operators and raster image XObjects are correctly classified as `MIXED`. Unparsed filters (`/LZWDecode`, `/Crypt`) and empty content structures default to `UNKNOWN` with descriptive inspection notes rather than manufacturing false certainty.
2. **End-to-End Workspace Containment (2A-M01):** The `PolicyEngine` now inspects all path parameter variants (`source_path`, `pdf_path`, `output_path`, `output_dir`, `storage_root`, `db_path`). The `ToolExecutionEngine` extracts and conveys authorized roots to isolated subprocesses via `DOCAGENT_ALLOWED_INPUT_ROOTS` and `DOCAGENT_ALLOWED_OUTPUT_ROOTS`. The isolated worker CLI (`worker.py`) executes pre-flight `validate_workspace_path` checks inside the child process before dispatching tools.
3. **Atomic Content-Addressed Storage & Corruption Recovery (2A-M02):** Replaced direct `shutil.copy2` with `_atomic_store_file`, staging incoming files to `.tmp_{sha256}_{uuid}`, flushing and syncing to disk via `os.fsync()`, verifying byte count and SHA-256 hash match, and promoting atomically via `os.replace()`. Self-healing logic detects existing truncated or corrupted CAS files, unlinks them, and cleanly rewrites.
4. **Licensing & Dependency Reconciliation (2A-M03):** Completely eliminated GNU AGPL-3.0 copyleft liability by replacing `pymupdf` with `pypdfium2>=0.40.0` (Apache-2.0 / BSD-3-Clause) in `pyproject.toml` and updating `uv.lock`. Verified zero imports of `fitz` or `pymupdf` across the codebase.
5. **Streaming Subprocess Output Buffer Limits (2A-L01):** Replaced post-facto buffer slicing with non-blocking I/O multiplexing via `selectors.DefaultSelector`. The parent process consumes output in 64 KB chunks, strictly bounds memory accumulation at `max_output_bytes` (5 MB), and continuously drains and discards excess bytes to avoid OS pipe deadlocks.
6. **Ollama Bounded Response Overflow Handling (2A-L02):** Updated `_read_bounded` to request `max_bytes + 1`, cleanly raising `ProviderUnavailableError` when response size exceeds limits rather than passing truncated bytes to JSON decoders.
7. **Pre-Flight Bounded File Reading (2A-L03):** `PDFModalityDetector.inspect_pdf` performs `os.stat` validation before reading bytes, rejecting 0-byte empty files and files exceeding `max_file_size_bytes`.

All 205 automated tests pass (100%), line coverage across `src/docagent` is 93%, and Ruff formatting, Ruff linting, and Mypy strict type checks are completely clean.

---

## 2. Remediated Findings Matrix

| Finding ID | Severity | Category | Description | Resolution Status |
|---|---|---|---|---|
| **2A-H01** | HIGH | Document Intelligence | PDF modality decompression blindness, manufactured certainty, and mixed page handling. | **RESOLVED & VERIFIED** |
| **2A-M01** | MEDIUM | Governance / Isolation | Parameter path evasion in governance engine and child subprocess workspace containment. | **RESOLVED & VERIFIED** |
| **2A-M02** | MEDIUM | Ingestion / Persistence | Non-atomic content-addressed storage writes and corrupted CAS recovery. | **RESOLVED & VERIFIED** |
| **2A-M03** | MEDIUM | Compliance / Licensing | `pyproject.toml` AGPL copyleft dependency (`pymupdf`) discrepancy with ADR-0022. | **RESOLVED & VERIFIED** |
| **2A-L01** | LOW | Tool Isolation | Subprocess output memory exhaustion and pipe buffer deadlock prevention. | **RESOLVED & VERIFIED** |
| **2A-L02** | LOW | Model Gateway | Bounded Ollama response reading and overflow detection. | **RESOLVED & VERIFIED** |
| **2A-L03** | LOW | Document Intelligence | Pre-flight file size validation before PDF in-memory reading. | **RESOLVED & VERIFIED** |

---

## 3. Technical Implementation Details

### Finding 2A-H01 (HIGH) — PDF Modality Detection Correctness
- **Files Modified:**
  - [`src/docagent/document_intelligence/config.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/config.py)
  - [`src/docagent/document_intelligence/identification/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/models.py)
  - [`src/docagent/document_intelligence/identification/modality.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py)
  - [`tests/fixtures/pdf_builder.py`](file:///Users/anurag/Projects/DocAgent/tests/fixtures/pdf_builder.py)
  - [`tests/unit/test_pdf_modality.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_pdf_modality.py)
- **Root Cause:**
  1. Content streams compressed with `/Filter /FlateDecode` were scanned for text operators (`BT`, `ET`, `Tj`) without zlib decompression, causing compressed vector text to be completely missed.
  2. Single pages containing both vector text and raster images were marked as pure digital because the image check was bypassed once text was found.
  3. Pages with unsupported stream filters or empty content structures defaulted to `DIGITAL` instead of `UNKNOWN`.
- **Implementation:**
  - Added `max_decompressed_stream_bytes: int = 5242880` (5 MB) in `IngestionConfig`.
  - Implemented `_decompress_bounded(stream_bytes, max_decompressed_bytes)` using `zlib.decompressobj()`.
  - Extracted and decompressed single `/Contents` streams and array references `[4 0 R 5 0 R]`.
  - Evaluated page modality:
    - Text and images present on single page $\rightarrow$ `DocumentModality.MIXED`.
    - Text only $\rightarrow$ `DocumentModality.DIGITAL`.
    - Images only $\rightarrow$ `DocumentModality.SCANNED`.
    - Unsupported filters or no structural evidence $\rightarrow$ `DocumentModality.UNKNOWN`.
- **Verification Tests:**
  - `test_detect_flate_compressed_digital_pdf`
  - `test_detect_text_and_image_on_same_page_is_mixed`
  - `test_detect_unsupported_filter_is_unknown`
  - `test_detect_empty_content_page_is_unknown`
  - `test_decompressed_stream_limit_exceeded`

---

### Finding 2A-M01 (MEDIUM) — Workspace Path Containment
- **Files Modified:**
  - [`src/docagent/agent_governance/autonomy.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py)
  - [`src/docagent/agent_governance/engine.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py)
  - [`src/docagent/tools/executor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py)
  - [`src/docagent/tools/isolation/runner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/runner.py)
  - [`src/docagent/tools/isolation/worker.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/worker.py)
  - [`src/docagent/document_intelligence/ingestion/service.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py)
  - [`tests/unit/test_governance.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_governance.py)
  - [`tests/unit/test_document_ingestion.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_document_ingestion.py)
  - [`tests/unit/test_subprocess_runner.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_subprocess_runner.py)
- **Root Cause:**
  1. `PolicyEngine` only checked parameter keys `"path"`, `"file_path"`, and `"output_path"`. Document tools accepted `"source_path"` and `"pdf_path"`, allowing paths outside workspace boundaries to bypass governance checks.
  2. `ToolExecutionEngine._execute_isolated` did not pass input/output paths into `allowed_input_paths` and `allowed_output_paths`.
  3. Worker processes running in isolated ephemeral tempdirs did not have access to parent authorized workspace roots.
- **Implementation:**
  - Expanded `PolicyEngine` to inspect all path keys: `{"path", "file_path", "source_path", "pdf_path", "output_path", "output_dir", "storage_root", "db_path"}`.
  - Converted `validate_workspace_path` in `autonomy.py` to distinguish input roots (`data/raw`, `data/temporary`, `data/artifacts`) and output roots (`data/processed`, `data/temporary`, `data/artifacts`).
  - Added support for environment-conveyed roots `DOCAGENT_ALLOWED_INPUT_ROOTS` and `DOCAGENT_ALLOWED_OUTPUT_ROOTS`.
  - Updated `SubprocessRunner` to propagate authorized roots in the child process environment.
  - Added pre-flight path validation in `worker.py` before executing tool actions; violations exit with code 4.
  - Added explicit path validation in `DocumentIngestionService.ingest_file` for `src` and `storage_root`.
- **Verification Tests:**
  - `test_workspace_path_validation`
  - `test_governance_catches_all_tool_path_parameters`
  - `test_workspace_containment_violation_in_ingest_service`
  - `test_worker_main_execution_paths`

---

### Finding 2A-M02 (MEDIUM) — Atomic Content-Addressed Storage
- **Files Modified:**
  - [`src/docagent/document_intelligence/ingestion/service.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py)
  - [`tests/unit/test_document_ingestion.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_document_ingestion.py)
- **Root Cause:**
  - Ingestion copied files directly to destination paths via `shutil.copy2`. An interruption or process crash resulted in incomplete/truncated files at `dest_path`. On subsequent ingestions, `if not dest_path.exists()` returned False, leaving corrupted artifacts in CAS.
- **Implementation:**
  - Implemented `_atomic_store_file(src, dest_path, expected_size, expected_hash)`:
    - If `dest_path` exists, verifies byte size and SHA-256 hash. If corrupted, unlinks and rewrites.
    - Writes incoming bytes in 64 KB chunks to `.tmp_{expected_hash[:8]}_{uuid.hex[:8]}` in the destination directory.
    - Calls `f_out.flush()` and `os.fsync(f_out.fileno())` before promotion.
    - Asserts that copied bytes match `expected_size` and computed hash matches `expected_hash`.
    - Atomically moves staging file to `dest_path` using `os.replace()`.
    - Deletes staging file in `except Exception` block on failure.
- **Verification Tests:**
  - `test_atomic_cas_storage_corrupted_recovery`
  - `test_atomic_store_file_integrity_failures`

---

### Finding 2A-M03 (MEDIUM) — PDF Dependency & Licensing Reconciliation
- **Files Modified:**
  - [`pyproject.toml`](file:///Users/anurag/Projects/DocAgent/pyproject.toml)
  - [`uv.lock`](file:///Users/anurag/Projects/DocAgent/uv.lock)
  - [`docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md)
- **Root Cause:**
  - `pyproject.toml` declared `pymupdf>=1.24.0` in optional dependencies, violating ADR-0022's prohibition on AGPL-3.0 copyleft dependencies.
- **Implementation:**
  - Replaced `pymupdf>=1.24.0` with `pypdfium2>=0.40.0` in `[project.optional-dependencies] pdf` and `all`.
  - Regenerated `uv.lock` via `uv lock`, removing `pymupdf` and locking `pypdfium2 v5.14.0`.
  - Confirmed zero imports of `fitz` or `pymupdf` in the entire repository.
  - Aligned ADR-0022 and documentation with Apache-2.0 and BSD-3-Clause attribution requirements.

---

### Finding 2A-L01 (LOW) — Subprocess Output Memory Limit
- **Files Modified:**
  - [`src/docagent/tools/isolation/runner.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/runner.py)
  - [`tests/unit/test_subprocess_runner.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_subprocess_runner.py)
- **Root Cause:**
  - `SubprocessRunner` used `proc.communicate()` which buffered unbounded stdout/stderr in memory before applying post-facto truncation.
- **Implementation:**
  - Implemented non-blocking I/O multiplexing via `selectors.DefaultSelector` over `proc.stdout` and `proc.stderr`.
  - Reads in 64 KB non-blocking chunks; strictly bounds in-memory accumulation to `max_output_bytes` (5 MB).
  - Once the memory ceiling is reached, marks `truncated = True` and actively continues draining and discarding pipe buffers until child process termination, avoiding OS pipe deadlocks.
- **Verification Tests:**
  - `test_subprocess_runner_simultaneous_flooding_bounded`
  - `test_subprocess_runner_flood_followed_by_timeout`
  - `test_subprocess_runner_flood_followed_by_cancellation`

---

### Finding 2A-L02 (LOW) — Ollama Bounded Response Handling
- **Files Modified:**
  - [`src/docagent/models/providers/ollama.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/ollama.py)
  - [`tests/unit/test_provider_adapters.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_provider_adapters.py)
- **Root Cause:**
  - `_read_bounded` requested `MAX_RESPONSE_BYTES`; when the response exceeded the limit, `resp.read()` returned exactly `MAX_RESPONSE_BYTES`, causing `len(raw_bytes) > MAX_RESPONSE_BYTES` to evaluate False and passing invalid truncated bytes to JSON decoders.
- **Implementation:**
  - Updated `_read_bounded` to read `max_bytes + 1` bytes:
    ```python
    raw_bytes = resp.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise ProviderUnavailableError(
            f"Response payload from {url} exceeded maximum limit of {max_bytes} bytes"
        )
    ```
- **Verification Tests:**
  - `test_ollama_read_bounded_limits`
  - `test_ollama_oversized_response_raises_provider_unavailable`

---

### Finding 2A-L03 (LOW) — Bounded PDF File Reading
- **Files Modified:**
  - [`src/docagent/document_intelligence/identification/modality.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py)
  - [`tests/unit/test_pdf_modality.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_pdf_modality.py)
- **Root Cause:**
  - `PDFModalityDetector.inspect_pdf` called `pdf_path.read_bytes()` without pre-checking file size against `max_file_size_bytes`.
- **Implementation:**
  - Added pre-flight `pdf_path.stat().st_size` check before reading file content into memory.
  - Rejects 0-byte files and files exceeding `max_file_size_bytes` with clear error messages.
- **Verification Tests:**
  - `test_bounded_file_size_exceeded_rejected`
  - `test_empty_pdf_file_rejected`
  - `test_pdf_nonexistent_or_directory_rejected`

---

## 4. Architectural Document Updates

The following architectural decision records and architecture blueprints were updated to reflect the remediated implementation:
1. [`docs/decisions/ADR-0020-document-ingestion-and-identification-pipeline.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0020-document-ingestion-and-identification-pipeline.md): Documented atomic staging and CAS replacement (`_atomic_store_file`), corrupted CAS recovery, bounded FlateDecode decompression, and multi-modal page detection.
2. [`docs/decisions/ADR-0021-isolated-subprocess-execution-runner.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0021-isolated-subprocess-execution-runner.md): Documented `selectors`-based non-blocking pipe streaming, constant memory limits with pipe draining, and parent-to-child environment workspace boundary propagation.
3. [`docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md): Reconciled `pypdfium2>=0.40.0` dependency, removed `pymupdf`, and documented Apache-2.0 / BSD-3-Clause compliance.
4. [`docs/architecture/DOCUMENT_INGESTION_ARCHITECTURE.md`](file:///Users/anurag/Projects/DocAgent/docs/architecture/DOCUMENT_INGESTION_ARCHITECTURE.md): Detailed atomic CAS store workflow, pre-flight file size bounds, and bounded modality decompression.
5. [`docs/architecture/SUBPROCESS_ISOLATION_ARCHITECTURE.md`](file:///Users/anurag/Projects/DocAgent/docs/architecture/SUBPROCESS_ISOLATION_ARCHITECTURE.md): Documented streaming pipe deadlock prevention and worker-level path containment validation.

---

## 5. Test Suite Execution & Quality Gates

### Automated Test Execution
```
============================= test session starts ==============================
platform darwin -- Python 3.13.17, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/anurag/Projects/DocAgent
configfile: pyproject.toml
testpaths: tests
plugins: cov-7.1.0
collected 205 items

205 passed in 9.55s (100% pass rate)
```

### Coverage Report
```
TOTAL: 3,635 statements, 265 missed, 93% line coverage
```

### Static Analysis & Tool Verification
- **Ruff Formatter:** 110 source files formatted (0 issues).
- **Ruff Linter:** All checks passed (0 issues).
- **Mypy Strict:** Success: no issues found in 110 source files.
- **Phase 0 Foundation Verification (`scripts/verify_phase0.py`):** ALL CHECKS PASSED.
- **Architecture Boundary AST Tests (`tests/unit/test_architecture_boundaries.py`):** 9/9 passed (zero circular dependencies).

---

## 6. Graphify Protocol Status

- **Status:** **PENDING**
- **Explanation:** As documented in the Phase 2A acceptance audit, the external `graphify` binary is installed under the user's home directory (`~/.local/share/uv/tools/graphifyy`), which is isolated outside the active workspace sandbox by design. Inside the project workspace, all architectural module boundaries, dependency graphs, and God Node metrics are independently tested and verified via automated AST boundary tests ([`tests/unit/test_architecture_boundaries.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_architecture_boundaries.py)) and static type checking.

---

## 7. Conclusion & Phase 2B Readiness

All 7 findings identified in [`docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_TECHNICAL_ACCEPTANCE_AUDIT.md) have been systematically resolved, tested with failing tests first, and verified against the approved architecture.

No Phase 2B capabilities (OCR, layout parsing, CDO construction) were implemented in this patch.

**Verdict:** The Phase 2A foundation is complete, secure, legally compliant, and ready for Phase 2B: Document Intelligence Engine.
