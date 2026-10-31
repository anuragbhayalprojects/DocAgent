"""Subprocess Isolation Runner enforcing ADR-0017 Hard-Kill Execution Controls."""

import contextlib
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.tools.isolation.cancellation import CancellationToken
from docagent.tools.isolation.models import (
    SubprocessExecutionRequest,
    SubprocessExecutionResult,
)

logger = logging.getLogger(__name__)


class SubprocessRunner:
    """Executes commands in isolated OS subprocesses with process-group termination."""

    def __init__(self, base_temp_dir: Path | None = None) -> None:
        self.base_temp_dir = base_temp_dir or Path("data/temporary")

    def run(
        self,
        request: SubprocessExecutionRequest,
        cancellation_token: CancellationToken | None = None,
    ) -> SubprocessExecutionResult:
        """Execute command in a dedicated, isolated OS process group."""
        if not request.command or not isinstance(request.command, list):
            raise ValueError("Command must be a non-empty list of string arguments")

        # Validate input/output paths if specified
        for in_path in request.allowed_input_paths:
            if not validate_workspace_path(in_path):
                raise PermissionError(f"Input path '{in_path}' violates workspace boundaries")
        for out_path in request.allowed_output_paths:
            if not validate_workspace_path(out_path):
                raise PermissionError(f"Output path '{out_path}' violates workspace boundaries")

        # Ensure base temp dir exists
        self.base_temp_dir.mkdir(parents=True, exist_ok=True)

        isolated_tmpdir: Path | None = None
        if request.isolate_tmpdir:
            isolated_tmpdir = Path(
                tempfile.mkdtemp(prefix=f"subproc_{uuid.uuid4().hex[:8]}_", dir=self.base_temp_dir)
            )

        # Prepare sanitized environment
        env = os.environ.copy()
        if isolated_tmpdir:
            env["TMPDIR"] = str(isolated_tmpdir.resolve())
            env["TEMP"] = str(isolated_tmpdir.resolve())
            env["TMP"] = str(isolated_tmpdir.resolve())
        env.update(request.env_vars)

        # Ensure PYTHONPATH includes project root and src
        project_root = Path.cwd().resolve()
        existing_pythonpath = env.get("PYTHONPATH", "")
        pythonpath_entries = [
            str(project_root / "src"),
            str(project_root),
            str(project_root / "tests"),
            str(project_root / "tests" / "unit"),
        ]
        if existing_pythonpath:
            pythonpath_entries.append(existing_pythonpath)
        env["PYTHONPATH"] = ":".join(pythonpath_entries)

        working_dir = request.working_dir or (isolated_tmpdir or project_root)

        start_time = time.perf_counter()
        deadline = start_time + request.timeout_seconds
        proc: subprocess.Popen[bytes] | None = None
        timed_out = False
        cancelled = False
        term_signal: int | None = None
        stdout_bytes = b""
        stderr_bytes = b""
        truncated = False

        try:
            # start_new_session=True creates a new POSIX process group on macOS/Linux.
            # This ensures os.killpg can terminate the process and all its children.
            proc = subprocess.Popen(
                request.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(working_dir),
                env=env,
                shell=False,
                start_new_session=True,
            )

            # Execution monitoring loop using communicate(timeout=...) to prevent pipe deadlocks
            poll_interval = 0.05
            while True:
                now = time.perf_counter()
                remaining = max(0.01, deadline - now)
                step_timeout = min(poll_interval, remaining)

                # Check external cancellation
                if cancellation_token and cancellation_token.is_cancelled:
                    cancelled = True
                    term_signal = self._terminate_process_group(proc, grace_period_sec=0.5)
                    try:
                        raw_out, raw_err = proc.communicate(timeout=1.0)
                        stdout_bytes = raw_out or b""
                        stderr_bytes = raw_err or b""
                    except Exception:
                        pass
                    break

                # Check timeout deadline
                if now >= deadline:
                    timed_out = True
                    term_signal = self._terminate_process_group(proc, grace_period_sec=0.5)
                    try:
                        raw_out, raw_err = proc.communicate(timeout=1.0)
                        stdout_bytes = raw_out or b""
                        stderr_bytes = raw_err or b""
                    except Exception:
                        pass
                    break

                try:
                    raw_out, raw_err = proc.communicate(timeout=step_timeout)
                    stdout_bytes = raw_out or b""
                    stderr_bytes = raw_err or b""
                    break
                except subprocess.TimeoutExpired:
                    continue

            # Enforce max output bytes
            if len(stdout_bytes) > request.max_output_bytes:
                stdout_bytes = stdout_bytes[: request.max_output_bytes]
                truncated = True
            if len(stderr_bytes) > request.max_output_bytes:
                stderr_bytes = stderr_bytes[: request.max_output_bytes]
                truncated = True

            duration_ms = (time.perf_counter() - start_time) * 1000.0
            exit_code = proc.poll()

            return SubprocessExecutionResult(
                exit_code=exit_code,
                stdout=stdout_bytes.decode("utf-8", errors="replace"),
                stderr=stderr_bytes.decode("utf-8", errors="replace"),
                timed_out=timed_out,
                cancelled=cancelled,
                duration_ms=duration_ms,
                isolated_tmpdir=str(isolated_tmpdir) if isolated_tmpdir else None,
                termination_signal=term_signal,
                truncated=truncated,
            )

        finally:
            # Ensure process is unconditionally reaped
            if proc and proc.poll() is None:
                self._force_kill_process_group(proc)

            # Clean up isolated temporary directory
            if isolated_tmpdir and isolated_tmpdir.exists():
                shutil.rmtree(isolated_tmpdir, ignore_errors=True)

    def _terminate_process_group(
        self, proc: subprocess.Popen[bytes], grace_period_sec: float = 0.5
    ) -> int:
        """Send SIGTERM to process group, waiting grace period before escalating to SIGKILL."""
        pgid = proc.pid
        signalled = signal.SIGTERM

        try:
            if hasattr(os, "killpg"):
                os.killpg(pgid, signal.SIGTERM)
            else:
                proc.terminate()
        except (ProcessLookupError, OSError):
            return signal.SIGTERM

        # Wait for graceful exit
        grace_deadline = time.perf_counter() + grace_period_sec
        while time.perf_counter() < grace_deadline:
            if proc.poll() is not None:
                return signal.SIGTERM
            time.sleep(0.05)

        # Escalate to hard SIGKILL
        try:
            if hasattr(os, "killpg"):
                os.killpg(pgid, signal.SIGKILL)
            else:
                proc.kill()
            signalled = signal.SIGKILL
        except (ProcessLookupError, OSError):
            pass

        with contextlib.suppress(subprocess.TimeoutExpired, OSError):
            proc.wait(timeout=1.0)

        return signalled

    def _force_kill_process_group(self, proc: subprocess.Popen[bytes]) -> None:
        """Unconditionally send SIGKILL to the entire process group."""
        try:
            if hasattr(os, "killpg"):
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait(timeout=1.0)
        except (ProcessLookupError, OSError, subprocess.TimeoutExpired):
            pass
