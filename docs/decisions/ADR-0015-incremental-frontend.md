# ADR-0015: Incremental Frontend with Deferred Two-Pane Review

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Developing a full-fledged two-pane interactive document review UI with PDF viewer, bounding-box overlays, synchronized scrolling, and configuration studios early in the project would distract from establishing core agent reliability, CDO representation, and deterministic calculations.
- **Decision**: Develop the frontend incrementally:
  - Phase 1: Minimal usable UI (task entry, upload, live progress streaming, output display, task history).
  - Phase 6: Advanced two-pane document review (left pane: original PDF with bounding boxes; right pane: extracted tables, findings, and evidence references) and Configuration Studio.
- **Consequences**:
  - Positive: Keeps frontend delivery paced with backend capabilities; allows rapid validation of the autonomous core.
  - Negative: Advanced interactive document verification is delayed to later phases.
