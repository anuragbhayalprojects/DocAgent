# ADR-0013: Separation of Source Grounding from Factual Correctness

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Document processing systems frequently confuse having a source citation with the assertion being factually correct. Source documents themselves may contain typographical errors, misleading claims, or conflicting disclosures.
- **Decision**: Architecturally decouple source grounding (attaching page, coordinate, and passage metadata) from validation (mathematical, semantic, cross-document, and human verification). All generated outputs must classify results using explicit status tags: `EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, or `UNVERIFIED`.
- **Consequences**:
  - Positive: High auditability, explicit confidence modeling, and honest identification of discrepancies.
  - Negative: Requires richer metadata structures and validation pipelines.
