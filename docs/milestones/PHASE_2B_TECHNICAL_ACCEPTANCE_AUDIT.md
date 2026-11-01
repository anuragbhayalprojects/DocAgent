# DOCAGENT — PHASE 2B INDEPENDENT TECHNICAL ACCEPTANCE AUDIT
## Parsing, OCR & Layout Extraction

**Audit Date:** 2026-11-01  
**Auditor:** Independent Technical Auditor & Principal Systems Architect  
**Project Path:** `/Users/anurag/Projects/DocAgent`  
**Target Branch:** `feature/phase-2b-parsing-ocr-layout`  
**Audited Commit (HEAD):** `d23b159f3ab2ce7ca25fb23649d14e0ef5110cda` (`d23b159`)  
**Parent Baseline Commit:** `d7b67779835242b6cec3b58156fe1683e46f06b7` (`d7b6777`)  
**Previous Accepted Milestone:** Phase 2A Remediation Audit Accepted (`d7b6777`)  

---

## 1. Executive Summary

An independent technical acceptance audit of **Phase 2B (Parsing, OCR & Layout Extraction)** was performed on 2026-11-01. The audit evaluated source code implementations, architectural decisions, security boundaries, resource limits, coordinate geometry, dependency licenses, test validity, and empirical execution behavior on Apple Silicon hardware.

### Headline Findings:
1. **Core Capabilities Delivered with High Engineering Quality:**
   - Native digital vector parsing via `pypdfium2` extracts text spans, character/block coordinates, and reading order deterministically without generative coordinate hallucinations.
   - Tesseract OCR adapter streams TSV level-5 output, reliably computing word-level bounding boxes and genuine confidence ratings, correctly transformed into bottom-left PDF point coordinates.
   - Rule-based table extraction implements three distinct spatial alignment strategies, safely falling back to `REGION_ONLY` when column structures are irregular.
   - Content-addressed storage for extracted figures is implemented with pure-Python image processors and atomic file replacement.
   - Governed tool integration (`parse_digital_pdf`, `extract_table_data`, `extract_document`) strictly enforces `execution_mode: SUBPROCESS_ISOLATED` with triple-layer workspace containment checks.
   - Phase 2A residual observations (cumulative decompression budget and bounded single-pass PDF reading) were successfully implemented in `PDFModalityDetector`.
2. **Critical Implementation Flaw Discovered (2B-H01):**
   - In [`PDFRenderer.render_page()`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/rendering/renderer.py#L91-L105), the page rendering code calls `page.render().to_pil()`.
   - `Pillow` (`PIL`) is not installed in the virtual environment and is not declared in `pyproject.toml`.
   - The renderer catches `ImportError` (which covers `ModuleNotFoundError`) and silently falls back to `_write_binary_ppm()`, which generates a **completely blank white image**.
   - As a consequence, whenever `OCRRouter` routes a scanned PDF page to `PDFRenderer` for real OCR via `TesseractOCRAdapter`, Tesseract processes a blank white image and extracts **0 text blocks**.
   - This failure was masked in unit and integration tests because the tests utilized `MockOCRAdapter` (which returns canned text regardless of image content).
3. **Audit Verdict:**
   - **NOT ACCEPTED** (Phase 2C is **BLOCKED** pending a focused Phase 2B remediation patch resolving 2B-H01 and supporting findings).

---

## 2. Git & Working Tree Verification

| Check | Expected | Observed | Status |
|---|---|---|---|
| Current Branch | `feature/phase-2b-parsing-ocr-layout` | `feature/phase-2b-parsing-ocr-layout` | **PASS** |
| HEAD Commit Hash | `d23b159...` | `d23b159f3ab2ce7ca25fb23649d14e0ef5110cda` | **PASS** |
| Parent Commit Hash | `d7b6777...` | `d7b67779835242b6cec3b58156fe1683e46f06b7` | **PASS** |
| Working Tree | Clean | Clean (0 uncommitted changes) | **PASS** |
| Change Scope | 42 files changed | 42 files changed (+5,113 / -30 lines) | **PASS** |

No unexpected or extraneous files were modified outside the Phase 2B scope.

---

## 3. Mandatory Graphify Protocol Status

| Parameter | Observed State |
|---|---|
| Graphify Root | `graphify-out/` exists |
| Last Generation Revision | Built from commit `c9390202` (Date: 2026-10-31) |
| Current HEAD | `d23b159` |
| Graph Freshness | **STALE / PENDING** |
| CLI Invocation (`graphify update .`) | Failed: `command not found: graphify` |
| Sandbox Tool Execution (`uv tool list`) | Failed: `Operation not permitted (os error 1) at path /Users/anurag/.local/share/uv/tools/...` |
| Audit Protocol Action | Graph output inspected provisionally (1,146 nodes, 2,683 edges); supplemented with direct AST inspection and architectural boundary analysis. |

---

## 4. Native PDF Parser Audit

**Target:** [`src/docagent/document_intelligence/parsing/native_pdf.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/parsing/native_pdf.py)

### 4.1 Extraction & Evidence Grounding
- **Native Text Extraction:** Uses `pypdfium2` textpage rect extraction (`text_page.count_rects()`, `text_page.get_rect(i)`, `text_page.get_text_bounded(...)`). Text rects and character spans originate directly from PDF font glyph vectors. Zero generative coordinate fabrication occurs.
- **Reading Order:** Text rectangles are sorted vertically top-to-bottom and horizontally left-to-right (`key=lambda item: (-item[0].t, item[0].l)`).
- **Page Dimensions & Rotation:** Correctly retrieves `page.get_size()` and `page.get_rotation()`. When pages are rotated by 90° or 270°, PDFium automatically swaps page width and height.
- **Resource Management:** PDF document handles are safely closed in a `try...finally: doc.close()` block. Page objects and textpage handles are scoped to iteration loops.

### 4.2 Coordinate System Correctness
- **Origin & Axes:** `BoundingBox` models coordinates in PDF points (72 DPI) with bottom-left origin ($x=0, y=0$ at bottom-left corner of the page).
- **Validation:** Bounding boxes satisfy $l \le r$ and $b \le t$. Header threshold ($t \ge 0.90 \times \text{height}$) and footer threshold ($b \le 0.10 \times \text{height}$) accurately match bottom-left PDF coordinate space.

### 4.3 Pure-Python ISO 32000-1 Fallback Deficiencies
- The parser provides `_parse_with_pure_python(pdf_path)` as a fallback when `pypdfium2` is unavailable.
- **Defects Identified:**
  1. `pdf_path.read_bytes()` reads the entire file into memory at once without enforcing the configured `max_file_size_bytes`.
  2. `re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", raw_bytes, re.DOTALL)` extracts all stream chunks and calls unconstrained `zlib.decompress(data)` without a `max_length` limit. A crafted decompression bomb will cause memory exhaustion.
  3. Bounding box coordinates in the fallback are synthetic estimates ($l=50.0, r=\text{width}-50.0$), not true glyph bounding boxes. This is marked as `confidence=0.8` and `extraction_method=FALLBACK`.

---

## 5. OCR & Tesseract Integration Audit

**Targets:**
- [`src/docagent/document_intelligence/ocr/tesseract.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ocr/tesseract.py)
- [`src/docagent/document_intelligence/ocr/base.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ocr/base.py)
- [`src/docagent/document_intelligence/rendering/renderer.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/rendering/renderer.py)

### 5.1 Tesseract Integration Verification
The local environment contains `/opt/homebrew/bin/tesseract` (version 5.5.3, leptonica-1.87.0) with language packs `eng` and `osd`.

The auditor independently executed `TesseractOCRAdapter` on an actual raster image containing rendered text:
```
Tesseract extracted text: 'Audit Tesseract Real Test 999'
Confidence: 96.33%
Blocks count: 1
First block bbox: l=50.0, b=699.5, r=291.5, t=713.0
First word bbox: l=50.0, b=699.5, r=91.0, t=713.0, conf=95.94%
```
- **Word-Level Parsing:** Directly parses level-5 TSV entries from Tesseract stdout, extracting individual words with authentic confidence ratings.
- **Coordinate Transformation:** Accurately converts pixel coordinates (top-left origin, `px_t`, `px_l`) to PDF points (bottom-left origin) using `scale = 72.0 / dpi`:
  $$box\_t = page\_height\_pts - (px\_t \times scale)$$
  $$box\_b = page\_height\_pts - ((px\_t + px\_h) \times scale)$$
- **Error Handling:** Non-zero exits raise `RuntimeError`, timeouts raise `TimeoutError` after 60 seconds.

### 5.2 Critical Failure: Blank Image Generation by PDFRenderer (Finding 2B-H01)
While `TesseractOCRAdapter` functions correctly in isolation, the end-to-end OCR pipeline on PDFs fails:
1. In `src/docagent/document_intelligence/rendering/renderer.py` lines 85–100:
   ```python
   try:
       import pypdfium2 as pdfium
       pdf = pdfium.PdfDocument(str(src))
       page = pdf.get_page(page_idx)
       scale = effective_dpi / 72.0
       image = page.render(scale=scale).to_pil()
       img_png = out_dir / f"{src.stem}_p{page_number}_{effective_dpi}dpi.png"
       image.save(str(img_png))
       rendered_via_adapter = True
   except ImportError:
       pass
   ```
2. In `pypdfium2`, `bitmap.to_pil()` requires `PIL` (`Pillow`).
3. Running `import PIL` in `.venv` raises `ModuleNotFoundError: No module named 'PIL'`.
4. The `except ImportError:` block catches this `ModuleNotFoundError` and falls back to `_write_binary_ppm()`, which generates a completely blank white image:
   ```python
   row_bytes = b"\xff\xff\xff" * width
   for _ in range(height):
       f.write(row_bytes)
   ```
5. When `OCRRouter._ocr_scanned_page` passes this rendered image to `TesseractOCRAdapter`, Tesseract processes a blank image, detects 0 words, and returns 0 blocks without raising any error.
6. Empirical reproduction on `tests/fixtures/pdf_builder.py:create_minimal_scanned_pdf`:
   ```
   Tesseract available: True
   Extracted blocks with real Tesseract: 0
   Errors: []
   ```
This is a **HIGH** severity defect that must be remediated.

---

## 6. OCR Routing Audit

**Target:** [`src/docagent/document_intelligence/ocr/router.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ocr/router.py)

- **Modality-Driven Dispatch:**
  - `DocumentModality.DIGITAL` $\to$ Native PDF text parsing.
  - `DocumentModality.SCANNED` $\to$ Page rendering + OCR adapter.
  - `DocumentModality.MIXED` $\to$ Hybrid extraction.
- **Hybrid Extraction & De-duplication:**
  - Preserves all native digital blocks.
  - Adds OCR blocks only if their bounding boxes do not overlap native blocks ($\text{IoU} < 0.10$).
  - Re-indexes reading order across combined blocks.
  - Correctly preserves per-block `extraction_method` (`NATIVE_PDF` vs `OCR`) and provenance.
- **Weakness Identified (Finding 2B-L04):**
  - If OCR fails during hybrid extraction on a mixed page (lines 175–179), the router catches the exception, logs a warning, and returns the native blocks without adding the failure message to `page.errors`.

---

## 7. Layout Analysis Audit

**Target:** [`src/docagent/document_intelligence/layout/analyzer.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/layout/analyzer.py)

- **Multi-Column Reading Flow:**
  - Detects 2-column and 3-column splits using horizontal midpoint and gutter bounds (`multi_column_gutter_pts=15.0`).
  - Separates spanning top titles, processes Column 1 top-to-bottom, then Column 2 top-to-bottom, and finishes with bottom spanning blocks.
- **Cross-Page Repeated Headers & Footers:**
  - Uses `_normalize_for_comparison()` replacing digits with `#` (e.g., `Page 1 of 5` $\to$ `page # of #`).
  - Correctly suppresses running headers and footers appearing across $\ge 40\%$ of document pages.
- **Heading Candidates:**
  - Identifies headings using statistical font size comparison ($max\_font \ge 1.15 \times median\_font$), bold styling on short lines, or section numbering patterns.
  - **Limitation (Finding 2B-L01):** Classifies all headings as generic `BlockType.HEADING`. Does not assign hierarchical `H1`, `H2`, or `H3` levels.
- **Chart Candidate Detection:**
  - Inspects figure captions and surrounding blocks for keywords (`chart`, `graph`, `plot`, `histogram`).
  - Updates `figure_type = FigureType.CHART` without fabricating numeric data or hallucinating chart values.

---

## 8. Table Extraction Audit

**Target:** [`src/docagent/document_intelligence/tables/rule_based.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/tables/rule_based.py)

- **Extraction Strategies:**
  1. *Strategy 1 (Intra-block whitespace):* Detects multi-column tabular text within a single block using tabs and $\ge 2$ spaces.
  2. *Strategy 2 (Grid-aligned blocks):* Groups spatially separated blocks sharing vertical baseline $b$ into rows, clustering contiguous rows with matching column counts.
  3. *Strategy 3 (Consecutive single-line row blocks):* Clusters single-line blocks sharing vertical gaps within $[-5.0, 35.0]$ points.
- **Safe Degradation (`REGION_ONLY`):**
  - If column counts vary wildly ($> 3$ difference), returns `extraction_status="REGION_ONLY"` with `cells=[]` and `csv_repr=None`. Prevents hallucinatory cell alignment.
- **Security Defect: Unmitigated CSV Formula Injection (Finding 2B-M02):**
  - In `_detect_table_in_block` and `_detect_grid_tables`, raw cell text starting with `=`, `+`, `-`, `@`, or `\t` is written directly into CSV representations via `csv.writer` without formula escaping.
  - In spreadsheet software, leading formula operators trigger dynamic code execution (CSV / DDE Injection).

---

## 9. Figure & Image Extraction Audit

**Target:** [`src/docagent/document_intelligence/figures/extractor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/figures/extractor.py)

- **Capability Boundary:** Supports embedded raster images (`FPDF_PAGEOBJ_IMAGE` / type 3) in JPEG, PNG, and raw RGB formats (converting raw RGB to PPM without PIL). Does not extract vector charts or inline drawing path commands.
- **Content-Addressed Storage:** Persists binaries to `data/artifacts/figures/{sha256[:2]}/{sha256}.{ext}` with atomic staging and renaming. Eliminates base64 bloating in JSON.
- **Resource Boundary (Finding 2B-L03):** Does not check maximum image byte size before reading stream data into memory.

---

## 10. Extraction Service & Persistence Audit

**Target:** [`src/docagent/document_intelligence/extraction/service.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/extraction/service.py)

- **End-to-End Orchestration:** Coordinates identification $\to$ page routing $\to$ layout analysis $\to$ table extraction $\to$ figure storage $\to$ atomic persistence.
- **Artifact Serialization:** Writes versioned `DocumentExtractionResult` (`schema_version="1.0.0"`) to `data/artifacts/extractions/{doc_id}.json` using temporary file creation and atomic replacement (`tmp.replace(target)`).
- **SQLite WAL Persistence:** Indexes extraction summaries in the `document_extractions` table in `data/database/docagent.db` under WAL mode.
- **Partial Failure Representation:** Correctly reports `ExtractionStatus.PARTIAL` if some pages fail while others succeed, preserving page-level `errors`.

---

## 11. Governed Tool Integration Audit

**Targets:**
- [`config/tools/registry.yaml`](file:///Users/anurag/Projects/DocAgent/config/tools/registry.yaml)
- [`src/docagent/document_intelligence/tools/`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/tools/)
- [`src/docagent/tools/isolation/`](file:///Users/anurag/Projects/DocAgent/src/docagent/tools/isolation/)

| Tool ID | Autonomy Level | Timeout | Execution Mode | Schema Valid | Verified in Subprocess |
|---|---|---|---|---|---|
| `parse_digital_pdf` | Level 1 | 30s | `SUBPROCESS_ISOLATED` | Yes | **PASS** |
| `extract_table_data` | Level 1 | 30s | `SUBPROCESS_ISOLATED` | Yes | **PASS** |
| `extract_document` | Level 1 | 60s | `SUBPROCESS_ISOLATED` | Yes | **PASS** |

- **Subprocess Isolation:** Document tools are rejected by `ToolRegistry` if configured in-process. All document tools execute in child worker processes managed by `SubprocessRunner`.
- **Workspace Path Enforcement:** Evaluated at three independent levels:
  1. `PolicyEngine.evaluate()` before permission granting.
  2. `SubprocessRunner._execute_process()` before spawning child process.
  3. `worker.py` independently inside the child process before loading tool handlers.

---

## 12. Phase 2A Carry-Forward & Residual Observations Audit

| Phase 2A Requirement | Status | Audit Verification |
|---|---|---|
| SHA-256 Content-Addressed Ingestion | **PASS** | CAS paths partition by hash prefix (`data/processed/{h[:2]}/{h}.ext`). |
| Atomic CAS Storage & Replacement | **PASS** | Verified across ingestion CAS, figure artifacts, and extraction JSON files. |
| Workspace Path Traversal Protection | **PASS** | Symlink resolution and boundary containment strictly enforced. |
| Subprocess Hard Timeout & Process Group Kill | **PASS** | `setsid()` process group creation with dual-phase `SIGTERM`/`SIGKILL`. |
| Bounded Subprocess Output | **PASS** | Worker IPC pipe capped at 5 MB to prevent memory bloat. |
| **Residual Observation A (Cumulative Decompression Budget)** | **RESOLVED** | Implemented in `PDFModalityDetector`: enforces `max_cumulative_decompressed_bytes`, `max_inspected_streams`, and `max_inspection_time_seconds`. |
| **Residual Observation B (Bounded Single-Pass PDF Reading)** | **RESOLVED** | Implemented in `PDFModalityDetector`: replaces `stat()` + `read_bytes()` with single-pass `with open(...) as f: f.read(limit + 1)`. |

---

## 13. Dependency, Licensing & Platform Audit

- **Dependency Tree:**
  - `pyproject.toml` declares `pypdfium2>=0.40.0` under optional `pdf` group.
  - Missing dependency: `Pillow` is not listed, causing `PDFRenderer` failure (Finding 2B-H01).
- **Licensing Compliance:**
  - `pypdfium2`: Apache-2.0 / BSD-3-Clause.
  - PDFium binary: Apache-2.0 / BSD-3-Clause.
  - Tesseract: Apache-2.0.
  - Leptonica: BSD-2-Clause.
  - **Zero AGPL dependencies** exist in the project tree. Commercial use constraints are respected.
- **Apple Silicon Compatibility:**
  - Native ARM64 execution verified on Apple Silicon macOS. Tesseract runs via Homebrew NEON-accelerated binary.

---

## 14. Resource & Performance Measurements

All measurements performed locally on Apple Silicon (ARM64, 16 GB unified memory):

| Component / Operation | Workload | Latency | Peak Memory | Resource Assessment |
|---|---|---|---|---|
| Native PDF Parser | 1-page digital PDF | 17.3 ms (warm: 1.2 ms) | 50.1 MB | Extremely lightweight |
| Native PDF Parser | 2-page structured report | 1.2 ms | 50.1 MB | Scalable |
| Pure-Python Fallback | 2-page structured report | 1.3 ms | 50.1 MB | Fast |
| Layout Analyzer | 2-page multi-column document | 0.54 ms | 50.1 MB | Negligible overhead |
| Table Extractor | 1-page complex table | 0.46 ms | 50.1 MB | Negligible overhead |
| Figure Extractor | 1-page embedded image | 0.47 ms | 50.1 MB | Negligible overhead |
| End-to-End Extraction Service | 2-page digital report | 8.66 ms | 50.1 MB | Well within interactive limits |
| Tesseract OCR Adapter | 1-page scanned PPM (144 DPI) | 161.6 ms | ~65 MB | Fast and bounded |

---

## 15. Regression & Quality Gate Results

| Test Gate | Scope | Command | Expected | Observed | Status |
|---|---|---|---|---|---|
| Full Pytest Suite | Entire repository | `pytest --cov=src/docagent` | $\ge 248$ pass, 0 fail | **248 passed, 0 failed** in 10.27s | **PASS** |
| Test Coverage | `src/docagent` | `pytest-cov` | $\ge 90\%$ line coverage | **93% line coverage** | **PASS** |
| Code Formatting | All source files | `ruff format --check src tests` | 0 format issues | 139 files formatted | **PASS** |
| Linter Checks | All source files | `ruff check src tests` | 0 lint errors | 0 errors | **PASS** |
| Static Type Checker | Source, tests, scripts | `mypy src tests scripts` | 0 type errors | 0 errors (140 files) | **PASS** |
| Phase 0 Foundation | Arch, config, ADRs | `python scripts/verify_phase0.py` | All checks pass | All checks passed | **PASS** |

---

## 16. Audit Findings Register

| Finding ID | Severity | Category | Affected File(s) | Summary & Impact | Blocks Phase 2C? |
|---|---|---|---|---|---|
| **2B-H01** | **HIGH** | Functionality | [`rendering/renderer.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/rendering/renderer.py#L91) | `PDFRenderer` fails on `.to_pil()` due to missing PIL dependency, silently generating blank white PPM images; breaks real OCR on scanned PDFs. | **YES** |
| **2B-M01** | **MEDIUM** | Security / Resilience | [`parsing/native_pdf.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/parsing/native_pdf.py#L177) | Pure-Python parser fallback performs unbounded `zlib.decompress` and unbounded `read_bytes`, exposing fallback to zip-bomb risks. | **NO (Remediate)** |
| **2B-M02** | **MEDIUM** | Security | [`tables/rule_based.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/tables/rule_based.py#L166) | CSV formula injection unmitigated when exporting tabular cells starting with `=`, `+`, `-`, `@`. | **NO (Remediate)** |
| **2B-L01** | **LOW** | Schema / Modeling | [`extraction/models.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/extraction/models.py#L74) | Heading hierarchy (`H1`/`H2`/`H3`) is not differentiated in domain models or layout analyzer. | **NO** |
| **2B-L02** | **LOW** | Architecture | [`tables/rule_based.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/tables/rule_based.py#L46) | Lack of cross-page table stitching for tables spanning across page boundaries. | **NO** |
| **2B-L03** | **LOW** | Resource Limits | [`figures/extractor.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/figures/extractor.py#L108) | `FigureExtractor` lacks maximum image dimension and byte size threshold. | **NO** |
| **2B-L04** | **LOW** | Observability | [`ocr/router.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ocr/router.py#L175) | OCR failure on mixed page silently returns native blocks without appending error to `page.errors`. | **NO** |

---

## 17. Detailed Finding Reports

### Finding 2B-H01: PDFRenderer Silently Generates Blank PPM Images Due to Missing PIL Dependency
- **Severity:** HIGH
- **Root Cause:** In `PDFRenderer.render_page()`, lines 91–95 call `page.render().to_pil()` to obtain an image and save it as PNG. `pypdfium2` requires `PIL` for `.to_pil()`. Because `Pillow` is not declared or installed, an `ImportError` (`ModuleNotFoundError`) is raised. The exception handler catches `ImportError` and delegates to `_write_binary_ppm()`, which generates a completely blank white PPM image.
- **Evidence:** Tested empirically: passing any scanned PDF through `PDFRenderer` into `TesseractOCRAdapter` results in 0 extracted blocks because the raster image is pure white.
- **Remediation:** Convert `bitmap.buffer` directly from `pypdfium2`'s native BGR buffer into a binary RGB PPM image in pure Python (mirroring the zero-dependency approach used in `FigureExtractor`), or declare and install `Pillow`.
- **Status:** Blocks Phase 2C.

### Finding 2B-M01: Pure-Python Fallback Parser Unbounded Decompression
- **Severity:** MEDIUM
- **Root Cause:** In `NativePDFParser._parse_with_pure_python()`, lines 177 and 191–198 call `pdf_path.read_bytes()` and `zlib.decompress(data)` without file size or decompressed byte boundaries.
- **Evidence:** Code inspection of `native_pdf.py:195`.
- **Remediation:** Port `_decompress_bounded` from `modality.py` into `NativePDFParser`.
- **Status:** Non-blocking with conditions.

### Finding 2B-M02: Unescaped CSV Formula Injection
- **Severity:** MEDIUM
- **Root Cause:** `RuleBasedTableExtractor` outputs raw text in CSV rows without checking for leading formula operators (`=`, `+`, `-`, `@`, `\t`).
- **Evidence:** Code inspection of `rule_based.py:166` and `287`.
- **Remediation:** Prefix unsafe leading characters with `'` or escape them prior to writing CSV output.
- **Status:** Non-blocking with conditions.

---

## 18. Release Gate & Remediation Register

To authorise Phase 2C, the following focused Phase 2B remediation patch is required:

1. **Resolve 2B-H01 (Mandatory):** Fix `PDFRenderer` to render actual page pixels without failing on missing `PIL`. Use direct PPM raster generation from `pypdfium2` bitmap buffer.
2. **Resolve 2B-M01 (Mandatory):** Add bounded decompression limits to `NativePDFParser._parse_with_pure_python`.
3. **Resolve 2B-M02 (Mandatory):** Sanitize formula operators in `RuleBasedTableExtractor` CSV output.
4. **Resolve 2B-L04 (Recommended):** Record hybrid OCR failures into `page.errors`.

---

## 19. Final Acceptance Decision

**Verdict:** **NOT ACCEPTED**

### Grounds for Decision:
While the architecture, native PDF parser, layout analyzer, table extractor, figure storage, and governed tools demonstrate high engineering quality, **Finding 2B-H01** represents a high-severity functional breakdown: real OCR on rendered PDFs is non-functional because `PDFRenderer` silently produces blank images. Under Section 19 of the Technical Acceptance Protocol, Phase 2C cannot be authorized when a high-severity defect remains in an essential document extraction pathway.

A focused remediation patch must be created and independently audited before Phase 2C is authorized.

**Phase 2C Authorisation:** **WITHHELD / BLOCKED**
