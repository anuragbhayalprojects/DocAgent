"""Base Tool Abstract Class and Lightweight Function Tool Adapter."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from docagent.tools.models import ToolMetadata


class ToolError(Exception):
    """Raised when tool execution encounters an unrecoverable failure."""

    def __init__(
        self, message: str, code: str = "TOOL_ERROR", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class BaseTool(ABC):
    """Abstract base contract for all DocAgent tool implementations."""

    def __init__(self, metadata: ToolMetadata) -> None:
        self.metadata = metadata

    @property
    def tool_id(self) -> str:
        return self.metadata.tool_id

    @abstractmethod
    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        """Execute the tool operation with given parameters and deadline constraint."""
        ...


class FunctionTool(BaseTool):
    """Tool implementation wrapping a standard Python callable."""

    def __init__(
        self,
        metadata: ToolMetadata,
        func: Callable[[dict[str, Any], float | None], dict[str, Any]],
    ) -> None:
        super().__init__(metadata)
        self._func = func

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        return self._func(parameters, deadline)
