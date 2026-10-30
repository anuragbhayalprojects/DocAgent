# ADR-0007: Permission Broker as Sole Tool Execution Path

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Autonomous agents executing tools pose security, integrity, and privacy risks if tools can be invoked directly without governance checks.
- **Decision**: All tool executions in DocAgent must pass through the Permission Broker (`src/docagent/tools/` & `src/docagent/agent_governance/`). No subsystem or LLM invocation may invoke a tool directly. The Permission Broker enforces autonomy levels (Level 1 autonomous read/calculate, Level 2 sandboxed workspace write, Level 3 human approval required).
- **Consequences**:
  - Positive: Guarantees auditability, enforces security constraints deterministically outside of LLM prompts, and blocks unauthorized actions.
  - Negative: Minor call overhead on each tool dispatch.
