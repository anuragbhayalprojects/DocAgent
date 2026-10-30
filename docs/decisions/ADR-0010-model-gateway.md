# ADR-0010: Provider-Independent Model Gateway and Local-First Benchmark Protocol

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Relying on specific model names or hardcoded cloud APIs ties the architecture to proprietary platforms and introduces cost/privacy risks.
- **Decision**: Route all model interactions through a provider-independent Model Gateway (`src/docagent/models/`). Agent Core requests capabilities (e.g., `reasoning_general`, `fast_extraction`) rather than specific models. Local runtimes (Ollama, MLX on Apple Silicon) are primary candidates, with model selection subject to empirical benchmarking in future phases.
- **Consequences**:
  - Positive: Complete independence from any single model vendor; zero paid API dependency; local privacy preservation.
  - Negative: Requires maintaining provider adapter interfaces and prompt/structured output normalizers.
