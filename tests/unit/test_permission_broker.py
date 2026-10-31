"""Unit tests for Central Permission Broker."""

import tempfile
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, Field

from docagent.agent_core.domain import Task, TaskObjective
from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
)
from docagent.agent_governance.approval.manager import ApprovalManager, InMemoryApprovalStore
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)
from docagent.tools.registry import ToolRegistry


class FinancialRatioInput(BaseModel):
    current_assets: float = Field(..., gt=0.0)
    current_liabilities: float = Field(..., gt=0.0)


class MockRatioTool(BaseTool):
    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="calculate_financial_ratios",
                name="Ratio Calculator",
                category=ToolCategory.CALCULATION_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_1,
                description="Deterministic ratio calculation",
                input_schema=FinancialRatioInput,
                execution_mode=ToolExecutionMode.COOPERATIVE,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        assets = float(parameters["current_assets"])
        liab = float(parameters["current_liabilities"])
        return {"current_ratio": round(assets / liab, 2)}


class MockExternalTransferTool(BaseTool):
    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="external_payment_dispatch",
                name="External Payment Dispatcher",
                category=ToolCategory.SYSTEM_TOOLS,
                autonomy_level=AutonomyLevel.LEVEL_3,
                description="Dispatches external payments (consequential Level 3)",
                execution_mode=ToolExecutionMode.COOPERATIVE,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        return {"transfer_id": "tx-12345", "status": "sent"}


@pytest.fixture
def broker_setup() -> tuple[
    PermissionBroker, ToolRegistry, ApprovalManager, EventRecorder, SQLiteTaskRepository
]:
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        db_path = Path(tmp.name)
    repo = SQLiteTaskRepository(db_path)
    events = EventRecorder(repo)

    registry = ToolRegistry()
    registry.register(MockRatioTool())
    registry.register(MockExternalTransferTool())

    policy_engine = PolicyEngine()
    approval_manager = ApprovalManager(store=InMemoryApprovalStore())
    tool_executor = ToolExecutionEngine(registry=registry)

    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=approval_manager,
        tool_executor=tool_executor,
        event_recorder=events,
    )

    # Pre-create test task in repo to satisfy foreign keys
    repo.save_task(Task(task_id="task-test", objective=TaskObjective(description="Broker test")))

    return broker, registry, approval_manager, events, repo


def test_permission_broker_allowed_invocation(broker_setup: Any) -> None:
    """Verify allowed Level 1 tool executes cleanly and returns output."""
    broker, _, _, events, repo = broker_setup
    req = PermissionCheckRequest(
        tool_id="calculate_financial_ratios",
        parameters={"current_assets": 500.0, "current_liabilities": 200.0},
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)

    assert result.decision == PermissionDecision.ALLOW
    assert result.executed is True
    assert result.output is not None
    assert result.output["current_ratio"] == 2.5

    # Check telemetry sequence
    task_events = repo.get_events("task-test")
    event_types = [e.event_type for e in task_events]
    assert EventTypes.TOOL_INVOCATION_REQUESTED in event_types
    assert EventTypes.POLICY_EVALUATED in event_types
    assert EventTypes.TOOL_INVOCATION_ALLOWED in event_types
    assert EventTypes.TOOL_EXECUTION_COMPLETED in event_types


def test_permission_broker_unknown_tool_denied(broker_setup: Any) -> None:
    """Verify unknown tool identifier is denied and not executed."""
    broker, _, _, _, repo = broker_setup
    req = PermissionCheckRequest(
        tool_id="non_existent_tool",
        parameters={},
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)

    assert result.decision == PermissionDecision.DENY
    assert result.executed is False
    assert result.reason_code == "TOOL_NOT_FOUND"

    task_events = repo.get_events("task-test")
    assert any(e.event_type == EventTypes.TOOL_INVOCATION_DENIED for e in task_events)


def test_permission_broker_disabled_tool_denied(broker_setup: Any) -> None:
    """Verify disabled tool is denied."""
    broker, registry, _, _, _ = broker_setup
    meta = registry.get_metadata("calculate_financial_ratios")
    assert meta is not None
    meta.enabled = False

    req = PermissionCheckRequest(
        tool_id="calculate_financial_ratios",
        parameters={"current_assets": 500.0, "current_liabilities": 200.0},
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)
    assert result.decision == PermissionDecision.DENY
    assert result.reason_code == "TOOL_DISABLED"


def test_permission_broker_invalid_input_schema_denied(broker_setup: Any) -> None:
    """Verify invalid input schema parameters are rejected prior to execution."""
    broker, _, _, _, _ = broker_setup
    req = PermissionCheckRequest(
        tool_id="calculate_financial_ratios",
        parameters={"current_assets": -50.0, "current_liabilities": 200.0},  # negative asset
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)
    assert result.decision == PermissionDecision.DENY
    assert result.reason_code == "INVALID_TOOL_INPUT"


def test_permission_broker_level_3_requires_approval(broker_setup: Any) -> None:
    """Verify Level 3 consequential action triggers approval request and blocks execution."""
    broker, _, approval_manager, _, repo = broker_setup
    params = {"amount": 5000.0, "recipient": "vendor-1"}
    req = PermissionCheckRequest(
        tool_id="external_payment_dispatch",
        parameters=params,
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)

    # 1. First attempt: requires approval, no execution
    assert result.decision == PermissionDecision.REQUIRE_APPROVAL
    assert result.executed is False
    assert result.approval_request is not None
    assert result.approval_request.status.value == "PENDING"

    task_events = repo.get_events("task-test")
    assert any(e.event_type == EventTypes.APPROVAL_REQUESTED for e in task_events)

    # 2. Grant approval
    approval_manager.grant(
        result.approval_request.request_id,
        approver_id="compliance_officer_1",
        reason="Verified vendor invoice",
    )

    # 3. Retry with exact parameters: now allowed and executed!
    second_result = broker.evaluate_and_execute(req)
    assert second_result.decision == PermissionDecision.ALLOW
    assert second_result.executed is True
    assert second_result.output["status"] == "sent"


def test_permission_broker_tampered_parameters_after_approval_denied(broker_setup: Any) -> None:
    """Verify modifying parameters after approval request is granted is rejected as tampered."""
    broker, _, approval_manager, _, _ = broker_setup
    params = {"amount": 5000.0, "recipient": "vendor-1"}
    req = PermissionCheckRequest(
        tool_id="external_payment_dispatch",
        parameters=params,
        task_id="task-test",
    )
    result = broker.evaluate_and_execute(req)
    assert result.approval_request is not None

    approval_manager.grant(
        result.approval_request.request_id,
        approver_id="compliance_officer_1",
        reason="Approved initial amount",
    )

    # Attacker attempts to change amount to 500000.0 using original approval
    tampered_req = PermissionCheckRequest(
        tool_id="external_payment_dispatch",
        parameters={"amount": 500000.0, "recipient": "vendor-1"},
        task_id="task-test",
    )
    tampered_result = broker.evaluate_and_execute(tampered_req)
    assert tampered_result.decision == PermissionDecision.DENY
    assert tampered_result.reason_code == "APPROVAL_PARAMETERS_MISMATCH"
    assert tampered_result.executed is False
