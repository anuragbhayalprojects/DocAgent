# ADR-0017: Subprocess Isolation and Hard-Kill Execution for Step Timeouts

## Context
In DocAgent, tasks are broken down into discrete `PlanStep` units executed via the `StepExecutor` interface. While `RuntimeLimits` defines a `step_timeout_seconds` constraint (defaulting to 60s), the current Phase 1A runtime executes pure deterministic in-process Python functions without step-level preemption.

In Python, thread-based timeouts (e.g. `concurrent.futures.ThreadPoolExecutor` with `Future.result(timeout=...)`) cannot kill or forcibly terminate a running thread if the underlying operation enters an uncooperative CPU loop, blocks on non-interruptible C extensions (e.g. OCR libraries, native PDF parsers like PyMuPDF/pdfium), or hangs on external processes. Relying on thread timeouts provides an illusion of safety while leaving zombie threads consuming memory, CPU, and holding file locks.

## Decision
1. **Deferral in Phase 1A:** We do not implement a faux thread-timeout in Phase 1A, nor do we prematurely introduce complex multi-process management for the pure deterministic test operations.
2. **Mandatory Phase 1B Gate:** Before the first real document intelligence tool (e.g. PDF parser, OCR engine, or external script) is connected in Phase 1B, an isolated **Subprocess Execution Adapter** (`SubprocessStepExecutor`) must be implemented as a mandatory prerequisite.
3. **Execution Semantics:**
   - Every potentially uncooperative or blocking tool execution will run in an isolated OS child process.
   - The runtime will enforce deadlines using OS process monitors (or `subprocess.Popen.communicate(timeout=...)`).
   - If `step_timeout_seconds` is breached, the parent process will send `SIGTERM`, followed by `SIGKILL` (hard kill) if the child process does not exit within a grace period (e.g. 5 seconds).
   - Any temporary files, file locks, or allocated memory of the child process will be reaped.
   - The step will transition to `FAILED` with error code `STEP_TIMEOUT`.

## Consequences
- **Positive:** Guarantees genuine, unbypassable timeout enforcement without thread leaks or hung processes.
- **Positive:** Protects the agent core runtime from segmentation faults or memory corruption in third-party C/Rust document parsing libraries.
- **Negative:** Introduces inter-process communication (IPC) serialization overhead for step inputs and outputs, which is acceptable given document processing runtimes.
