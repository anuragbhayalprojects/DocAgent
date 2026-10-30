# DocAgent Frontend

This directory contains the DocAgent user interface components.

## Architecture

The frontend is a React + TypeScript single-page application communicating with the DocAgent FastAPI backend via REST and streaming SSE/WebSocket interfaces.

## Subdirectories and Target Milestones

- `agent_workspace/`: Primary workspace for conversational task entry, document uploads, real-time plan inspection, execution status, and verified evidence deliverables (Target: Phase 1 minimal foundation, completed in Phase 6).
- `document_review/`: Specialized two-pane document review interface (original document with bounding boxes on the left, extracted canonical data, findings, and evidence references on the right) (Target: Phase 6).
- `configuration_studio/`: Administrative and policy configuration editor for domain taxonomy, skill schemas, model preferences, and constitutional guardrails (Target: Phase 6).

*Note: Per Phase 0 scope boundaries, full frontend implementation commences in Phase 1 (minimal UI) and Phase 6 (full document review).*
