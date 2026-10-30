# ADR-0011: Digital PDF First with Scanned/Mixed Native Architecture

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Real-world documents arrive as digital PDFs, scanned image PDFs, or mixed documents. Scanned OCR and layout parsing require heavier models and more memory.
- **Decision**: Target digital PDFs first for initial MVP functionality (using fast deterministic parsing via PyMuPDF), while designing the document intelligence pipeline, CDO, and classification schemas from day one to natively accommodate scanned pages, OCR bounding boxes, and mixed documents. Heavy OCR/layout models are deferred to Phase 5.
- **Consequences**:
  - Positive: Rapid initial milestone delivery without bloat; clean architectural interfaces ready for OCR drop-in.
  - Negative: Scanned-only documents are unsupported for full extraction until Phase 5.
