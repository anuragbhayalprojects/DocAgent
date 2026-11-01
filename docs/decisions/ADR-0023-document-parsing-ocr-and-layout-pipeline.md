# ADR-0023: Document Parsing, OCR and Layout Pipeline Architecture

## Context
Phase 2B of DocAgent introduces document extraction capabilities: native digital parsing, OCR routing, layout structure analysis, table extraction, and image/figure extraction.

Key architectural and governance requirements:
1. **Evidence Preservation:** Every extracted layout block, cell, and figure must preserve genuine geometric coordinates originating from the underlying parser/OCR engine in PDF points (72 DPI, bottom-left origin). Under Agent Constitution Principle 1 (Truth & Evidence Grounding), coordinates and bounding boxes must **never** be generated or guessed by an LLM.
2. **Deterministic Dual-Path Pipeline:** Born-digital PDF pages must be parsed directly from native text operators and font definitions to achieve millisecond latency and exact glyph boundaries. Scanned pages must be routed to OCR. Mixed pages must merge native vector text with OCR on non-overlapping raster regions without duplicating content.
3. **Licensing & Dependencies:** In adherence to ADR-0022, copyleft licenses (such as GNU AGPL-3.0 in PyMuPDF/fitz) are prohibited. Native parsing is powered by `pypdfium2` (permissively licensed under Apache-2.0 and BSD-3-Clause) with a deterministic pure-Python ISO 32000-1 binary fallback. OCR utilizes system-installed Tesseract (Apache-2.0) via direct TSV streaming with genuine confidence values, avoiding GPL wrapper libraries.
4. **Layout Primitives without Hallucination:** Document layout elements (headings, paragraphs, headers, footers, list items, captions) are classified via deterministic rule-based and statistical heuristics. Repeated headers and footers are identified across document pages. Multi-column reading order partitions blocks cleanly. Figures are classified as chart candidates only if captions or nearby context contain chart indicators; no synthetic chart data is hallucinated.
5. **Table Extraction Degradation:** Rule-based table detection identifies columnar whitespace, gutters, and baselines. When tabular boundaries are ambiguous, the system safely records the region boundary with `extraction_status="REGION_ONLY"` rather than hallucinating cell contents or grid intersections.
6. **Subprocess Isolation:** In accordance with ADR-0017, all document-processing tools (`parse_digital_pdf`, `extract_table_data`, `extract_document`) run strictly under `ToolExecutionMode.SUBPROCESS_ISOLATED` with hard execution timeouts and workspace containment checks.
7. **Artifact Persistence:** Full extraction results are persisted as versioned JSON artifacts (`data/artifacts/extractions/<document_id>.json`). Extracted figure binaries are persisted in sharded content-addressed storage (`data/artifacts/figures/<sha256[:2]>/<sha256>.<ext>`), preventing base64 bloat across event streams and metadata records. Extraction summaries are indexed in SQLite WAL storage (`document_extractions` table).

## Decision
1. **Domain Extraction Models:**
   - Define versioned, immutable Pydantic models (`BoundingBox`, `BlockType`, `FigureType`, `ExtractionMethod`, `ExtractedSpan`, `ExtractedBlock`, `TableCell`, `ExtractedTable`, `ExtractedFigure`, `ExtractedPage`, `DocumentExtractionResult`) in `src/docagent/document_intelligence/extraction/models.py`.
2. **Native Parsing:**
   - Implement `NativePDFParser` using `pypdfium2` text rectangle extraction and reading-order clustering, backed by a deterministic pure-Python ISO 32000-1 fallback.
3. **Pluggable OCR Adapters & Router:**
   - Implement `BaseOCRAdapter` contract with `TesseractOCRAdapter` (parsing TSV level 5 output to extract genuine word-level confidences and convert coordinates to PDF points) and `MockOCRAdapter` (for deterministic test environments).
   - Implement `OCRRouter` routing DIGITAL to native, SCANNED to raster render + OCR, MIXED to hybrid vector + raster merge, and UNKNOWN to native with OCR fallback.
4. **Layout & Reading Order Engine:**
   - Implement `LayoutAnalyzer` supporting multi-column partitioning, cross-page repeated header/footer detection, statistical heading classification, and chart candidate tagging without hallucination.
5. **Table Extraction Engine:**
   - Implement `RuleBasedTableExtractor` supporting multi-line formatted blocks, multi-block grids, and consecutive row sequences with clean CSV output and safe `REGION_ONLY` fallback.
6. **Figure Extraction:**
   - Implement `FigureExtractor` extracting embedded raster images from PDF objects or arbitrary image bytes, storing them in sharded content-addressed storage.
7. **Governed Tools:**
   - Expose `parse_digital_pdf`, `extract_table_data`, and `extract_document` declaring `execution_mode: SUBPROCESS_ISOLATED` in `config/tools/registry.yaml` and registered with `PermissionBroker`.

## Consequences
- **Positive:** Full compliance with evidence grounding principles; bounding boxes reflect actual document bytes.
- **Positive:** Complete avoidance of AGPL copyleft liabilities.
- **Positive:** Resilient multi-column reading order and cross-page header/footer normalization.
- **Positive:** Clean modularity; future advanced extractors (e.g. Table-Transformer, LayoutLM) can be plugged in as alternate adapters without modifying pipeline interfaces.
- **Negative:** Full rasterization and OCR require system-level `tesseract` and optional `pypdfium2` binaries.
