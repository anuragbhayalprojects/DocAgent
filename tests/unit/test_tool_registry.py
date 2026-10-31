"""Unit tests for Tool Registry, Tool Schemas, Discovery, and Execution Controls."""

from typing import Any

import pytest
from pydantic import BaseModel, Field

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.tools.base import BaseTool
from docagent.tools.executor import (
    IsolationRequirementError,
    ProhibitedToolError,
    ToolExecutionEngine,
)
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)
from docagent.tools.registry import (
    DuplicateToolError,
    InvalidToolInputError,
    ToolNotFoundError,
    ToolRegistry,
)


class RatioInputSchema(BaseModel):
    current_assets: float = Field(..., gt=0.0)
    current_liabilities: float = Field(..., gt=0.0)


class MockRatioCalculationTool(BaseTool):
    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="mock_calc_ratio",
                name="Mock Ratio Calculator",
                category=ToolCategory.CALCULATION_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description="Calculates current ratio deterministically",
                input_schema=RatioInputSchema,
                timeout_seconds=5.0,
                execution_mode=ToolExecutionMode.COOPERATIVE,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        assets = float(parameters["current_assets"])
        liab = float(parameters["current_liabilities"])
        return {"current_ratio": round(assets / liab, 4)}


def test_tool_registration_and_discovery() -> None:
    """Verify tool registration, category filtering, and metadata retrieval."""
    registry = ToolRegistry()
    tool = MockRatioCalculationTool()
    registry.register(tool)

    # Lookup
    retrieved = registry.get_metadata("mock_calc_ratio")
    assert retrieved is not None
    assert retrieved.name == "Mock Ratio Calculator"
    assert retrieved.category == ToolCategory.CALCULATION_TOOLS

    # List
    calc_tools = registry.list_tools(category=ToolCategory.CALCULATION_TOOLS)
    assert len(calc_tools) == 1
    assert calc_tools[0].tool_id == "mock_calc_ratio"


def test_disallow_duplicate_tool_registrations() -> None:
    """Verify registry raises DuplicateToolError on duplicate tool_id."""
    registry = ToolRegistry()
    tool1 = MockRatioCalculationTool()
    registry.register(tool1)

    tool2 = MockRatioCalculationTool()
    with pytest.raises(DuplicateToolError, match="already registered"):
        registry.register(tool2)


def test_input_schema_validation() -> None:
    """Verify typed input schema validation and error raising on invalid parameters."""
    registry = ToolRegistry()
    registry.register(MockRatioCalculationTool())

    # Valid input
    validated = registry.validate_input(
        "mock_calc_ratio", {"current_assets": 100.0, "current_liabilities": 50.0}
    )
    assert validated["current_assets"] == 100.0

    # Invalid input (missing field or non-positive value)
    with pytest.raises(InvalidToolInputError):
        registry.validate_input("mock_calc_ratio", {"current_assets": -10.0})


def test_load_tools_from_yaml_config() -> None:
    """Verify loading default config/tools/registry.yaml."""
    registry = ToolRegistry()
    registry.load_from_yaml()

    # Verify standard tools are present
    assert registry.get_metadata("identify_file_format") is not None
    assert registry.get_metadata("calculate_financial_ratios") is not None
    assert registry.get_metadata("execute_shell_command") is not None

    shell_tool = registry.get_metadata("execute_shell_command")
    assert shell_tool is not None
    assert shell_tool.execution_mode == ToolExecutionMode.PROHIBITED


def test_tool_execution_engine_cooperative_success() -> None:
    """Verify successful cooperative tool execution."""
    registry = ToolRegistry()
    tool = MockRatioCalculationTool()
    registry.register(tool)

    engine = ToolExecutionEngine(registry=registry)
    result = engine.execute_tool(
        tool_id="mock_calc_ratio",
        parameters={"current_assets": 250.0, "current_liabilities": 100.0},
    )
    assert result.success is True
    assert result.output is not None
    assert result.output["current_ratio"] == 2.5
    assert result.duration_ms >= 0.0


def test_tool_execution_prohibited_per_adr0012() -> None:
    """Verify prohibited tools (e.g. shell execution) cannot be executed."""
    registry = ToolRegistry()
    prohibited_tool_meta = ToolMetadata(
        tool_id="bad_shell",
        name="Bad Shell Tool",
        category=ToolCategory.SYSTEM_TOOLS,
        autonomy_level=AutonomyLevel.LEVEL_3,
        description="Shell execution",
        execution_mode=ToolExecutionMode.PROHIBITED,
    )
    registry.register_metadata(prohibited_tool_meta)

    engine = ToolExecutionEngine(registry=registry)
    with pytest.raises(ProhibitedToolError, match="prohibited"):
        engine.execute_tool("bad_shell", {"cmd": "whoami"})


def test_tool_execution_subprocess_isolation_gate_per_adr0017() -> None:
    """Verify tools requiring subprocess isolation fail if runner is unavailable."""
    registry = ToolRegistry()
    ocr_tool_meta = ToolMetadata(
        tool_id="untrusted_native_parser",
        name="Native C Parser",
        category=ToolCategory.DOCUMENT_TOOLS,
        autonomy_level=AutonomyLevel.LEVEL_1,
        description="Native parser requiring hard-kill capability",
        execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
    )
    registry.register_metadata(ocr_tool_meta)

    # ToolExecutionEngine without subprocess runner active
    engine = ToolExecutionEngine(registry=registry, subprocess_runner_available=False)
    with pytest.raises(IsolationRequirementError, match="subprocess isolation"):
        engine.execute_tool("untrusted_native_parser", {"file": "sample.pdf"})


def test_function_tool_adapter_and_error_handling() -> None:
    """Verify FunctionTool wrapper, ToolError, and execution failure handling."""
    from docagent.tools.base import FunctionTool, ToolError

    meta = ToolMetadata(
        tool_id="fn_add",
        name="Function Add",
        category=ToolCategory.CALCULATION_TOOLS,
        description="Adds two numbers",
    )

    def add_func(params: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        if "fail" in params:
            raise ToolError("Simulated internal tool error", details={"reason": "explicit_fail"})
        return {"sum": params.get("a", 0) + params.get("b", 0)}

    tool = FunctionTool(metadata=meta, func=add_func)
    registry = ToolRegistry()
    registry.register(tool)

    engine = ToolExecutionEngine(registry=registry)

    # Success case
    ok_res = engine.execute_tool("fn_add", {"a": 10, "b": 20})
    assert ok_res.success is True
    assert ok_res.output == {"sum": 30}

    # Error case
    fail_res = engine.execute_tool("fn_add", {"fail": True})
    assert fail_res.success is False
    assert fail_res.error is not None
    assert "Simulated internal tool error" in fail_res.error

    # Unknown tool in execution engine
    with pytest.raises(ToolNotFoundError):
        engine.execute_tool("non_existent_tool_id", {})


def test_document_tool_execution_mode_enforcement(tmp_path: Any) -> None:
    """Verify ToolRegistry enforces SUBPROCESS_ISOLATED for document tools per ADR-0017."""
    registry = ToolRegistry()

    # YAML omitting execution_mode for document_tools must fail
    bad_yaml_file = tmp_path / "bad_tools.yaml"
    bad_yaml_file.write_text("""
tools:
  bad_pdf_parser:
    name: "bad_pdf_parser"
    category: "document_tools"
    description: "Missing execution mode"
""")
    with pytest.raises(
        ValueError, match="must explicitly declare 'execution_mode: SUBPROCESS_ISOLATED'"
    ):
        registry.load_from_yaml(bad_yaml_file)

    # YAML setting COOPERATIVE for document_tools must fail
    coop_pdf_file = tmp_path / "coop_pdf.yaml"
    coop_pdf_file.write_text("""
tools:
  coop_pdf_parser:
    name: "coop_pdf_parser"
    category: "document_tools"
    execution_mode: "COOPERATIVE"
    description: "Illegal cooperative mode"
""")
    with pytest.raises(ValueError, match="cannot run in COOPERATIVE mode"):
        registry.load_from_yaml(coop_pdf_file)

    # Valid YAML with SUBPROCESS_ISOLATED succeeds
    good_pdf_file = tmp_path / "good_pdf.yaml"
    good_pdf_file.write_text("""
tools:
  good_pdf_parser:
    name: "good_pdf_parser"
    category: "document_tools"
    execution_mode: "SUBPROCESS_ISOLATED"
    description: "Valid isolated mode"
""")
    good_reg = ToolRegistry()
    good_reg.load_from_yaml(good_pdf_file)
    meta = good_reg.get_metadata("good_pdf_parser")
    assert meta is not None
    assert meta.execution_mode == ToolExecutionMode.SUBPROCESS_ISOLATED
