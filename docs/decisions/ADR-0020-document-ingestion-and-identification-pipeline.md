# ADR-0020: Document Ingestion, Cryptographic Identification, and Modality Detection Pipeline

## Context
DocAgent is an autonomous, persistent, local-first document intelligence agent. Ingesting untrusted user-supplied documents presents security and reliability challenges:
1. Extension Spoofing: Malicious or misconfigured inputs may disguise executable or binary payloads as `.pdf`, `.png`, or `.jpg` documents.
2. Ingestion Duplication: Repeated ingestion of identical large files wastes storage and computation if not deduplicated.
3. Processing Ambiguity: Treating scanned documents as digital documents leads to empty text extraction, while running expensive OCR on pure digital vector PDFs wastes CPU and memory resources.
4. Storage Pollution: Unregulated ingestion directly into working directories compromises reproducibility and security isolation.

## Decision
1. **Cryptographic Content-Addressed Storage & Atomic Write Protocol:**
   - Every incoming document is hashed using SHA-256 over its complete byte stream during ingestion.
   - Pre-flight file size checks enforce `max_file_size_bytes` before ingestion.
   - Files are stored in a partitioned storage tree (`data/processed/{sha256[:2]}/{sha256}.{ext}`) with collision detection, deduplication, and corruption recovery:
     - If a destination CAS file already exists, its SHA-256 hash and byte size are re-verified. Corrupted or partially written CAS files are unlinked and cleanly overwritten.
     - Ingestion writes to a staging file (`.tmp_{sha256}_{uuid}`) in the destination directory, flushes and calls `os.fsync()`, verifies hash and size, and atomically moves the file into place using `os.replace()`.
     - If ingestion fails or an exception occurs, the temporary staging file is deleted in a `finally` block.
   - All input and storage paths are strictly validated against workspace boundaries (`validate_workspace_path`).

2. **Deterministic Binary Magic Byte Identification:**
   - File extensions are treated strictly as user hints.
   - The ingestion pipeline inspects binary magic byte headers for all supported formats:
     - PDF: `%PDF-` prefix at byte offset 0-1024.
     - PNG: `\x89PNG\r\n\x1a\n` (8-byte signature).
     - JPEG: `\xff\xd8\xff` SOI marker.
   - Any discrepancy between declared file extension and binary magic bytes is flagged as `extension_spoofed: True`.

3. **Bounded Pure-Python Modality Detection & Stream Decompression:**
   - Pre-flight stat verification enforces `max_file_size_bytes` before reading PDF bytes into memory.
   - Compressed PDF content streams (`/Filter /FlateDecode`) are decompressed in memory using `zlib.decompressobj().decompress(stream_data, max_decompressed_bytes + 1)`.
   - Stream decompression is strictly bounded by `max_decompressed_stream_bytes` (default 5 MB per stream) to prevent decompression bomb / zip-bomb denial of service.
   - Single pages with both vector text operators (`BT`, `ET`, `Tj`, `TJ`) and raster image XObjects (`/Subtype /Image`) are classified as `MIXED`.
   - If stream filters cannot be safely decompressed (e.g. `/LZWDecode`, `/Crypt`) or page structures contain no structural evidence, modality defaults to `UNKNOWN` with explanatory `inspection_notes` rather than manufacturing false certainty.
   - Document-level modality aggregates page results:
     - `DIGITAL`: All pages are digital (or empty without images).
     - `SCANNED`: All pages are scanned (pure raster images without text).
     - `MIXED`: Document contains mixed pages, or a combination of digital and scanned pages.
     - `UNKNOWN`: Insufficient evidence or unparsed filters across all pages.

4. **Persistence & Observability:**
   - All document records are persisted in SQLite WAL database (`documents` table) linked to task IDs and parent ingestion jobs.
   - Typed telemetry events (`DOCUMENT_INGESTED`, `FILE_IDENTIFIED`, `PDF_INSPECTED`) record lifecycle operations with strict allowlist payload redaction.

## Consequences
- **Positive:** Immune to file extension spoofing; zero redundant physical storage for identical files; clear deterministic routing for downstream extraction.
- **Positive:** Local-first zero network dependencies; operates on local files without external cloud APIs.
- **Negative:** Requires an initial SHA-256 hash computation pass and byte inspection prior to pipeline processing.
