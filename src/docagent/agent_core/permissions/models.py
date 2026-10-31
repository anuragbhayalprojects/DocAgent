"""Domain Models for Permission Broker and Tool Invocation Authorization."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from docagent.agent_governance.approval.models import ApprovalRequest
from docagent.agent_governance.models import PolicyDecision


class PermissionDecision(StrEnum):
    """Permission evaluation decision outcomes."""

    ALLOW = "ALLOW"
    DENY = "DENY"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"


class PermissionCheckRequest(BaseModel):
    """Specification of an operation to be evaluated by the Permission Broker."""

    tool_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    task_id: str
    step_id: str | None = None
    action_type: str = "tool_invocation"
    task_context: Any | None = None
    user_preferences: dict[str, Any] | None = None
    task_constraints: list[str] | None = None


class PermissionExecutionResult(BaseModel):
    """Outcome of permission verification and subsequent mediated tool execution."""

    decision: PermissionDecision
    output: dict[str, Any] | None = None
    error: str | None = None
    reason_code: str
    explanation: str
    policy_decision: PolicyDecision | None = None
    approval_request: ApprovalRequest | None = None
    executed: bool = False
