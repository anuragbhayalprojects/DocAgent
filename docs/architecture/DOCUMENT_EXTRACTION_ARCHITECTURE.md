# DocAgent Document Extraction Architecture (Phase 2B)

## 1. Executive Summary

Phase 2B establishes the document extraction, OCR routing, and layout understanding foundation for DocAgent. Operating under the principles of **evidence preservation**, **truth grounding**, and **subprocess isolation**, the extraction engine decomposes incoming documents into versioned, structured primitives (pages, blocks, spans, tables, figures) with genuine bounding box coordinates in PDF points (72 DPI, bottom-left origin).

Per **Agent Constitution Principle 1**, geometric coordinates, table structures, and confidence metrics originate strictly from deterministic parsers and OCR engines, and are **never generated, guessed, or hallucinated by an LLM**.

---

## 2. Architectural Overview

```mermaid
flowchart TD
    DocFile["Input Document (PDF)"] --> ModDetect["PDFModalityDetector (Binary Scan)"]
    ModDetect --> DocService["DocumentExtractionService"]
    
    DocService --> PageRouter{"OCRRouter (Per Page)"}
    
    PageRouter -->|DIGITAL| NativeParser["NativePDFParser (pypdfium2 / ISO 32000-1)"]
    PageRouter -->|SCANNED| RasterOCR["PDFRenderer -> TesseractOCRAdapter (TSV)"]
    PageRouter -->|MIXED| HybridMerge["Native Text + Non-Overlapping OCR"]
    PageRouter -->|UNKNOWN| FallbackOCR["Native with OCR Fallback"]

    NativeParser --> LayoutEng["LayoutAnalyzer"]
    RasterOCR --> LayoutEng
    HybridMerge --> LayoutEng
    FallbackOCR --> LayoutEng

    DocService --> TableExt["RuleBasedTableExtractor"]
    DocService --> FigExt["FigureExtractor"]

    LayoutEng --> Assemble["DocumentExtractionResult Assembly"]
    TableExt --> Assemble
    FigExt --> Assemble

    Assemble --> ArtifactStorage["Atomic Write -> data/artifacts/extractions/<doc_id>.json"]
    Assemble --> FigStorage["Atomic CAS -> data/artifacts/figures/<hash[:2]>/<hash>.<ext>"]
    Assemble --> SQLiteDB["SQLite Task/Document Repository (document_extractions table)"]
```

---

## 3. Core Subsystems

### 3.1. Native Vector PDF Parser (`NativePDFParser`)
- **Primary Engine:** `pypdfium2` (Apache-2.0 / BSD-3-Clause) extracting character and word bounding boxes, font metadata, and natural reading order.
- **Deterministic Pure-Python Fallback:** Conforms to ISO 32000-1 specification to parse raw and Flate-compressed text operators (`Tj`, `TJ`) and Font dictionaries with zero external library overhead.
- **Licensing Safety:** Completely eliminates AGPL copyleft liability associated with PyMuPDF/fitz (ADR-0022).

### 3.2. Pluggable OCR Routing (`OCRRouter` & `BaseOCRAdapter`)
- **Adapter Contract:** `BaseOCRAdapter` with methods `is_available()`, `ocr_image(...)`, and `get_version()`.
- **Production Adapter (`TesseractOCRAdapter`):**
  - Streams TSV level 5 output from Tesseract CLI.
  - Parses word-level tokens, bounding boxes, and genuine float confidences (0.0 to 100.0).
  - Converts top-left image pixel coordinates to 72 DPI PDF point coordinates.
- **Test Adapter (`MockOCRAdapter`):** Deterministic mock OCR adapter for rapid and hermetic CI testing.
- **Routing Rules:**
  - `DIGITAL`: Directly parsed by `NativePDFParser`.
  - `SCANNED`: Rasterized via `PDFRenderer` and processed through OCR adapter.
  - `MIXED`: Native vector text preserved; OCR applied to unrendered raster image regions with Intersection-over-Union (IoU) overlap gating to eliminate duplicate tokens.
  - `UNKNOWN`: Native text parsed first; falls back to OCR if no native text is found.

### 3.3. Structural Layout Analysis (`LayoutAnalyzer`)
- **Statistical Block Classification:**
  - `HEADING`: Ratio of block font size to median document body font size exceeds threshold ($\ge 1.15$), bold short titles, or section numbered patterns (e.g., `Section 1.2`, `2.1 Background`).
  - `HEADER`: Positional placement within top margin ($10\%$ of page height) or confirmed cross-page repetition.
  - `FOOTER`: Positional placement within bottom margin ($10\%$ of page height), page number regex patterns (e.g., `Page 1 of 5`), or cross-page repetition.
  - `LIST_ITEM`: Detected via item markers (`•`, `-`, `*`, `1.`, `a)`).
  - `CAPTION`: Caption patterns (`Figure 1:`, `Table 2:`) or proximity to graphical elements.
  - `PARAGRAPH`: General body text.
- **Reading Order Detection:** Partitions pages into multi-column clusters (left, right, top-spanning title, bottom-spanning footnote) and sorts naturally column-by-column.
- **Cross-Page Repeated Header/Footer Analysis:** Normalizes variable numbers/dates (e.g. `Page 1 of 5` $\rightarrow$ `page # of #`) to detect persistent document headers and footers across multi-page runs.
- **Chart Candidate Detection:** Tags figures as `FigureType.CHART` if captions or context reference chart indicators without hallucinating synthetic chart data.

### 3.4. Table Extraction (`RuleBasedTableExtractor`)
- **Multi-Line Formatted Block Detection:** Whitespace/tab-separated column alignments across lines.
- **Multi-Block Spatial Grid Detection:** Contiguous rows sharing common horizontal baselines and vertical gutters.
- **Consecutive Row Sequence Detection:** Contiguous single-row blocks aligned vertically and sharing column structures.
- **Safe Degradation:** If tabular structures exhibit wild irregularities, emits `ExtractedTable` with `extraction_status="REGION_ONLY"` without hallucinating cell contents or grid intersections.
- **Deliverables:** Structured `TableCell` models with row/column indices, cell bounding boxes, and clean CSV representations.

### 3.5. Figure and Image Extraction (`FigureExtractor`)
- **Embedded Raster Extraction:** Inspects PDF page objects for `FPDF_PAGEOBJ_IMAGE` via PDFium or streams image XObjects.
- **Content-Addressed Storage:** Stores binary artifacts in `data/artifacts/figures/<sha256[:2]>/<sha256>.<ext>` using atomic temporary writes and renames.
- **Zero Base64 Bloat:** Prevents base64 payloads from bloating database metadata and telemetry event streams.

### 3.6. Governed Tool Foundation
All extraction capabilities are mediated by the central `PermissionBroker` under `ToolExecutionMode.SUBPROCESS_ISOLATED`:
1. `parse_digital_pdf` (`ParseDigitalPDFTool`): Extracts digital blocks and reading order.
2. `extract_table_data` (`ExtractTableDataTool`): Extracts tables, cell grids, and CSV representations.
3. `extract_document` (`ExtractDocumentTool`): End-to-end full document extraction orchestrator.

---

## 4. Security, Isolation, and Hard Limits
- **Workspace Containment:** Child worker subprocesses validate all file paths against configured workspace boundaries.
- **Cumulative Decompression Budget:** Cumulative stream decompression budget across document inspection prevents decompression bomb attacks.
- **Single-Pass Bounded File Reading:** File descriptors are opened once and read up to bounded limits, eliminating TOCTOU race conditions.
- **Process Boundaries:** Document extraction tools run in dedicated worker subprocesses with SIGKILL timeout enforcement.
