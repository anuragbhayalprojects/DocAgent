# ADR-0012: Prohibition of Arbitrary Shell and Dynamic Code Execution in Initial POC

- **Status**: Approved
- **Date**: 2026-10-30
- **Context**: Enabling arbitrary shell tool execution (e.g., `bash -c ...`) or dynamic python `eval()` gives agents unchecked power that creates severe security risks, including prompt injection exploits.
- **Decision**: Strictly prohibit arbitrary shell, terminal, or unconstrained dynamic code execution tools in the initial DocAgent POC. All calculations, parsing, and analytical tasks must execute through typed, registered, deterministic tools with validated parameters.
- **Consequences**:
  - Positive: Eliminates command injection attack surfaces; ensures sandbox containment and predictable execution.
  - Negative: New operations require registering explicit typed tools rather than ad-hoc scripts.
