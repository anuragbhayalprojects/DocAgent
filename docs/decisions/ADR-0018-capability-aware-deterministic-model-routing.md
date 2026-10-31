# ADR-0018: Capability-Aware Deterministic Model Routing and Apple Silicon Concurrency Control

- **Status**: Approved
- **Date**: 2026-10-31
- **Context**: In multi-model document intelligence systems, binding tasks directly to hardcoded model names creates tight coupling to specific providers and prevents transparent switching between local runtimes (e.g. Ollama vs. MLX) or models of different sizes (e.g. 3B fast extraction vs. 7B reasoning). Furthermore, running on local hardware like Apple Silicon M5 with unified memory requires strict concurrency bounding to prevent RAM exhaustion and GPU thrashing.
- **Decision**: 
  1. Route all model requests through an abstract `ModelRouter` based on requested `ModelCapability` (e.g. `general_reasoning`, `structured_extraction`, `classification`) rather than concrete model IDs.
  2. Implement deterministic multi-stage candidate evaluation: capability match -> requirement satisfaction (context window, schema mode, vision) -> configured priority rank -> live provider health.
  3. Bound concurrent local model executions using a `ResourceManager` semaphore (default max 2 concurrent requests) and check memory feasibility before dispatch.
  4. Record explainable `RoutingDecision` telemetry capturing candidate alternatives and fallback reasons without leaking prompt text or chain-of-thought.
- **Consequences**:
  - Positive: Complete vendor and model independence; transparent fallback when a provider is offline; zero Apple Silicon memory thrashing; fully observable routing decisions.
  - Negative: Requires maintaining capability specifications and provider health caching.
