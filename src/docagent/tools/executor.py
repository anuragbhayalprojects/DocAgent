"""Tool Execution Engine Enforcing ADR-0012 and ADR-0017 Execution Controls."""

import time
from typing import Any

from docagent.tools.models import (
    ToolExecutionMode,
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
    ) -> None:
        self.registry = registry
        self.subprocess_runner_available = subprocess_runner_available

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

        tool = self.registry.get_tool(tool_id)
        if not tool:
            # If metadata exists without implementation, return default acknowledgment or error
            raise ToolNotFoundError(f"No executable implementation registered for tool '{tool_id}'")

        # 3. Cooperative execution with deadline enforcement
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
