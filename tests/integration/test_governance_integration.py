"""Integration tests for DocAgent Agent Governance, Central Permission Broker, and AgentRuntime."""

import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, Field

from docagent.agent_core.domain import StepStatus, TaskObjective, TaskStatus
from docagent.agent_core.execution_loop.executor import GovernedStepExecutor
from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.planning.planner import DeterministicPlanner
from docagent.agent_core.runtime.runtime import AgentRuntime
from docagent.agent_core.task_manager.manager import TaskManager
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


class MockRatioCalculationTool(BaseTool):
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
                description="Dispatches external payments (Level 3 consequential)",
                execution_mode=ToolExecutionMode.COOPERATIVE,
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        return {"transfer_id": "tx-9999", "status": "dispatched"}


@pytest.fixture
def governance_system() -> Iterator[
    tuple[AgentRuntime, TaskManager, PermissionBroker, ApprovalManager, SQLiteTaskRepository]
]:
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = Path(tmp.name)

    repo = SQLiteTaskRepository(db_path)
    events = EventRecorder(repo)
    task_manager = TaskManager(repo)

    registry = ToolRegistry()
    registry.load_from_yaml()  # Loads standard tools from config/tools/registry.yaml
    registry.register(MockRatioCalculationTool())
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

    governed_executor = GovernedStepExecutor(permission_broker=broker)
    planner = DeterministicPlanner()
    runtime = AgentRuntime(
        task_manager=task_manager,
        planner=planner,
        executor=governed_executor,
    )

    yield runtime, task_manager, broker, approval_manager, repo

    if db_path.exists():
        db_path.unlink()
    for ext in ("-wal", "-shm"):
        extra = db_path.with_name(db_path.name + ext)
        if extra.exists():
            extra.unlink()


def test_end_to_end_governed_tool_execution(governance_system: Any) -> None:
    """Verify an autonomous task invokes a tool through the PermissionBroker cleanly."""
    runtime, task_manager, _, _, repo = governance_system

    # Custom plan step invoking calculate_financial_ratios
    custom_steps = [
        {
            "step_id": "step-calc",
            "name": "Compute Liquidity Ratio",
            "operation": "invoke_tool",
            "parameters": {
                "tool_id": "calculate_financial_ratios",
                "parameters": {"current_assets": 450.0, "current_liabilities": 150.0},
            },
        }
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    runtime.planner = planner

    task = task_manager.create_task(
        objective=TaskObjective(description="Compute financial liquidity")
    )
    completed_task = runtime.run_task(task.task_id)

    assert completed_task.status == TaskStatus.COMPLETED
    assert completed_task.plan is not None
    assert completed_task.plan.steps[0].status == StepStatus.COMPLETED

    # Check that tool output accumulated into result
    exec_history = completed_task.plan.steps[0].execution_history
    assert len(exec_history) == 1
    assert exec_history[0].output is not None
    assert exec_history[0].output["result"]["current_ratio"] == 3.0

    # Verify audit telemetry sequence
    task_events = repo.get_events(task.task_id)
    event_types = [e.event_type for e in task_events]
    assert EventTypes.TOOL_INVOCATION_REQUESTED in event_types
    assert EventTypes.POLICY_EVALUATED in event_types
    assert EventTypes.TOOL_INVOCATION_ALLOWED in event_types
    assert EventTypes.TOOL_EXECUTION_COMPLETED in event_types


def test_end_to_end_prohibited_tool_blocked(governance_system: Any) -> None:
    """Verify an autonomous task attempting prohibited shell execution is blocked."""
    runtime, task_manager, _, _, repo = governance_system

    custom_steps = [
        {
            "step_id": "step-shell",
            "name": "Arbitrary Shell Execution Attempt",
            "operation": "invoke_tool",
            "parameters": {
                "tool_id": "execute_shell_command",
                "parameters": {"command": "cat /etc/passwd"},
            },
        }
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    runtime.planner = planner

    task = task_manager.create_task(objective=TaskObjective(description="Attempt shell execution"))
    failed_task = runtime.run_task(task.task_id)

    # Task should transition to FAILED because the step failure is non-retryable
    assert failed_task.status == TaskStatus.FAILED
    assert failed_task.plan is not None
    assert failed_task.plan.steps[0].status == StepStatus.FAILED

    # Check error code
    step_history = failed_task.plan.steps[0].execution_history
    assert len(step_history) == 1
    assert step_history[0].error is not None
    assert "PROHIBITED" in step_history[0].error.code

    # Verify audit events
    task_events = repo.get_events(task.task_id)
    event_types = [e.event_type for e in task_events]
    assert EventTypes.TOOL_INVOCATION_DENIED in event_types


def test_end_to_end_approval_workflow_and_resumption(governance_system: Any) -> None:
    """Verify Level 3 action halts for human approval and resumes cleanly once granted."""
    runtime, task_manager, _, approval_manager, repo = governance_system

    custom_steps = [
        {
            "step_id": "step-payment",
            "name": "Disburse Payment",
            "operation": "invoke_tool",
            "parameters": {
                "tool_id": "external_payment_dispatch",
                "parameters": {"amount": 7500.0, "vendor": "Apex Supplies"},
            },
        }
    ]
    planner = DeterministicPlanner(default_steps=custom_steps)
    runtime.planner = planner

    task = task_manager.create_task(objective=TaskObjective(description="Process vendor payment"))

    # 1. First execution: stops because step requires human approval
    paused_task = runtime.run_task(task.task_id)

    # Task transitions to WAITING_FOR_APPROVAL, step remains READY
    assert paused_task.status == TaskStatus.WAITING_FOR_APPROVAL
    assert paused_task.plan is not None
    step = paused_task.plan.steps[0]
    assert step.status == StepStatus.READY

    # Check that an approval request was created
    active_requests = approval_manager.store.find_requests(
        task_id=task.task_id, tool_id="external_payment_dispatch"
    )
    assert len(active_requests) >= 1
    app_req = active_requests[0]
    assert app_req.status.value == "PENDING"

    # 2. Grant approval out-of-band by compliance officer
    approval_manager.grant(
        app_req.request_id,
        approver_id="cfo_user",
        reason="Verified vendor purchase order and budget",
    )

    # 3. Resume task: now that approval is GRANTED, tool executes successfully!
    resumed_task = runtime.resume_task(task.task_id)
    assert resumed_task.status == TaskStatus.COMPLETED
    assert resumed_task.plan is not None
    assert resumed_task.plan.steps[0].status == StepStatus.COMPLETED

    # Check that payment was dispatched
    last_exec = resumed_task.plan.steps[0].execution_history[-1]
    assert last_exec.status == StepStatus.COMPLETED
    assert last_exec.output is not None
    assert last_exec.output["result"]["status"] == "dispatched"

    # Verify audit telemetry recorded approval granted
    task_events = repo.get_events(task.task_id)
    event_types = [e.event_type for e in task_events]
    assert EventTypes.APPROVAL_REQUESTED in event_types
    assert EventTypes.APPROVAL_GRANTED in event_types
    assert EventTypes.TOOL_EXECUTION_COMPLETED in event_types
