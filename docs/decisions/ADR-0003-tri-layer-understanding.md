# ADR-0003: Tri-Layer Document Understanding Separation

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Document processing systems frequently conflate technical file format (e.g., PDF), business document type (e.g., Annual Report), and user intent (e.g., Extract KAMs).
- **Decision**: Strictly distinguish three layers of understanding:
  1. *File Identification*: Technical format, mime-type, checksum, digital/scanned/mixed modality.
  2. *Document Understanding & Classification*: Semantic business domain, type, subtype, page/segment boundaries.
  3. *User Intent*: The user's explicit objective, desired deliverables, and constraints.
- **Consequences**:
  - Positive: Allows one file to contain multiple document types, enables page/segment classification, and decouples file parsing from user task planning.
  - Negative: Requires multiple initial inspection steps before execution planning.
