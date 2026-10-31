"""Tool Registry for Registration, Validation, Lifecycle, and Discovery."""

import contextlib
import threading
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.tools.base import BaseTool
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)


class DuplicateToolError(Exception):
    """Raised when registering a tool with an already existing tool_id."""


class ToolNotFoundError(Exception):
    """Raised when looking up an unregistered tool_id."""


class InvalidToolInputError(Exception):
    """Raised when parameters fail validation against the tool's input schema."""


def get_default_tools_config_path() -> Path:
    """Resolve default path to tools registry.yaml relative to project root."""
    return (
        Path(__file__).resolve().parent.parent.parent.parent / "config" / "tools" / "registry.yaml"
    )


class ToolRegistry:
    """Central catalog managing tool registration, schema validation, and discovery."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._metadata: dict[str, ToolMetadata] = {}
        self._implementations: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a tool instance with its metadata."""
        with self._lock:
            tid = tool.tool_id
            if tid in self._implementations:
                raise DuplicateToolError(f"Tool '{tid}' is already registered in registry")
            self._metadata[tid] = tool.metadata
            self._implementations[tid] = tool

    def register_metadata(
        self, metadata: ToolMetadata, implementation: BaseTool | None = None
    ) -> None:
        """Register metadata for a tool, optionally associating an implementation."""
        with self._lock:
            tid = metadata.tool_id
            if tid in self._metadata:
                raise DuplicateToolError(f"Tool '{tid}' is already registered in registry")
            self._metadata[tid] = metadata
            if implementation:
                self._implementations[tid] = implementation

    def get_metadata(self, tool_id: str) -> ToolMetadata | None:
        """Retrieve metadata for a tool by identifier."""
        with self._lock:
            return self._metadata.get(tool_id)

    def get_tool(self, tool_id: str) -> BaseTool | None:
        """Retrieve executable tool instance by identifier."""
        with self._lock:
            return self._implementations.get(tool_id)

    def list_tools(
        self,
        category: ToolCategory | None = None,
        enabled_only: bool = True,
    ) -> list[ToolMetadata]:
        """List registered tools with optional filtering."""
        with self._lock:
            results: list[ToolMetadata] = []
            for meta in self._metadata.values():
                if enabled_only and not meta.enabled:
                    continue
                if category and meta.category != category:
                    continue
                results.append(meta.model_copy(deep=True))
            return sorted(results, key=lambda m: m.tool_id)

    def validate_input(self, tool_id: str, parameters: dict[str, Any]) -> dict[str, Any]:
        """Validate input parameters against the tool's defined input schema."""
        meta = self.get_metadata(tool_id)
        if not meta:
            raise ToolNotFoundError(f"Tool '{tool_id}' not found in registry")

        schema = meta.input_schema
        if schema is None:
            return parameters

        # Pydantic BaseModel class validation
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            try:
                validated_model = schema.model_validate(parameters)
                return validated_model.model_dump(mode="json")
            except Exception as e:
                raise InvalidToolInputError(
                    f"Parameters for tool '{tool_id}' failed schema validation: {e}"
                ) from e

        return parameters

    def load_from_yaml(self, path: Path | str | None = None) -> None:
        """Load tools from configuration YAML (e.g. config/tools/registry.yaml)."""
        target_path = Path(path) if path else get_default_tools_config_path()
        if not target_path.exists():
            return

        raw_text = target_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
        if not isinstance(data, dict) or "tools" not in data:
            return

        for tool_id, tool_data in data["tools"].items():
            if not isinstance(tool_data, dict):
                continue

            # Map autonomy string e.g. "level_1" to AutonomyLevel
            auto_str = str(tool_data.get("autonomy_level", "level_1")).lower()
            if "3" in auto_str:
                autonomy = AutonomyLevel.LEVEL_3
            elif "2" in auto_str:
                autonomy = AutonomyLevel.LEVEL_2
            else:
                autonomy = AutonomyLevel.LEVEL_1

            category = ToolCategory(tool_data.get("category", ToolCategory.DOCUMENT_TOOLS.value))

            # Map status / mode
            status = tool_data.get("status")
            raw_mode = tool_data.get("execution_mode")
            if status == "PROHIBITED_IN_INITIAL_POC":
                mode = ToolExecutionMode.PROHIBITED
                enabled = False
            elif raw_mode:
                mode = ToolExecutionMode(raw_mode)
                enabled = bool(tool_data.get("enabled", True))
            elif category == ToolCategory.DOCUMENT_TOOLS:
                raise ValueError(
                    f"Document processing tool '{tool_id}' must explicitly declare "
                    "'execution_mode: SUBPROCESS_ISOLATED' per ADR-0017."
                )
            else:
                mode = ToolExecutionMode.COOPERATIVE
                enabled = True

            if category == ToolCategory.DOCUMENT_TOOLS and mode == ToolExecutionMode.COOPERATIVE:
                raise ValueError(
                    f"Document processing tool '{tool_id}' cannot run in COOPERATIVE mode. "
                    "Must declare SUBPROCESS_ISOLATED per ADR-0017."
                )

            meta = ToolMetadata(
                tool_id=tool_id,
                name=tool_data.get("name", tool_id),
                description=tool_data.get("description", ""),
                category=category,
                autonomy_level=autonomy,
                timeout_seconds=float(tool_data.get("timeout_seconds", 30.0)),
                read_only=bool(tool_data.get("read_only", True)),
                execution_mode=mode,
                enabled=enabled,
                path_constraint=tool_data.get("path_constraint"),
            )
            with contextlib.suppress(DuplicateToolError):
                self.register_metadata(meta)
