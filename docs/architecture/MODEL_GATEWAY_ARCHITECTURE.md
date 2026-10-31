# DocAgent — Model Gateway & Capability Registry Architecture
**Authoritative Architecture Document**  
**Subsystem:** Model Gateway, Capability Registry & Provider Adapters  
**Milestone:** Phase 1C: Model Gateway & Capability Registry  
**Status:** Approved & Implemented  
**Date:** 2026-10-31  

---

## 1. Architectural Purpose & Scope

The **Model Gateway** (`src/docagent/models/`) is DocAgent's provider-independent subsystem for capability-based model execution. 

In accordance with [ADR-0010](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0010-model-gateway.md) and [ADR-0018](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0018-capability-aware-deterministic-model-routing.md), **Agent Core never binds directly to specific models or vendor APIs**. Instead, tasks request abstract capabilities (such as `general_reasoning` or `structured_extraction`), and the Model Gateway deterministically selects, resource-manages, and executes the appropriate local model.

```mermaid
graph TD
    AC[Agent Core / Planning] -->|Request Capability e.g. structured_extraction| MG[Model Gateway]
    MG -->|Query Requirements| CR[Capability Registry]
    MG -->|Query Candidate Models| MR[Model Registry]
    MG -->|Route Request| Router[Model Router]
    Router -->|Select Optimal Model & Provider| MG
    MG -->|Acquire Concurrency Slot| RM[Apple Silicon Resource Manager]
    MG -->|Dispatch Generation| PA[Provider Adapter e.g. Ollama / MLX]
    PA -->|Raw Response| MG
    MG -->|Validate Schema & Parse JSON| SOV[Structured Output Validator]
    SOV -->|Validated Object / Bounded Retry| MG
    MG -->|Record Audit Telemetry| ER[Event Recorder]
    MG -->|Return ModelResponse| AC
```

---

## 2. Directory Layout & Module Responsibilities

```
src/docagent/models/
├── __init__.py                     # Clean package exports
├── capabilities/
│   ├── __init__.py                 # Capability module exports
│   ├── models.py                   # ModelCapability enum, CapabilitySpec, CapabilityRequirements
│   └── registry.py                 # CapabilityRegistry with discovery, validation & query
├── registry/
│   ├── __init__.py                 # Registry module exports
│   ├── models.py                   # ModelMetadata, ResourceRequirements, ModelStatus, ModelExecutionLimits
│   └── registry.py                 # ModelRegistry (YAML loader, validation, registration, filtering)
├── gateway/
│   ├── __init__.py                 # Gateway module exports
│   ├── models.py                   # ModelRequest, ModelResponse, TokenUsage, RoutingDecision
│   ├── exceptions.py               # Normalized exception hierarchy
│   ├── router.py                   # Deterministic capability-aware router with fallback
│   ├── structured.py               # Structured output extraction, Pydantic validation & repair
│   ├── resource_manager.py         # Apple Silicon concurrency, timeout & resource management
│   └── gateway.py                  # ModelGateway central interface orchestrating routing, execution & telemetry
└── providers/
    ├── __init__.py                 # Provider module exports
    ├── base.py                     # BaseProviderAdapter abstract interface & ProviderHealth
    ├── ollama.py                   # Ollama local HTTP provider adapter
    ├── mlx.py                      # Apple Silicon MLX provider adapter (presence check & Metal hook)
    └── mock.py                     # In-memory mock adapter for deterministic unit testing
```

---

## 3. Capability Registry & Specification

Capabilities are independently defined, extensible, and decoupled from model implementations:

### Authoritative Capability Categories
1. `GENERAL_REASONING` (`general_reasoning` / `reasoning_general`): Multi-step planning, synthesis, and logical deduction.
2. `CLASSIFICATION` (`classification`): Document taxonomy classification and document routing.
3. `SUMMARISATION` (`summarisation`): Executive summaries and section condensation.
4. `STRUCTURED_EXTRACTION` (`structured_extraction` / `fast_extraction`): Schema-constrained entity, table, and financial extraction.
5. `QUESTION_ANSWERING` (`question_answering`): Evidence-grounded QA over extracted document chunks.
6. `TEXT_GENERATION` (`text_generation`): Narrative report drafting and text synthesis.
7. `CODE_GENERATION` (`code_generation`): Python script and data transformation code generation.
8. `VISION` (`vision` / `vision_layout`): Multimodal page inspection and visual layout understanding.
9. `EMBEDDINGS` (`embeddings`): Dense semantic vector representations.

### Requirements Satisfaction Matching
[`CapabilityRegistry.satisfies_requirements()`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/capabilities/registry.py#L48) evaluates whether a candidate model satisfies:
- $\text{model.context\_window\_tokens} \ge \text{requirements.min\_context\_window}$
- $\text{requirements.requires\_structured\_output} \implies \text{model.supports\_structured\_output}$
- $\text{requirements.requires\_vision} \implies \text{model.supports\_vision}$

---

## 4. Model Registry & Metadata

Model configurations are maintained externally in [`config/models/registry.yaml`](file:///Users/anurag/Projects/DocAgent/config/models/registry.yaml). No model identifiers, parameters, or provider URLs are hardcoded in application code.

### Model Metadata Attributes
- `model_id: str`: Unique identifier (e.g. `qwen2.5:7b-instruct-q4_K_M`).
- `provider: str`: Provider name (e.g. `ollama`, `mlx`).
- `model_version: str`: Quantization or release tag.
- `is_local: bool`: True for local on-device inference.
- `capabilities: list[ModelCapability]`: Supported capability categories.
- `context_window_tokens: int`: Maximum context window (e.g. 8192).
- `supports_structured_output: bool`: Declares JSON schema mode support.
- `supports_vision: bool`: Declares multimodal image support.
- `resource_requirements: ResourceRequirements`: Estimated VRAM (`estimated_vram_mb`) and host RAM.
- `status: ModelStatus`: `AVAILABLE`, `UNAVAILABLE`, `DEGRADED`, `UNKNOWN`.
- `execution_limits: ModelExecutionLimits`: Concurrency bound, timeout, and max tokens.
- `priority_rank: int`: Tie-breaking priority order.

---

## 5. Provider Adapters

### A. Ollama Local Provider Adapter ([`OllamaProviderAdapter`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/ollama.py))
- Communicates with local Ollama daemon (default: `http://127.0.0.1:11434`) via Python standard library `urllib.request`. Zero external HTTP client dependencies.
- Health check queries `/api/tags` to verify daemon readiness and enumerate local models.
- Generation queries `/api/chat` with JSON schema enforcement (`format: schema_dict`).
- Normalizes HTTP errors into standardized DocAgent exceptions:
  - Connection refused $\to$ `ProviderConnectionError`
  - HTTP 404 $\to$ `ModelNotFoundError`
  - Deadline exceeded $\to$ `ModelTimeoutError`

### B. Apple Silicon MLX Assessment ([`MLXProviderAdapter`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/providers/mlx.py))
- **Architecture Assessment:** Apple Silicon (M-series) unified memory allows zero-copy Metal GPU inference.
- **Dependency Isolation:** `mlx-lm` requires Metal-compiled binary extensions. To prevent build failures on non-Darwin platforms or lean test environments, `MLXProviderAdapter` checks runtime availability dynamically (`is_available()` returns False gracefully if `mlx-lm` is uninstalled).
- Supports mock injection for deterministic testing without external dependencies.
- Zero mandatory cloud dependencies or paid APIs.

---

## 6. Deterministic Routing Engine & Fallback Logic

[`ModelRouter`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/router.py) evaluates candidate models deterministically:

1. **Resolve Capability:** Map string or enum to canonical `ModelCapability`.
2. **Filter Candidates:** Query `ModelRegistry` for models supporting the capability.
3. **Caller Preferences:** Prioritize `preferred_model` / `preferred_provider` if requested.
4. **Capability Priorities:** Follow capability's configured `preferred_models` list.
5. **Requirement Satisfaction:** Verify context window, structured output, and vision flags.
6. **Provider Health & Status:** Verify provider adapter registration, adapter health, and model status $\ne \text{UNAVAILABLE}$.
7. **Fallback Detection:** If the primary configured model is unavailable, the router automatically selects the next healthy candidate and records an explainable `RoutingDecision(fallback_occurred=True, fallback_reason=...)`.

---

## 7. Structured Output Parsing, Validation & Bounded Repair

Per [ADR-0019](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0019-structured-output-validation-and-schema-repair.md), model outputs are never trusted without validation.

[`StructuredOutputValidator`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/structured.py):
1. **JSON Extraction:** Strips markdown code fences (````json ... ````), conversational prefixes, and scans outer brackets (`{...}`).
2. **Pydantic Validation:** Strictly parses JSON into the requested `BaseModel` schema.
3. **Error Classification:** Distinguishes between JSON decode syntax errors and schema attribute violations.
4. **Bounded Schema Repair Loop:** If validation fails, `ModelGateway` can trigger up to `max_retries` attempts, passing detailed schema validation feedback to the model for self-correction.

---

## 8. Apple Silicon Resource Management

Target environment: **Apple Silicon MacBook Air M5 with 16GB unified memory**.

[`ResourceManager`](file:///Users/anurag/Projects/DocAgent/src/docagent/models/gateway/resource_manager.py):
- **Concurrency Bounding:** Uses `BoundedSemaphore(max_concurrent_requests=2)` to prevent concurrent large model inferences from exhausting unified RAM and triggering swap.
- **Memory Feasibility Check:** Verifies estimated VRAM $\le 12288\text{ MB}$ safety budget before granting execution slot. Rejects exceeding requests with `ResourceExhaustionError`.
- **Health Cache with TTL:** Caches provider connectivity with a 15-second TTL to avoid hammering endpoints on high-frequency calls.

---

## 9. Observability & Telemetry

Integrates with [`EventRecorder`](file:///Users/anurag/Projects/DocAgent/src/docagent/observability/events.py), emitting 7 structured audit events:
1. `MODEL_REQUEST_INITIATED` (`ModelRequestInitiatedPayload`)
2. `MODEL_SELECTED` (`ModelSelectedPayload`)
3. `PROVIDER_INVOCATION_STARTED` (`ProviderInvocationPayload`)
4. `PROVIDER_INVOCATION_COMPLETED` (`ProviderInvocationPayload`)
5. `RESPONSE_VALIDATION_COMPLETED` (`ResponseValidationPayload`)
6. `MODEL_RETRY_TRIGGERED` (`ModelRetryTriggeredPayload`)
7. `MODEL_EXECUTION_FAILED` (`ModelExecutionFailedPayload`)

**Confidentiality Protection:** No document contents, prompt bodies, or sensitive credentials are saved in SQLite event tables. Latency, token counts, model IDs, and error codes are captured.

---

## 10. Architectural Inversion & Decoupling

The implementation preserves complete architectural decoupling:
- **`models` module:** Zero imports from `agent_core` or `persistence`.
- **`agent_core`:** Interacts with models strictly via the abstract `ModelGateway` contract. Agent core never imports concrete provider adapters (e.g. `OllamaProviderAdapter`, `MLXProviderAdapter`).
- **Enforced via AST:** Verified by automated AST boundary tests in [`tests/unit/test_architecture_boundaries.py`](file:///Users/anurag/Projects/DocAgent/tests/unit/test_architecture_boundaries.py).
