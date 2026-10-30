# DocAgent Directory to Milestone Implementation Mapping

This document maps repository directories to their implementation milestones, ensuring strict scope discipline across the development lifecycle.

| Directory | Phase Introduced / Initialized | Active Implementation Milestone | Primary Milestone Scope |
|---|---|---|---|
| `docs/` | Phase 0 | Phase 0 & Continuous | Architecture, ADRs, standards, blueprints, and milestone reports. |
| `config/` | Phase 0 | Phase 0 (Baseline Schemas) | Operational configs, Constitution, taxonomy, and registry baselines. |
| `src/docagent/agent_core/` | Phase 0 (Skeleton) | Phase 1 | Bounded execution loop, planning, task management, replanning. |
| `src/docagent/agent_governance/`| Phase 0 (Skeleton) | Phase 2 | Policy evaluation engine, constitutional guardrails, permission checks. |
| `src/docagent/models/` | Phase 0 (Skeleton) | Phase 1 | Model gateway, capability routing, local provider adapters. |
| `src/docagent/tools/` | Phase 0 (Skeleton) | Phase 1 | Typed tool registry and Permission Broker. |
| `src/docagent/persistence/` | Phase 0 (Skeleton) | Phase 1 | SQLite WAL persistence, task state, event log, checkpoints. |
| `src/docagent/api/` | Phase 0 (Skeleton) | Phase 1 | Minimal FastAPI backend and streaming progress endpoints. |
| `frontend/agent_workspace/` | Phase 0 (Scaffold) | Phase 1 (Minimal) / Phase 6 | Conversational entry, document upload, execution monitoring. |
| `src/docagent/knowledge/` & `knowledge_base/` | Phase 0 (Skeleton) | Phase 2 | Progressive knowledge indexing, retrieval, and conflict handling. |
| `src/docagent/skills/` & `skills_registry/` | Phase 0 (Skeleton) | Phase 2 | Skill loader, validator, and runtime executor. |
| `src/docagent/memory/` | Phase 0 (Skeleton) | Phase 2 | Working, episodic, and curated memory stores. |
| `src/docagent/document_intelligence/` | Phase 0 (Skeleton) | Phase 3 (Digital PDF) & Phase 5 (Scanned/OCR) | Ingestion, classification, parsing, CDO, and evidence extraction. |
| `src/docagent/workflows/` | Phase 0 (Skeleton) | Phase 4 | Deterministic workflows for composite annual report + audit review. |
| `skills_registry/financial_analysis/` | Phase 0 (Template) | Phase 4 | Composite `annual-report-audit-analysis` MVP skill. |
| `frontend/document_review/` | Phase 0 (Scaffold) | Phase 6 | Two-pane document review with synchronized evidence navigation. |
| `frontend/configuration_studio/` | Phase 0 (Scaffold) | Phase 6 | Administrative configuration and policy studio. |
| `src/docagent/learning/` | Phase 0 (Skeleton) | Phase 7 | Evaluation harness, feedback capture, and reviewed improvements. |
| `data/` | Phase 0 (Git-ignored) | Continuous (Runtime) | Local runtime storage for databases, artifacts, cache, and uploads. |
