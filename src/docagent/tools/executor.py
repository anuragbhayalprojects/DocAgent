"""Tool Execution Engine Enforcing ADR-0012 and ADR-0017 Execution Controls."""

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from docagent.tools.isolation.models import SubprocessExecutionRequest
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.models import (
    ToolExecutionMode,
    ToolMetadata,
    ToolResult,
)
from docagent.tools.registry import ToolNotFoundError, ToolRegistry


class ProhibitedToolError(Exception):
    """Raised when attempting to execute a tool prohibited by system security (ADR-0012)."""


class IsolationRequirementError(Exception):
    """Raised when a tool requires subprocess isolation that is not available (ADR-0017)."""


class ToolExecutionEngine:
    """Dispatches tool executions while strictly enforcing containment modes and deadlines."""

    def __init__(
        self,
        registry: ToolRegistry,
        subprocess_runner_available: bool = False,
        subprocess_runner: SubprocessRunner | None = None,
    ) -> None:
        self.registry = registry
        self.subprocess_runner = subprocess_runner
        self.subprocess_runner_available = subprocess_runner_available or (
            subprocess_runner is not None
        )

    def execute_tool(
        self,
        tool_id: str,
        parameters: dict[str, Any],
        deadline: float | None = None,
    ) -> ToolResult:
        """Execute tool, enforcing ADR-0012 prohibitions and ADR-0017 isolation controls."""
        meta = self.registry.get_metadata(tool_id)
        if not meta:
            raise ToolNotFoundError(f"Tool '{tool_id}' not found in registry")

        # 1. ADR-0012 Check: Strict prohibition
        if meta.execution_mode == ToolExecutionMode.PROHIBITED:
            raise ProhibitedToolError(
                f"Tool '{tool_id}' is strictly prohibited from execution in DocAgent (ADR-0012)."
            )

        # 2. ADR-0017 Check: Subprocess isolation gate
        if (
            meta.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
            and not self.subprocess_runner_available
        ):
            raise IsolationRequirementError(
                f"Tool '{tool_id}' requires subprocess isolation with hard-kill step timeout "
                "enforcement per ADR-0017, but no subprocess worker adapter is active."
            )

        # 3. Dedicated subprocess execution for SUBPROCESS_ISOLATED tools
        if (
            meta.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
            and self.subprocess_runner is not None
        ):
            return self._execute_isolated(tool_id, parameters, meta, deadline)

        tool = self.registry.get_tool(tool_id)
        if not tool:
            # If metadata exists without implementation, return default acknowledgment or error
            raise ToolNotFoundError(f"No executable implementation registered for tool '{tool_id}'")

        # 4. Cooperative execution with deadline enforcement
        tool_deadline = time.time() + meta.timeout_seconds
        effective_deadline = min(deadline, tool_deadline) if deadline is not None else tool_deadline

        start_time = time.perf_counter()
        try:
            output = tool.execute(parameters, deadline=effective_deadline)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolResult(
                tool_id=tool_id,
                output=output,
                duration_ms=duration_ms,
                success=True,
            )
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolResult(
                tool_id=tool_id,
                error=str(e),
                duration_ms=duration_ms,
                success=False,
            )

    def _execute_isolated(
        self,
        tool_id: str,
        parameters: dict[str, Any],
        meta: ToolMetadata,
        deadline: float | None = None,
    ) -> ToolResult:
        """Execute tool in a dedicated isolated OS subprocess with hard SIGKILL enforcement."""
        if not self.subprocess_runner:
            raise IsolationRequirementError(f"No SubprocessRunner available for '{tool_id}'")

        tool_deadline = time.time() + meta.timeout_seconds
        effective_deadline = min(deadline, tool_deadline) if deadline is not None else tool_deadline
        timeout_seconds = max(1.0, effective_deadline - time.time())

        with tempfile.TemporaryDirectory(prefix="tool_iso_") as temp_dir:
            temp_path = Path(temp_dir)
            input_file = temp_path / "input.json"
            output_file = temp_path / "output.json"
            input_file.write_text(
                json.dumps(parameters, ensure_ascii=False),
                encoding="utf-8",
            )

            tool_impl = self.registry.get_tool(tool_id)
            cmd = [
                sys.executable,
                "-m",
                "docagent.tools.isolation.worker",
                "--tool",
                tool_id,
                "--input",
                str(input_file),
                "--output",
                str(output_file),
            ]
            if tool_impl is not None:
                cmd.extend(
                    [
                        "--module",
                        tool_impl.__class__.__module__,
                        "--class-name",
                        tool_impl.__class__.__qualname__,
                    ]
                )

            allowed_inputs: list[Path] = [input_file]
            allowed_outputs: list[Path] = [output_file]
            for k, v in parameters.items():
                if isinstance(v, (str, Path)):
                    if k in {
                        "source_path",
                        "pdf_path",
                        "file_path",
                        "path",
                        "db_path",
                        "cdo_path",
                        "report_path",
                        "deliverable_path",
                    }:
                        allowed_inputs.append(Path(v))
                    elif k in {"output_path", "output_dir", "storage_root"}:
                        allowed_outputs.append(Path(v))

            request = SubprocessExecutionRequest(
                command=cmd,
                timeout_seconds=timeout_seconds,
                working_dir=Path.cwd(),
                allowed_input_paths=allowed_inputs,
                allowed_output_paths=allowed_outputs,
            )

            result = self.subprocess_runner.run(request)

            if result.timed_out:
                return ToolResult(
                    tool_id=tool_id,
                    error=(
                        f"STEP_TIMEOUT: Tool '{tool_id}' exceeded timeout of "
                        f"{timeout_seconds:.1f}s and was terminated via SIGKILL."
                    ),
                    duration_ms=result.duration_ms,
                    success=False,
                )

            if result.cancelled:
                return ToolResult(
                    tool_id=tool_id,
                    error=f"CANCELLED: Tool '{tool_id}' execution was cancelled.",
                    duration_ms=result.duration_ms,
                    success=False,
                )

            if result.exit_code != 0:
                err_msg = (
                    result.stderr.strip()
                    or f"Subprocess exited with non-zero exit code {result.exit_code}"
                )
                return ToolResult(
                    tool_id=tool_id,
                    error=err_msg,
                    duration_ms=result.duration_ms,
                    success=False,
                )

            if output_file.exists():
                try:
                    output_data = json.loads(output_file.read_text(encoding="utf-8"))
                    return ToolResult(
                        tool_id=tool_id,
                        output=output_data,
                        duration_ms=result.duration_ms,
                        success=True,
                    )
                except Exception as e:
                    return ToolResult(
                        tool_id=tool_id,
                        error=f"Failed to parse output JSON from tool '{tool_id}': {e}",
                        duration_ms=result.duration_ms,
                        success=False,
                    )

            return ToolResult(
                tool_id=tool_id,
                error=f"Tool '{tool_id}' exited with code 0 but produced no output file.",
                duration_ms=result.duration_ms,
                success=False,
            )
