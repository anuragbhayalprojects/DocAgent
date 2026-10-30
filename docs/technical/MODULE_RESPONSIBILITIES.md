# DocAgent Module Responsibilities

This document defines the strict architectural boundaries and responsibilities for each package under `src/docagent/`.

| Module | Primary Responsibility | Architectural Constraints |
|---|---|---|
| `agent_core` | Sole autonomous orchestrator. Interprets intent, decomposes tasks, creates execution plans, selects skills/tools/models, executes the bounded loop, and verifies completion criteria. | Domain-agnostic. Never hardcodes domain document rules. Never bypasses the Permission Broker. |
| `agent_governance` | Identity, purpose, ethos, guardrail evaluation, and autonomy level enforcement. | Enforces policies defined in `config/policies/`. Independent of specific LLM prompts. |
| `knowledge` | Retrieval, indexing, and loading mechanisms for external domain knowledge. | Code only. Contains NO domain knowledge definitions. Reads from `knowledge_base/`. |
| `skills` | Discovery, validation, loading, and runtime execution mechanisms for declarative skills. | Code only. Contains NO skill procedures. Reads from `skills_registry/`. |
| `tools` | Typed tool interfaces, parameter validation, and Permission Broker dispatch. | Sole gateway for tool execution. Disallows arbitrary shell/code execution in initial POC. |
| `memory` | Manages Working, Episodic, and Curated memory stores. | Curated memory requires verified facts. Never automatically ingests raw confidential documents or unverified findings into curated memory. |
| `models` | Provider-independent gateway, capability matching, and runtime adapters (Ollama, MLX). | Agent Core requests capabilities, not vendor-specific models. Handles retries and structured output formatting. |
| `document_intelligence` | Ingestion, hashing, file identification, multi-label classification, segmentation, parsing, CDO construction, and evidence extraction. | Distinguishes file format, document type, and user intent. Supports multi-label and segment-level classifications. |
| `workflows` | Deterministic, repeatable execution pipelines. | Pure functions and fixed sequences. Invoked by Agent Core for fixed-pattern operations. |
| `learning` | Evaluation harness, feedback capture, and reviewed improvement proposals. | Strictly NO autonomous production mutation or self-modification. Human review mandatory. |
| `persistence` | Task state, append-only event logging, checkpoints, and artifact storage. | SQLite WAL mode with single-writer serialization, short transactions, and busy timeouts. |
| `observability` | Structured logging, metrics, traces, resource monitoring, and audit trails. | Strictly NO logging of private chain-of-thought, document text, or secrets. |
| `api` | FastAPI application, session management, REST endpoints, and SSE/WebSocket streaming. | Thin transport layer. Delegates all business and agent operations to internal modules. |
