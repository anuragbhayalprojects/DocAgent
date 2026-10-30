# ADR-0008: Hybrid Execution (Bounded Loop & Deterministic Workflows)

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Relying purely on an autonomous LLM loop for routine, repeatable calculations leads to non-deterministic errors, high token cost, and unpredictable runtimes.
- **Decision**: Adopt a hybrid execution model:
  1. *Bounded Autonomous Agent Loop*: Used for intent interpretation, high-level planning, dynamic tool selection, failure evaluation, and replanning.
  2. *Deterministic Workflows & Functions*: Used for repetitive pipelines, ratio calculations, table normalizations, and cross-checks.
- **Consequences**:
  - Positive: Guarantees 100% mathematical reproducibility, lowers token usage, and increases execution speed.
  - Negative: Requires maintaining both declarative skill definitions and workflow code.
