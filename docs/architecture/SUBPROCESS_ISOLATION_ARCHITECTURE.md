# DocAgent — Subprocess Isolation Execution Architecture
**Authoritative Architecture Document**  
**Subsystem:** Tool Isolation & Subprocess Execution Runner  
**Milestones:** Phase 1B (Governance & Tool Foundation) & Phase 2A (Document Ingestion & Isolation)  
**Status:** Approved & Implemented  
**Date:** 2026-10-31  

---

## 1. Architectural Purpose & Scope

The **Subprocess Isolation Framework** (`src/docagent/tools/isolation/`) provides hard OS-level preemption, memory isolation, and deadline enforcement for DocAgent.

In accordance with [ADR-0017](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0017-subprocess-step-timeout-enforcement.md) and [ADR-0021](file:///Users/anurag/Projects/DocAgent/docs/decisions/ADR-0021-isolated-subprocess-execution-runner.md):
- Heavy, uncooperative, or third-party native C-extensions (such as PDF parsers, image renderers, and OCR engines) must **never execute directly within the Agent Core runtime process**.
- Thread-based timeouts in Python cannot preempt non-cooperative loops or blocking C calls.
- Every isolated tool must execute in a dedicated **POSIX Process Group**, allowing hard termination via `SIGKILL` without leaking zombie processes, memory, or file handles.

```mermaid
sequenceDiagram
    participant AC as Agent Core / GovernedStepExecutor
    participant TEE as ToolExecutionEngine
    participant SR as SubprocessRunner
    participant OS as OS Process Group
    participant W as Worker (worker.py)
    participant T as Document Tool Class

    AC->>TEE: execute_tool(tool_id, parameters)
    TEE->>TEE: Check ToolMetadata.execution_mode
    Note over TEE: Detected SUBPROCESS_ISOLATED
    TEE->>SR: run(SubprocessExecutionRequest)
    SR->>OS: subprocess.Popen(..., start_new_session=True)
    OS->>W: python -m docagent.tools.isolation.worker
    W->>T: Instantiate Tool & execute(input)
    T-->>W: ToolOutput
    W-->>OS: Output JSON on stdout
    alt Normal Completion
        SR->>OS: proc.communicate() [Drain buffers]
        OS-->>SR: (stdout, stderr, exit_code 0)
        SR->>SR: Parse ToolOutput JSON & purge tempdir
        SR-->>TEE: SubprocessExecutionResult
        TEE-->>AC: GovernedStepResult
    else Timeout or Cancellation Triggered
        SR->>OS: os.killpg(pgid, SIGTERM)
        Note over SR,OS: Await grace period (2.0s)
        opt If still running
            SR->>OS: os.killpg(pgid, SIGKILL)
        end
        SR->>SR: Purge ephemeral tempdir
        SR-->>TEE: Result(timed_out=True / cancelled=True)
        TEE-->>AC: Error STEP_TIMEOUT
    end
```

---

## 2. Directory Layout & Module Responsibilities

```
src/docagent/tools/isolation/
├── __init__.py                 # Isolation module exports
├── models.py                   # SubprocessExecutionRequest & SubprocessExecutionResult
├── cancellation.py             # Thread-safe CancellationToken
├── runner.py                   # SubprocessRunner (process group spawning, monitoring, hard kill)
└── worker.py                   # Standalone CLI entrypoint for child processes
```

---

## 3. Core Mechanisms

### 3.1 POSIX Process Groups
Child processes are spawned with `start_new_session=True` (POSIX `setsid()`). This creates a new session and detached process group where `pgid == pid`. If the tool spawns worker threads, helper processes, or native subprocesses, all child processes inherit this process group ID, guaranteeing that termination signals affect the complete process tree.

### 3.2 Dual-Phase Hard Kill Escalation
Termination is strictly enforced via a two-stage escalation:
1. **Phase 1 (`SIGTERM`):**
   ```python
   os.killpg(pgid, signal.SIGTERM)
   ```
   Allows cooperative child processes to release locks and close database connections.
2. **Phase 2 (`SIGKILL` Hard Kill):**
   If the process group does not terminate within the configurable grace period (default 2.0 seconds), the parent process delivers `SIGKILL`:
   ```python
   os.killpg(pgid, signal.SIGKILL)
   ```
   `SIGKILL` cannot be caught, ignored, or blocked by the child process, guaranteeing preemption even during hard infinite loops in C-extensions.

### 3.3 Pipe Deadlock Prevention & Bounded Output Streaming
Operating system pipes typically provide a 64 KB buffer. If a worker process outputs $>64\text{ KB}$ of text or logging, the child blocks on write while waiting for buffer clearance. If the parent waits passively using `proc.poll()`, both processes deadlock.

`SubprocessRunner` utilizes asynchronous I/O multiplexing via Python's standard `selectors.DefaultSelector` over non-blocking pipes (`proc.stdout` and `proc.stderr`):
- Non-blocking reads in 64 KB chunks allow concurrent draining of stdout and stderr while monitoring process exit, cancellation signals, and step deadlines.
- Memory protection: Output accumulation in memory is capped strictly at `max_output_bytes` (5 MB).
- Deadlock prevention under flooding: Once the memory limit is reached, `SubprocessRunner` continues actively draining and discarding subsequent bytes from the pipe buffers until the child exits or is terminated, preventing pipe buffer deadlock without unbounded memory allocation.

### 3.4 Ephemeral Workspace Isolation & Path Containment
Each execution is allocated a distinct ephemeral directory:
```
data/temporary/iso_<uuid>/
```
Child process environment variables (`TMPDIR`, `TEMP`, `TMP`) are pointed to this directory. The parent runner unconditionally purges this directory in a `finally` block, ensuring no leftover temporary artifacts persist.

Furthermore, workspace containment is enforced across process boundaries:
1. The execution engine identifies all path arguments (input and output) and passes authorized path roots to the child process via `DOCAGENT_ALLOWED_INPUT_ROOTS` and `DOCAGENT_ALLOWED_OUTPUT_ROOTS`.
2. The isolated worker CLI (`worker.py`) executes `validate_workspace_path` on all path parameters before dispatching to the tool implementation.
3. Path traversal attacks or unauthorized output paths trigger immediate termination with `StepExecutionError`.

---

## 4. Governance & Policy Integration

Per release gate **1B-L03**, the `ToolRegistry` strictly enforces execution modes:
- All tools categorized under `category: document_tools` in [`config/tools/registry.yaml`](file:///Users/anurag/Projects/DocAgent/config/tools/registry.yaml) must declare `execution_mode: SUBPROCESS_ISOLATED`.
- If a document processing tool attempts registration without `SUBPROCESS_ISOLATED`, `ToolRegistry.register()` raises a `ValueError`.
- The `GovernedStepExecutor` and `PermissionBroker` inspect this mode prior to authorization, ensuring isolated dispatch without bypass.
