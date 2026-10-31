# ADR-0021: Isolated Subprocess Execution Runner with Process-Group Hard-Kill Enforcement

## Context
ADR-0017 established the mandatory architectural requirement that uncooperative, heavy, or untrusted document processing operations must not execute directly in the main agent process. Native C-extensions (PDF parsers, OCR libraries, image processors) can segfault, consume unbounded memory, leak file handles, or enter uncooperative infinite loops that cannot be terminated via Python thread interrupts.

## Decision
We implement `SubprocessRunner` and the `SUBPROCESS_ISOLATED` execution model in `src/docagent/tools/isolation/`:

1. **Dedicated OS Process Groups:**
   - Every isolated execution is spawned with `start_new_session=True` (POSIX `setsid()`).
   - Signals are delivered to the entire process group (`os.killpg(pgid, signal)`) ensuring child processes spawned by tools or C libraries are also terminated.

2. **Dual-Phase Escalation Termination:**
   - When a step timeout or cancellation is triggered:
     - Phase 1: Deliver `SIGTERM` to the process group and grant a grace period (default 2.0 seconds).
     - Phase 2: If the process group has not terminated within the grace period, deliver `SIGKILL` (`kill -9`) for unconditional termination.
     - Zombie processes are reaped via `proc.wait()`.

3. **Buffer Deadlock Prevention & Output Bounds:**
   - Standard OS pipes have a 64 KB buffer capacity. Polling `proc.poll()` without reading pipe streams causes child processes producing verbose output to deadlock indefinitely.
   - `SubprocessRunner` utilizes non-blocking `proc.communicate(timeout=...)` intervals to continuously drain standard output and standard error.
   - Maximum output payload is capped at 5 MB (`max_output_bytes`) to protect the agent orchestrator against memory exhaustion attacks.

4. **Temporary Directory Lifecycle Isolation:**
   - Each isolated run is assigned an isolated ephemeral directory (`data/temporary/iso_<uuid>`).
   - The worker's `TMPDIR`, `TEMP`, and `TMP` environment variables are redirected to this directory.
   - A mandatory `finally` block purges the isolated directory regardless of execution outcome (success, timeout, crash, cancellation).

5. **Tool Execution Engine Integration:**
   - The `ToolExecutionEngine` inspects tool execution mode. Tools marked `SUBPROCESS_ISOLATED` (mandatory for all `document_tools` per release gate 1B-L03) are routed through `SubprocessRunner` and the standalone `worker.py` CLI runner.

## Consequences
- **Positive:** Agent Core process is completely insulated from segmentation faults, native memory leaks, and CPU locks in document processing dependencies.
- **Positive:** Hard deadlines are reliably enforced at the OS process level.
- **Negative:** Introduces process spawning overhead (~50-100ms per invocation) and JSON IPC serialization overhead, which is negligible compared to multi-second PDF and OCR workloads.
