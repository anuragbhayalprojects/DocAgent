# ADR-0020: Document Ingestion, Cryptographic Identification, and Modality Detection Pipeline

## Context
DocAgent is an autonomous, persistent, local-first document intelligence agent. Ingesting untrusted user-supplied documents presents security and reliability challenges:
1. Extension Spoofing: Malicious or misconfigured inputs may disguise executable or binary payloads as `.pdf`, `.png`, or `.jpg` documents.
2. Ingestion Duplication: Repeated ingestion of identical large files wastes storage and computation if not deduplicated.
3. Processing Ambiguity: Treating scanned documents as digital documents leads to empty text extraction, while running expensive OCR on pure digital vector PDFs wastes CPU and memory resources.
4. Storage Pollution: Unregulated ingestion directly into working directories compromises reproducibility and security isolation.

## Decision
1. **Cryptographic Content-Addressed Storage:**
   - Every incoming document is hashed using SHA-256 over its complete byte stream during ingestion.
   - Files are stored in a partitioned storage tree (`data/processed/{sha256[:2]}/{sha256}.{ext}`) with collision detection and deduplication.
   - If a document with identical hash already exists in the repository, duplicate ingestion returns the existing record rather than duplicating physical storage.

2. **Deterministic Binary Magic Byte Identification:**
   - File extensions are treated strictly as user hints.
   - The ingestion pipeline inspects binary magic byte headers for all supported formats:
     - PDF: `%PDF-` prefix at byte offset 0-1024.
     - PNG: `\x89PNG\r\n\x1a\n` (8-byte signature).
     - JPEG: `\xff\xd8\xff` SOI marker.
   - Any discrepancy between declared file extension and binary magic bytes is flagged as `extension_spoofed: True`.

3. **Pure-Python Modality Detection:**
   - PDFs are categorized into `DIGITAL`, `SCANNED`, or `MIXED` using structural ISO 32000-1 markers:
     - `DIGITAL`: Presence of font resources (`/Font`), encoding dictionaries, and text rendering operators (`BT`, `ET`, `Tj`, `TJ`), with no full-page raster image overlays.
     - `SCANNED`: Absence of text operators and fonts, accompanied by raster image XObjects (`/Subtype /Image`).
     - `MIXED`: Presence of both rendered vector text and embedded raster images across pages.
   - This modality decision determines whether downstream pipelines (Phase 2B) route to direct PDF text extraction or OCR pipelines.

4. **Persistence & Observability:**
   - All document records are persisted in SQLite WAL database (`documents` table) linked to task IDs and parent ingestion jobs.
   - Typed telemetry events (`DOCUMENT_INGESTED`, `FILE_IDENTIFIED`, `PDF_INSPECTED`) record lifecycle operations with strict allowlist payload redaction.

## Consequences
- **Positive:** Immune to file extension spoofing; zero redundant physical storage for identical files; clear deterministic routing for downstream extraction.
- **Positive:** Local-first zero network dependencies; operates on local files without external cloud APIs.
- **Negative:** Requires an initial SHA-256 hash computation pass and byte inspection prior to pipeline processing.
