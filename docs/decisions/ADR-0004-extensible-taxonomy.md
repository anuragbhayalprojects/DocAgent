# ADR-0004: Extensible Multi-Label Document Taxonomy

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Real-world corporate filings frequently contain multiple document types (e.g., an Annual Report containing the Director's Report, Financial Statements, Auditor's Report, and CARO Annexure). Hardcoded Python enums prevent runtime extension and multi-labeling.
- **Decision**: Define document taxonomy as externalized configuration in `config/document_taxonomy/taxonomy.yaml`. Support hierarchical (domain, type, subtype), multi-label, and page/segment-level classifications with explicit confidence scores and support for unknown/unclassified documents.
- **Consequences**:
  - Positive: New document categories can be added without modifying code. Segment-level classification handles complex bundled PDFs.
  - Negative: Taxonomy validation must be enforced dynamically at runtime.
