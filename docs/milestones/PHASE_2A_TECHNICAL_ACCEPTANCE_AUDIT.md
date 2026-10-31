# DOCAGENT — PHASE 2A TECHNICAL ACCEPTANCE AUDIT
## Document Ingestion, File Identification & Subprocess Isolation

**Date:** 2026-10-31  
**Project:** `/Users/anurag/Projects/DocAgent`  
**Audited Branch:** `feature/phase-2a-document-ingestion-isolation`  
**Audited Commit:** `d4ed3c4`  
**Previous Baseline Commit:** `c39632f`  
**Implementation Report:** [`docs/milestones/PHASE_2A_COMPLETION_REPORT.md`](file:///Users/anurag/Projects/DocAgent/docs/milestones/PHASE_2A_COMPLETION_REPORT.md)  
**Audit Verdict:** **ACCEPTED WITH CONDITIONS** (Remediation Required Prior to Phase 2B)

---

## 1. Executive Summary

An independent technical acceptance audit of the **Phase 2A: Document Ingestion, File Identification & Subprocess Isolation** milestone was conducted.

The audit verified the actual source code, tests, configuration, execution semantics, licensing, and architectural boundaries against the approved product blueprint, final architecture, and Architectural Decision Records ([ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md), [ADR-0020](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0020-document-ingestion-and-identification-pipeline.md), [ADR-0021](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0021-isolated-subprocess-execution-runner.md), [ADR-0022](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md)).

### Key Findings & Verdict
The milestone establishes an operational and testable foundation:
- The **Subprocess Isolation Framework** reliably enforces hard OS deadlines using POSIX process groups (`setsid()`), escalating from `SIGTERM` to `SIGKILL` without leaking processes, and closes the Phase 1A high-severity finding (**1A-H02**).
- The **Document Ingestion Service** implements SHA-256 content-addressed storage (CAS) with duplicate detection and partitioned filesystem trees.
- Binary magic byte inspection actively flags and rejects file extension spoofing attacks.
- All 186 unit and integration tests pass (100%), line coverage across `src/docagent` is 93%, and Ruff/Mypy checks are clean.

However, the audit identified **1 High, 3 Medium, and 3 Low findings** that require remediation:
1. **[2A-H01 (HIGH)] Compressed Stream Blindness & Manufactured Certainty in PDF Modality Detector:** Content streams compressed with `/Filter /FlateDecode` are inspected as raw binary without zlib decompression; furthermore, when neither text nor image markers are matched, the detector unconditionally defaults to `DocumentModality.DIGITAL` rather than `UNKNOWN`.
2. **[2A-M01 (MEDIUM)] Incomplete Workspace Path Containment in Document Tools:** `GovernanceEngine` only checks `"path"`, `"file_path"`, and `"output_path"`, omitting `"source_path"` and `"pdf_path"` used by document tools; `ToolExecutionEngine._execute_isolated` omits `allowed_input_paths`.
3. **[2A-M02 (MEDIUM)] Non-Atomic Content-Addressed File Ingestion:** Files are copied directly via `shutil.copy2` rather than staging to a temporary file and atomically renaming (`os.replace`), leaving truncated files in CAS if interrupted.
4. **[2A-M03 (MEDIUM)] Dependency Discrepancy Between ADR-0022 and `pyproject.toml`:** `pyproject.toml` still specifies copyleft `pymupdf` under optional dependencies and omits `pypdfium2`.

The milestone is certified as **ACCEPTED WITH CONDITIONS**. Phase 2B must not proceed until a focused remediation patch addressing findings **2A-H01**, **2A-M01**, **2A-M02**, and **2A-M03** is applied and verified.

---

## 2. Audit Baseline and Git Revision

| Attribute | Expected Value | Verified Value | Status |
|---|---|---|---|
| **Git Branch** | `feature/phase-2a-document-ingestion-isolation` | `feature/phase-2a-document-ingestion-isolation` | **MATCH** |
| **Commit Hash** | `d4ed3c4eec0f37eb11f10daea8607bdcccc0ea7f` | `d4ed3c4eec0f37eb11f10daea8607bdcccc0ea7f` | **MATCH** |
| **Previous Baseline** | `c39632f` (Phase 1C Audit) | `c39632f` | **MATCH** |
| **Working Tree** | Clean (no unstaged/untracked changes) | Clean | **MATCH** |

---

## 3. Scope and Exclusions

### Included in Scope:
- Document ingestion service, duplicate detection, and content-addressed storage.
- Binary magic byte identification for PDF, PNG, and JPEG.
- Extension spoofing detection and dimension extraction.
- Pure-Python structural PDF inspection and modality detection.
- Page rendering streaming engine and DPI controls.
- Subprocess isolation execution runner enforcing [ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md) and [ADR-0021](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0021-isolated-subprocess-execution-runner.md).
- Release gate remediations: 1B-L01, 1B-L03, 1C-L01, 1C-L02, 1C-L03.
- SQLite repository extensions (`documents` and `document_jobs` tables).

### Explicitly Excluded (Reserved for Phase 2B+):
- Full OCR engine integration (Tesseract, PaddleOCR).
- Hierarchical layout/table extraction and bounding box segmentation.
- Document taxonomy classification (`config/document_taxonomy/taxonomy.yaml`).
- Canonical Document Object (CDO) serialization and schemas.

---

## 4. Graphify Status and Freshness

1. **Existing Graph Inspection:**
   - Graph directory `graphify-out/` exists with 1,146 nodes, 2,683 edges, and 82 communities.
   - Examination of `graphify-out/GRAPH_REPORT.md` indicates: `Built from commit: c9390202` (Phase 1B baseline).
   - The existing graph **does not reflect commit `d4ed3c4`**.
2. **Execution Investigation:**
   - Attempted invocation of `/Users/anurag/.local/bin/graphify --version` failed with:
     `PermissionError: [Errno 1] Operation not permitted: '/Users/anurag/.local/share/uv/tools/graphifyy/pyvenv.cfg'`.
   - Cause: The macOS execution sandbox isolates the user home directory outside the active workspace.
   - Graphify is not installed inside the workspace virtual environment (`.venv`).
3. **Freshness Assessment:** Marked as **PENDING**.
   - Codebase structure and boundaries are independently verified via automated AST boundary tests ([`tests/unit/test_architecture_boundaries.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_architecture_boundaries.py)) and static type checking.

---

## 5. Actual Implementation Review

The codebase was inspected across all implemented modules:
- [`src/docagent/tools/isolation/`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/): Subprocess execution runner, models, cancellation, and worker.
- [`src/docagent/document_intelligence/`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/): Identification, ingestion, rendering, and governed tools.
- [`src/docagent/persistence/sqlite_repository.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/persistence/sqlite_repository.py): Schema migrations and document persistence methods.
- [`src/docagent/agent_governance/autonomy.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/autonomy.py): Workspace path canonicalization.
- [`src/docagent/models/providers/ollama.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/ollama.py): Hostname validation and bounded reading.

---

## 6. Audit A — Subprocess Isolation and Execution Safety

### A1. Hard Timeout Enforcement
- **Verified:** A non-cooperative child process that ignores `signal.SIGTERM` (traps or masks it) cannot exceed its deadline.
- When `step_timeout` is breached, `SubprocessRunner._terminate_process_group` delivers `SIGTERM`, waits for a 0.5s grace period, and escalates to `SIGKILL` (`kill -9`).
- Verification script proved: child ignoring `SIGTERM` was terminated unconditionally with `res.termination_signal == signal.SIGKILL`.
- Process is properly reaped via `proc.wait(timeout=1.0)`.

### A2. Process-Tree Termination
- **Verified:** Child processes are spawned with `start_new_session=True` (POSIX `setsid()`).
- In empirical testing, a child process spawning an uncooperative background grandchild was tested. When the parent timeout expired, `os.killpg(pgid, signal)` was delivered to the process group.
- The grandchild process was verified dead (`os.kill(gc_pid, 0)` returned `False`). Zero orphaned or zombie processes remained.

### A3. Pipe and Output Resource Limits
- **Finding Identified (2A-L01):** `proc.communicate(timeout=step_timeout)` drains pipe buffers, preventing buffer full deadlocks. However, Python's `communicate()` buffers the entire output in memory before returning. Truncation (`len(stdout_bytes) > max_output_bytes`) is enforced **post-facto**. If a child generates gigabytes of text within a fraction of a second, memory spikes before truncation occurs.

### A4. Cancellation and Cleanup
- **Verified:** `CancellationToken` provides cooperative thread-safe preemption. When cancelled, the process group is terminated and `cancelled=True` is returned.
- Ephemeral temporary directories (`data/temporary/subproc_<uuid>`) are created when `isolate_tmpdir=True` and unconditionally removed in the `finally` block via `shutil.rmtree`.

### A5. Isolation Boundary Characterization
- **Technical Clarification:** The runner provides **Process Group Isolation** for signal propagation, deadlocks, and preemption. It does **not** provide an OS-level security sandbox:
  - Child processes run with the same OS UID/GID as the parent process.
  - Child processes inherit parent environment variables (`os.environ.copy()`), including system credentials.
  - Child processes retain full network access.
  - Arbitrary shell injection is prevented via `shell=False` and strict `list[str]` command validation.

### A6. Execution-Mode Integration
- All document tools declare `execution_mode: SUBPROCESS_ISOLATED`.
- `ToolRegistry.register` rejects document tools registered without `SUBPROCESS_ISOLATED`.
- `ToolExecutionEngine` fails closed: if `subprocess_runner` is unavailable, it raises `IsolationRequirementError` rather than falling back to in-process execution.

---

## 7. Audit B — Ingestion and File Identification

### B1. File Integrity and Format Detection
- Magic byte detection verified for PDF (`%PDF-`), PNG (`\x89PNG\r\n\x1a\n`), and JPEG (`\xff\xd8\xff`).
- Tested with corrupted, empty, and truncated files.
- File extensions are treated strictly as metadata; extension spoofing is detected and rejected.

### B2. Size and Resource Limits
- `DocumentIngestionService` validates `file_size == 0` (rejects empty files) and `file_size > max_file_size_bytes` (rejects files exceeding 100MB by default).
- Tested bounds checking before storage.

### B3. SHA-256 Content-Addressed Storage
- Hash is computed via streaming 64KB blocks.
- Duplicate detection resolves to existing document ID without creating duplicate disk files.
- Partitioned storage: `data/processed/{hash[:2]}/{hash}.{ext}` ensures filesystem scalability.
- **Finding Identified (2A-M02):** `shutil.copy2` copies directly to `dest_path`. If interrupted, a truncated file is left on disk that is subsequently treated as complete because `dest_path.exists()` returns True.

### B4. Security & Path Traversal
- **Finding Identified (2A-M01):** `GovernanceEngine` workspace path checks do not inspect `"source_path"` or `"pdf_path"`, and `_execute_isolated` does not pass paths to `SubprocessExecutionRequest.allowed_input_paths`.

---

## 8. Audit C — PDF Modality Detection

`PDFModalityDetector.inspect_pdf` was evaluated against the 12 required test scenarios:

| Scenario | Evaluation & Observed Behavior | Status |
|---|---|---|
| **1. Digital PDF with text** | Text operators (`BT`, `ET`, `Tj`) detected; classified as `DIGITAL`. | **PASS** |
| **2. Scanned image-only PDF** | `/Subtype /Image` detected without text; classified as `SCANNED`. | **PASS** |
| **3. Mixed text and scanned pages** | One page text, another page image; classified as `MIXED`. | **PASS** |
| **4. Scanned PDF with OCR layer** | OCR text matches `BT`/`Tj`; classified as `DIGITAL` (ignores underlying scan). | **SUBOPTIMAL** |
| **5. FlateDecode compressed streams** | **Streams not decompressed.** Regex searches raw compressed zlib bytes; fails to find text operators. | **FAIL (2A-H01)** |
| **6. Object streams (PDF 1.5+)** | Objects compressed inside `/ObjStm` not found; triggers fallback. | **PARTIAL** |
| **7. Multiple image XObjects** | XObjects iterated and flagged. | **PASS** |
| **8. Text and images on same page** | Page has both text and image; detector sets `page_modality = DIGITAL` and ignores image. Document classified as `DIGITAL` instead of `MIXED`. | **FAIL (2A-H01)** |
| **9. Encrypted PDF** | `/Encrypt` detected; returns `is_encrypted=True`, `modality=UNKNOWN`. | **PASS** |
| **10. Malformed PDF** | Missing `%PDF-`; rejected with `is_valid_format=False`. | **PASS** |
| **11. Incremental updates** | Raw regex scans entire file; does not parse xref tables. | **LIMITATION** |
| **12. Unusual fonts / CID** | Without `/Font` in page dictionary or decompressed stream, text is missed. | **LIMITATION** |

**Finding 2A-H01:**
When neither text nor images are found (e.g. compressed stream), lines 201-203 fall through to:
```python
else:
    page_modality = DocumentModality.DIGITAL
    has_any_digital = True
```
This manufactures certainty by defaulting unknown pages to `DIGITAL`.

---

## 9. Audit D — PDF Rendering and Licensing

### D1. Rendering Controls
- Page-by-page streaming via generator (`render_pages_stream`) guarantees $O(1)$ memory usage.
- Maximum DPI (300) and pixel dimension limits (4096px) are strictly enforced before rasterization.
- When `pypdfium2` is absent, deterministic binary PPM (P6) fallback renders clean bitmaps without crashing.

### D2. Licensing Review
- **`pypdfium2`:** Licensed under Apache-2.0 and BSD-3-Clause (dual license). Permissive, no viral copyleft.
- **Bundled PDFium Binaries:** Derived from Google Chromium. Permissively licensed under BSD-3-Clause, with bundled third-party libraries (FreeType, libpng, libjpeg, zlib). Standard attribution notices are required in distribution documentation.
- **`pymupdf` (Artifex / MuPDF):** Licensed under **GNU AGPL-3.0**. Imposes copyleft obligations requiring complete source code disclosure if DocAgent is provided over a network.
- **Finding Identified (2A-M03):** `pyproject.toml` still specifies `pymupdf>=1.24.0` in `[project.optional-dependencies] pdf` and omits `pypdfium2`, directly contradicting ADR-0022.

---

## 10. Audit E — Persistence and Consistency

- SQLite tables `documents` and `document_jobs` are created with foreign key constraints (`ON DELETE CASCADE`) and WAL journal mode.
- `save_document` and `get_document_by_hash` ensure idempotent duplicate lookups.
- Event recorder emits typed events (`DOCUMENT_INGESTED`, `FILE_IDENTIFIED`, `PDF_INSPECTED`, `PAGE_RENDERED`).
- Event payloads use allowlisted metadata schemas; raw document contents are never written to persistent logs.

---

## 11. Audit G — Governance and Model Gateway Regressions

### G1. Ollama Provider Adapter
- Hostname validation in `OllamaProviderAdapter.__init__` enforces loopback-only destinations (`127.0.0.1`, `localhost`, `::1`).
- URL parsing cannot be bypassed using userinfo or query trickery.
- **Finding Identified (2A-L02):** `_read_bounded(resp)` calls `resp.read(MAX_RESPONSE_BYTES)`. If response exceeds 10MB, `len(raw_bytes) > MAX_RESPONSE_BYTES` is False because `read()` stops at the limit. Truncated output is returned, causing `JSONDecodeError` rather than `ProviderUnavailableError`.

### G2. Symlink Workspace Security
- `validate_workspace_path` correctly resolves symlinks using `Path.resolve()`, preventing symlink escapes outside workspace boundaries (verifying closure of **1B-L01**).

---

## 12. Previous Audit Finding Closure Matrix

| Finding ID | Severity | Category | Description | Status in Phase 2A | Verification Evidence |
|---|---|---|---|---|---|
| **1A-H02** | HIGH | Isolation | Hard subprocess timeout enforcement. | **CLOSED** | `SubprocessRunner` with process-group `SIGKILL` escalation verified. |
| **1B-M01** | MEDIUM | Persistence | Persistent approval storage across restarts. | **OPEN** | Tracked; deferred to Level 3 autonomy operations. |
| **1B-M02** | MEDIUM | Security | Authenticated approver identity context. | **OPEN** | Tracked; deferred to Level 3 autonomy operations. |
| **1B-M03** | MEDIUM | Security | Single-use approval token replay prevention. | **OPEN** | Tracked; deferred to Level 3 autonomy operations. |
| **1B-L01** | LOW | Security | Symlink-safe workspace containment path check. | **CLOSED** | `Path.resolve()` implemented in `validate_workspace_path`. |
| **1B-L02** | LOW | Privacy | Secret sanitization in error messages. | **CLOSED** | Closed in Phase 1C (`EventRecorder.sanitize_value`). |
| **1B-L03** | LOW | Isolation | Mandatory `SUBPROCESS_ISOLATED` for document tools. | **CLOSED** | Enforced in `config/tools/registry.yaml` and `ToolRegistry`. |
| **1C-M01** | MEDIUM | Evaluation | Standalone model benchmark runner. | **OPEN** | Tracked; deferred to Phase 2 evaluation milestone. |
| **1C-M02** | MEDIUM | Models | Empirical provider capability verification. | **OPEN** | Tracked; deferred to model benchmarking. |
| **1C-M03** | MEDIUM | Providers | MLX adapter real Metal inference completeness. | **OPEN** | Tracked; MLX remains experimental stub. |
| **1C-L01** | LOW | Resources | Conservative inference concurrency limit. | **CLOSED** | `ResourceManager` defaults `max_concurrent_requests = 1`. |
| **1C-L02** | LOW | Resources | Bounded provider HTTP response read buffer. | **CLOSED** | `_read_bounded()` implemented (with minor bound check finding 2A-L02). |
| **1C-L03** | LOW | Network | Loopback-only restrictions for provider endpoints. | **CLOSED** | `OllamaProviderAdapter` validates hostname in loopback set. |

---

## 13. Test Quality and Verification Results

Independent test execution in the clean workspace yielded:

```
============================= test session starts ==============================
platform darwin -- Python 3.13.17, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/anurag/Projects/DocAgent
configfile: pyproject.toml
testpaths: tests
plugins: cov-7.1.0
collected 186 items

tests/integration/test_document_ingestion_integration.py ..              [  1%]
tests/integration/test_governance_integration.py ...                     [  2%]
tests/integration/test_model_gateway_integration.py ......               [  5%]
tests/integration/test_task_lifecycle.py ....                            [  8%]
tests/unit/test_architecture_boundaries.py .........                     [ 12%]
tests/unit/test_capability_registry.py ....                              [ 15%]
tests/unit/test_config_schemas.py ...........                            [ 20%]
tests/unit/test_document_ingestion.py .......                            [ 24%]
tests/unit/test_document_persistence.py ..                               [ 25%]
tests/unit/test_execution_loop.py .........                              [ 30%]
tests/unit/test_file_identification.py .......                           [ 34%]
tests/unit/test_governance.py ..............                             [ 41%]
tests/unit/test_model_gateway_contracts.py .......                       [ 45%]
tests/unit/test_model_registry.py ....                                   [ 47%]
tests/unit/test_model_router.py ......                                   [ 51%]
tests/unit/test_observability.py ...                                     [ 52%]
tests/unit/test_pdf_modality.py ......                                   [ 55%]
tests/unit/test_pdf_rendering.py .....                                   [ 58%]
tests/unit/test_permission_broker.py ......                              [ 61%]
tests/unit/test_persistence.py ........                                  [ 66%]
tests/unit/test_phase0_foundation.py .......                             [ 69%]
tests/unit/test_planner.py .......                                       [ 73%]
tests/unit/test_provider_adapters.py .......                             [ 77%]
tests/unit/test_resource_manager.py ....                                 [ 79%]
tests/unit/test_runtime_limits.py ....                                   [ 81%]
tests/unit/test_structured_output.py .......                             [ 85%]
tests/unit/test_subprocess_runner.py .........                           [ 90%]
tests/unit/test_task_domain.py .......                                   [ 94%]
tests/unit/test_task_manager.py ..                                       [ 95%]
tests/unit/test_tool_registry.py .........                               [100%]

================================ tests coverage ================================
TOTAL: 3,428 statements, 249 missed, 93% line coverage
============================= 186 passed in 8.75s ==============================
```

- **Ruff Formatter:** 110 files already formatted (0 issues).
- **Ruff Linter:** All checks passed (0 issues).
- **Mypy Strict:** Success: no issues found in 110 source files.
- **Phase 0 Foundation Verification:** All Phase 0 verification checks passed successfully.
- **Architecture Boundary Tests:** 9/9 passed (zero circular dependencies).

---

## 14. Findings Register

### Finding 2A-H01
- **Severity:** HIGH
- **Affected File & Lines:** [`src/docagent/document_intelligence/identification/modality.py#L180-L204`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py#L180-L204)
- **Technical Explanation:**
  1. Content streams with `/Filter /FlateDecode` are inspected as raw compressed zlib bytes without decompression. Vector text operators (`BT`, `ET`, `Tj`) are not matched in compressed streams.
  2. When neither text nor image markers are matched, lines 201-203 unconditionally default `page_modality = DocumentModality.DIGITAL` rather than `DocumentModality.UNKNOWN`, manufacturing false certainty.
  3. When a page has both text and image, line 195 evaluates `if has_page_text: page_modality = DocumentModality.DIGITAL` and skips the image, misclassifying multi-modal pages as pure digital.
- **Reproduction:** Evaluated in scratch test: Flate-compressed PDF reports `has_text=False, has_images=False, modality=DIGITAL`; mixed text/image page reports `has_text=True, has_images=True, modality=DIGITAL`.
- **Impact:** Scanned PDFs with compressed streams or OCR overlays will be misrouted to digital extraction in Phase 2B, bypassing OCR and yielding empty content.
- **Remediation:** Decompress Flate streams via `zlib.decompress`; default fallback to `DocumentModality.UNKNOWN`; allow `MIXED` page modality.
- **Closure Milestone:** Phase 2A Remediation (Blocks Phase 2B).

### Finding 2A-M01
- **Severity:** MEDIUM
- **Affected Files & Lines:**
  - [`src/docagent/agent_governance/engine.py#L76-L87`](file:///Users/anurag/Projects/DocAgent/src/docagent/agent_governance/engine.py#L76-L87)
  - [`src/docagent/tools/executor.py#L151-L155`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/executor.py#L151-L155)
  - [`src/docagent/document_intelligence/ingestion/service.py#L37-L62`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py#L37-L62)
- **Technical Explanation:**
  GovernanceEngine path checks only inspect parameter keys `"path"`, `"file_path"`, and `"output_path"`. Document tools accept `"source_path"` and `"pdf_path"`, evading workspace path validation at the governance layer. `ToolExecutionEngine._execute_isolated` does not populate `allowed_input_paths`.
- **Reproduction:** Invoking `ingest_document` with `source_path="/Users/other/secret.pdf"` bypasses governance containment checks.
- **Impact:** Potential unauthorized reading of filesystem locations outside authorized workspace roots.
- **Remediation:** Add `"source_path"` and `"pdf_path"` to `GovernanceEngine` path checking; populate `allowed_input_paths` in `_execute_isolated`; validate in `DocumentIngestionService.ingest_file`.
- **Closure Milestone:** Phase 2A Remediation (Blocks Phase 2B).

### Finding 2A-M02
- **Severity:** MEDIUM
- **Affected File & Lines:** [`src/docagent/document_intelligence/ingestion/service.py#L104-L107`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/service.py#L104-L107)
- **Technical Explanation:**
  `shutil.copy2(src, dest_path)` copies directly to final destination. An interrupted copy leaves an incomplete/truncated file at `dest_path`. On subsequent ingestions, line 105 (`if not dest_path.exists():`) evaluates False, accepting the corrupted file.
- **Reproduction:** Interrupt file copy midway through copying a large file. Subsequent ingestion resolves to the truncated artifact.
- **Impact:** Corrupted files in content-addressed storage.
- **Remediation:** Copy to a temporary file (`dest_path.with_suffix(".tmp_<uuid>")`) and perform atomic `os.replace` to `dest_path`.
- **Closure Milestone:** Phase 2A Remediation (Blocks Phase 2B).

### Finding 2A-M03
- **Severity:** MEDIUM
- **Affected Files & Lines:**
  - [`pyproject.toml#L50-L58`](file:///Users/anurag/Projects/DocAgent/pyproject.toml#L50-L58)
  - [`docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md`](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md)
- **Technical Explanation:**
  ADR-0022 establishes that DocAgent must avoid copyleft AGPL dependencies, adopting Apache-2.0 `pypdfium2`. However, `pyproject.toml` still specifies `pymupdf>=1.24.0` in the `pdf` optional dependencies group and omits `pypdfium2`.
- **Reproduction:** `pip install .[pdf]` installs `pymupdf` (AGPL-3.0).
- **Impact:** Legal compliance liabilities for commercial and network deployment.
- **Remediation:** Replace `pymupdf` with `pypdfium2>=0.40.0` in `pyproject.toml` optional dependencies.
- **Closure Milestone:** Phase 2A Remediation (Blocks Phase 2B).

### Finding 2A-L01
- **Severity:** LOW
- **Affected File & Lines:** [`src/docagent/tools/isolation/runner.py#L134-L148`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/runner.py#L134-L148)
- **Technical Explanation:** Output size limits are enforced post-facto after `proc.communicate()` has buffered entire stream in memory.
- **Remediation:** Read non-blocking chunks and terminate when `accumulated > max_output_bytes`.
- **Closure Milestone:** Phase 2B.

### Finding 2A-L02
- **Severity:** LOW
- **Affected File & Lines:** [`src/docagent/models/providers/ollama.py#L38-L48`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/ollama.py#L38-L48)
- **Technical Explanation:** `resp.read(MAX_RESPONSE_BYTES)` returns at most `MAX_RESPONSE_BYTES`; `len(raw_bytes) > MAX_RESPONSE_BYTES` is never True on exact buffer read, causing downstream `JSONDecodeError`.
- **Remediation:** Read `MAX_RESPONSE_BYTES + 1` to detect overflow cleanly.
- **Closure Milestone:** Phase 2B.

### Finding 2A-L03
- **Severity:** LOW
- **Affected File & Lines:** [`src/docagent/document_intelligence/identification/modality.py#L46`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/modality.py#L46)
- **Technical Explanation:** `PDFModalityDetector.inspect_pdf` reads complete file into memory via `read_bytes()` without pre-checking file size.
- **Remediation:** Check `file_size <= max_file_size_bytes` before loading.
- **Closure Milestone:** Phase 2B.

---

## 15. Required Remediation Actions

Before Phase 2B begins, the following focused remediation patch must be implemented:
1. **Remediate 2A-H01:** Add `zlib.decompress` handling for FlateDecode content streams in `PDFModalityDetector`; replace the default `DIGITAL` fallback with `DocumentModality.UNKNOWN`; update `PageIdentificationResult` to record `DocumentModality.MIXED` on pages containing both text and images.
2. **Remediate 2A-M01:** Add `"source_path"` and `"pdf_path"` to `GovernanceEngine` path containment evaluation; populate `allowed_input_paths` in `ToolExecutionEngine._execute_isolated`; add path containment check in `DocumentIngestionService.ingest_file`.
3. **Remediate 2A-M02:** Implement atomic two-phase write (`.tmp_<uuid>` copy followed by `os.replace`) in `DocumentIngestionService.ingest_file`.
4. **Remediate 2A-M03:** Update `pyproject.toml` optional dependencies `pdf` and `all` to replace `pymupdf` with `pypdfium2>=0.40.0`.

---

## 16. Release Gates for Phase 2B

| Gate ID | Condition to Satisfy Prior to Phase 2B |
|---|---|
| **GATE-2A-1** | Finding 2A-H01 remediated: Flate-compressed PDFs and multi-modal pages correctly classified without false `DIGITAL` certainty. |
| **GATE-2A-2** | Finding 2A-M01 remediated: `"source_path"` and `"pdf_path"` strictly contained within authorized workspace boundaries. |
| **GATE-2A-3** | Finding 2A-M02 remediated: Content-addressed file storage uses atomic rename to prevent corrupted partial files. |
| **GATE-2A-4** | Finding 2A-M03 remediated: `pyproject.toml` aligned with ADR-0022 (pypdfium2 in optional dependencies). |
| **GATE-2A-5** | All 186+ tests pass with zero regressions; line coverage remains $\ge 93\%$; Ruff and Mypy report zero issues. |

---

## 17. Final Acceptance Decision

**Verdict: ACCEPTED WITH CONDITIONS**

The Phase 2A implementation successfully delivers the execution isolation, cryptographic ingestion, and file identification foundation required by the architecture. Phase 1A finding **1A-H02** is closed.

Authorization to proceed to **Phase 2B (Document Parsing, OCR & CDO Construction)** is **conditional upon completion and verification of the Phase 2A Remediation Patch** covering findings 2A-H01, 2A-M01, 2A-M02, and 2A-M03.
