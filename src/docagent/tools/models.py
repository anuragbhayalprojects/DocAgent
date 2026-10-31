"""Typed Domain Models and Definitions for DocAgent Tools."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel


class ToolCategory(StrEnum):
    """Functional taxonomy for registered agent tools."""

    DOCUMENT_TOOLS = "document_tools"
    CALCULATION_TOOLS = "calculation_tools"
    VERIFICATION_TOOLS = "verification_tools"
    FILE_TOOLS = "file_tools"
    SYSTEM_TOOLS = "system_tools"


class ToolExecutionMode(StrEnum):
    """Execution containment characteristics for tools per ADR-0012 and ADR-0017."""

    COOPERATIVE = (
        "COOPERATIVE"  # Pure in-process deterministic execution with cooperative deadline passing
    )
    SUBPROCESS_ISOLATED = (
        "SUBPROCESS_ISOLATED"  # Requires dedicated OS child process with hard SIGKILL (ADR-0017)
    )
    PROHIBITED = "PROHIBITED"  # Strictly disallowed from execution in DocAgent (ADR-0012)


class ToolMetadata(BaseModel):
    """Authoritative, typed metadata specification for a DocAgent tool."""

    tool_id: str = Field(..., min_length=1, description="Unique tool identifier")
    name: str = Field(..., min_length=1, description="Human-readable tool name")
    description: str = Field(..., description="Functional purpose of tool")
    category: ToolCategory = Field(..., description="Tool category taxonomy")
    autonomy_level: AutonomyLevel = Field(default=AutonomyLevel.LEVEL_1)
    input_schema: Any | None = Field(
        default=None, description="Pydantic model or JSON schema for parameters"
    )
    output_schema: Any | None = Field(
        default=None, description="Pydantic model or JSON schema for output"
    )
    required_permissions: list[str] = Field(default_factory=list)
    data_access_requirements: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    timeout_seconds: float = Field(default=30.0, gt=0.0)
    execution_mode: ToolExecutionMode = Field(default=ToolExecutionMode.COOPERATIVE)
    read_only: bool = Field(default=True)
    enabled: bool = Field(default=True)
    path_constraint: str | None = None
    error_handling_expectations: dict[str, Any] = Field(default_factory=dict)
    audit_requirements: dict[str, Any] = Field(default_factory=dict)


class ToolInvocation(BaseModel):
    """Specification of an intended tool execution attempt."""

    tool_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    task_id: str | None = None
    step_id: str | None = None
    correlation_id: str | None = None


class ToolResult(BaseModel):
    """Outcome of a tool execution attempt."""

    tool_id: str
    output: dict[str, Any] | None = None
    error: str | None = None
    duration_ms: float = 0.0
    success: bool = True
