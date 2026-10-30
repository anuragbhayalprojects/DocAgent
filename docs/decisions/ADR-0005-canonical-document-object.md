# ADR-0005: Canonical Document Object (CDO) v1 Pydantic/JSON & Relational Metadata

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Extracted document content needs a standardized, lossless, versioned data structure capturing text hierarchy, tables, bounding boxes, reading order, and metadata.
- **Decision**: Represent CDO v1 as a structured Pydantic model serialized as versioned JSON for document content, combined with relational index metadata stored in SQLite. Only promote high-value normalized entities to relational tables when justified by query patterns.
- **Consequences**:
  - Positive: Extreme schema flexibility for varying document layouts while maintaining strict Pydantic type validation. Fast SQLite metadata indexing.
  - Negative: Requires serialization/deserialization for large JSON documents.
