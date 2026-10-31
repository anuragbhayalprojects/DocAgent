# DocAgent — Document Ingestion & File Identification Architecture
**Authoritative Architecture Document**  
**Subsystem:** Document Intelligence — Ingestion, File Identification & Rendering  
**Milestone:** Phase 2A: Document Ingestion, File Identification & Subprocess Isolation  
**Status:** Approved & Implemented  
**Date:** 2026-10-31  

---

## 1. Architectural Purpose & Scope

The **Document Ingestion & File Identification Subsystem** (`src/docagent/document_intelligence/`) provides the secure, local-first document onboarding layer for DocAgent.

In accordance with [ADR-0011](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0011-digital-pdf-first.md), [ADR-0020](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0020-document-ingestion-and-identification-pipeline.md), and [ADR-0022](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md):
- Documents entering DocAgent are cryptographically verified via **SHA-256** content-addressing.
- File extensions are never trusted; file formats are identified deterministically via **binary magic bytes**.
- PDF documents undergo structural ISO 32000-1 inspection to detect **modality** (`DIGITAL`, `SCANNED`, or `MIXED`).
- Page rendering is executed with constant-memory page streaming, supporting permissively-licensed engines (`pypdfium2`, Apache-2.0) and deterministic binary fallbacks with zero AGPL liabilities.

```mermaid
graph TD
    UserFile[Incoming Document / Path] --> IngestionTool[IngestDocumentTool]
    IngestionTool --> Svc[DocumentIngestionService]
    Svc --> Hash[Compute SHA-256 & Byte Count]
    Svc --> Dedup{SHA-256 in DB?}
    Dedup -->|Yes: Duplicate| ReturnExisting[Return Existing Document Record]
    Dedup -->|No: New Document| MagicDetector[FileFormatDetector]
    MagicDetector -->|Binary Magic Bytes| FormatValidation[Detect Format & Spoofing]
    FormatValidation --> CAS[Store in data/processed/xx/hash.ext]
    CAS --> Modality[PDFModalityDetector]
    Modality -->|Scan Fonts, Text Operators, Image XObjects| ModalityClass[Classify DIGITAL / SCANNED / MIXED]
    ModalityClass --> DB[(SQLite Task & Document Repository)]
    DB --> Audit[Emit DOCUMENT_INGESTED Telemetry]
```

---

## 2. Directory Layout & Module Responsibilities

```
src/docagent/document_intelligence/
├── __init__.py                     # Clean package exports
├── config.py                       # IngestionConfig & IngestionLimits loader
├── identification/
│   ├── __init__.py                 # Identification module exports
│   ├── models.py                   # DocumentFormat, DocumentModality, FileIdentificationResult
│   ├── detector.py                 # FileFormatDetector (magic bytes, dimensions, spoofing check)
│   └── modality.py                 # PDFModalityDetector (ISO 32000-1 structural token scanner)
├── ingestion/
│   ├── __init__.py                 # Ingestion module exports
│   ├── models.py                   # Document, DocumentJob, IngestionResult domain models
│   └── service.py                  # DocumentIngestionService (deduplication, hashing, CAS storage)
├── rendering/
│   ├── __init__.py                 # Rendering module exports
│   ├── models.py                   # PageRenderResult domain model
│   └── renderer.py                 # PDFRenderer (page streaming, DPI configuration, permissive rendering)
└── tools/
    ├── __init__.py                 # Governed tool exports
    ├── ingest_tool.py              # IngestDocumentTool (SUBPROCESS_ISOLATED)
    ├── identify_tool.py            # IdentifyFileFormatTool (SUBPROCESS_ISOLATED)
    ├── inspect_pdf_tool.py         # InspectPDFTool (SUBPROCESS_ISOLATED)
    └── render_page_tool.py         # RenderPDFPageTool (SUBPROCESS_ISOLATED)
```

---

## 3. Core Domain Models

### 3.1 Document & Ingestion Models
- [`Document`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/models.py): Immutable record of an ingested document with `document_id`, `sha256`, `original_filename`, `file_format`, `file_size_bytes`, `storage_path`, `page_count`, `modality`, and `created_at`.
- [`DocumentJob`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/ingestion/models.py): Ingestion operational tracking record binding tasks to documents with status, error logging, and duration telemetry.
- [`FileIdentificationResult`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/models.py): Detailed forensic record containing MIME type, detected format, extension mismatch, dimensions (for raster images), and detected modality.

### 3.2 Modality & Structural Models
- [`DocumentModality`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/models.py):
  - `DIGITAL`: Embedded fonts and vector text operators exist; no raster image overlay covering full pages.
  - `SCANNED`: No text operators; pages consist solely of raster image XObjects (`/Subtype /Image`).
  - `MIXED`: Document exhibits both vector text elements and embedded raster images across pages.
- [`PDFStructureInfo`](file:///Users/anurag/Projects/DocAgent/src/docagent/document_intelligence/identification/models.py): Structural report detailing `page_count`, `pdf_version`, `is_encrypted`, `modality`, `fonts_detected`, and `has_images`.

---

## 4. Ingestion & Storage Architecture

### 4.1 Content-Addressed Storage (CAS) & Atomic Write Protocol
Files are placed in a two-character prefix directory structure under `data/processed/` or the configured storage root:
```
data/processed/
└── a3/
    └── a3f5b7...6e2.pdf
```
This guarantees:
1. Directory performance scaling on POSIX filesystems without directory lock bottlenecks.
2. Immediate deduplication: Files with identical SHA-256 hashes share the same underlying storage artifact.
3. Cryptographic tamper detection: Storage path is verified against hash content.
4. **Atomic Write Protocol (`_atomic_store_file`):**
   - Files are copied in 64 KB chunks to an adjacent temporary staging file (`.tmp_{sha256}_{uuid}`).
   - Staging files are flushed and synced to disk via `os.fsync()` before promotion.
   - Staged files are verified for exact byte length and SHA-256 hash match.
   - Atomic replacement into destination CAS path via `os.replace()`, preventing partial or corrupted artifacts during crashes.
   - Unconditional cleanup of staging files in error handling `finally` blocks.
   - Self-healing CAS: If the destination file already exists, its integrity (size and SHA-256) is checked; corrupted or truncated files are unlinked and cleanly rewritten.

### 4.2 Extension Spoofing Detection
`FileFormatDetector` validates magic byte headers regardless of incoming file extension:
- PDF: `%PDF-` at offset 0-1024.
- PNG: `\x89PNG\r\n\x1a\n` at offset 0.
- JPEG: `\xff\xd8\xff` at offset 0.
If an attacker renames `malicious.exe` to `invoice.pdf`, the detector marks `detected_format: "unknown"`, `is_extension_spoofed: True`, and rejects ingestion.

### 4.3 Workspace Containment & Pre-Flight Validation
- Path containment: All source paths, destination directories, and intermediate artifacts are checked against workspace boundaries via `validate_workspace_path` across tools and ingestion service.
- Bounded file reading: Pre-flight file size checks via `os.path.getsize(path)` enforce `max_file_size_bytes` before file contents are read into memory.

### 4.4 Bounded Modality Detection & Decompression Bomb Protection
- `PDFModalityDetector` performs bounded decompression of compressed PDF content streams (`/Filter /FlateDecode`) using `zlib.decompressobj().decompress(stream_data, max_decompressed_bytes + 1)`.
- Decompression is capped at `max_decompressed_stream_bytes` (5 MB per stream) to prevent decompression bomb denial-of-service.
- Single pages containing both vector text operators (`BT`, `ET`, `Tj`, `TJ`) and raster image XObjects (`/Subtype /Image`) are classified as `MIXED`.
- Pages with unsupported filters (e.g. `/LZWDecode`, `/Crypt`) or pages without definitive structural evidence default to `UNKNOWN` with detailed `inspection_notes`, avoiding manufactured false certainty.

---

## 5. Streaming Page Rendering Foundation

`PDFRenderer` enforces constant-memory, streaming page rendering:
- Memory footprint does not scale with total PDF document size ($O(1)$ memory per page).
- Configurable rendering density from 72 DPI (fast thumbnail) to 300 DPI (high-fidelity OCR preparation).
- Licensing compliance ([ADR-0022](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0022-pdf-inspection-and-licensing-strategy.md)): Uses Apache-2.0 `pypdfium2` when available; provides a deterministic binary PPM rendering fallback for isolated unit testing and minimal installs.

---

## 6. Persistence & Repository Schema

The SQLite schema introduces two new tables with foreign key enforcement and WAL mode:
```sql
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    file_format TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    storage_path TEXT NOT NULL,
    page_count INTEGER,
    modality TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_jobs (
    job_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    task_id TEXT,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY(document_id) REFERENCES documents(document_id) ON DELETE CASCADE
);
```

---

## 7. Observability & Security

The ingestion engine emits 8 typed telemetry events defined in [`src/docagent/observability/events.py`](file:///Users/anurag/Projects/DocAgent/src/docagent/observability/events.py):
- `DOCUMENT_INGESTED`: Records `document_id`, `sha256`, `file_format`, `file_size_bytes`, `page_count`, and `modality`.
- `FILE_IDENTIFIED`: Records `file_path`, `detected_format`, `modality`, and `is_extension_spoofed`.
- `PDF_INSPECTED`: Records `pdf_path`, `page_count`, `pdf_version`, `is_encrypted`, and `modality`.
- `PAGE_RENDERED`: Records `document_id`, `page_number`, `dpi`, `output_path`, and `file_size_bytes`.

All payloads adhere strictly to allowlisted metadata redaction, preventing leaks of customer confidential document text into persistent audit logs.
