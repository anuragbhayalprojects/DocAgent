"""Central Permission Broker Mediating All Tool Invocations for DocAgent."""

import logging

from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
    PermissionExecutionResult,
)
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.agent_governance.models import PolicyDecisionType
from docagent.observability.events import EventRecorder, EventTypes
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.registry import InvalidToolInputError, ToolRegistry

logger = logging.getLogger("docagent.agent_core.permissions")


class PermissionBroker:
    """Sole, unbypassable gatekeeper authorizing and executing all tool actions."""

    def __init__(
        self,
        registry: ToolRegistry,
        policy_engine: PolicyEngine,
        approval_manager: ApprovalManager,
        tool_executor: ToolExecutionEngine,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.registry = registry
        self.policy_engine = policy_engine
        self.approval_manager = approval_manager
        self.tool_executor = tool_executor
        self.events = event_recorder

    def evaluate_and_execute(
        self,
        request: PermissionCheckRequest,
        deadline: float | None = None,
    ) -> PermissionExecutionResult:
        """Evaluate action authorization and dispatch tool execution if permitted."""
        task_id = request.task_id
        tool_id = request.tool_id

        # 1. Telemetry: Invocation requested
        if self.events:
            self.events.record(
                task_id=task_id,
                event_type=EventTypes.TOOL_INVOCATION_REQUESTED,
                payload={"tool_id": tool_id, "step_id": request.step_id},
            )

        # 2. Tool Registry Lookup & Enabled Check
        meta = self.registry.get_metadata(tool_id)
        if not meta:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_INVOCATION_DENIED,
                    payload={"tool_id": tool_id, "reason": "TOOL_NOT_FOUND"},
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.DENY,
                reason_code="TOOL_NOT_FOUND",
                explanation=f"Tool '{tool_id}' is not registered in the tool registry.",
                executed=False,
            )

        from docagent.tools.models import ToolExecutionMode

        # ADR-0012: Check prohibited tool first
        if meta.execution_mode == ToolExecutionMode.PROHIBITED:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_INVOCATION_DENIED,
                    payload={"tool_id": tool_id, "reason": "PROHIBITED_ARBITRARY_SHELL"},
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.DENY,
                reason_code="PROHIBITED_ARBITRARY_SHELL",
                explanation=(
                    f"Tool '{tool_id}' is strictly prohibited by security policy (ADR-0012)."
                ),
                executed=False,
            )

        if not meta.enabled:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_INVOCATION_DENIED,
                    payload={"tool_id": tool_id, "reason": "TOOL_DISABLED"},
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.DENY,
                reason_code="TOOL_DISABLED",
                explanation=f"Tool '{tool_id}' is currently disabled.",
                executed=False,
            )

        # 3. Input Schema Validation
        try:
            validated_params = self.registry.validate_input(tool_id, request.parameters)
        except InvalidToolInputError as e:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_INVOCATION_DENIED,
                    payload={"tool_id": tool_id, "reason": "INVALID_TOOL_INPUT"},
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.DENY,
                reason_code="INVALID_TOOL_INPUT",
                explanation=str(e),
                executed=False,
            )

        # 4. Governance Policy Evaluation
        policy_decision = self.policy_engine.evaluate(
            tool_id=tool_id,
            action=request.action_type,
            parameters=validated_params,
            autonomy_level=meta.autonomy_level,
            task_context=request.task_context,
            user_preferences=request.user_preferences,
            task_constraints=request.task_constraints,
        )

        if self.events:
            self.events.record(
                task_id=task_id,
                event_type=EventTypes.POLICY_EVALUATED,
                payload={
                    "decision": policy_decision.decision.value,
                    "applicable_policies": policy_decision.applicable_policies,
                    "reason_codes": policy_decision.reason_codes,
                    "tool_id": tool_id,
                    "autonomy_level": f"LEVEL_{meta.autonomy_level.value}",
                },
            )

        if policy_decision.decision == PolicyDecisionType.DENY:
            reason = (
                policy_decision.reason_codes[0] if policy_decision.reason_codes else "POLICY_DENY"
            )
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_INVOCATION_DENIED,
                    payload={"tool_id": tool_id, "reason": reason},
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.DENY,
                reason_code=reason,
                explanation=policy_decision.explanation,
                policy_decision=policy_decision,
                executed=False,
            )

        # 5. Human Approval Verification & Gating
        requires_approval = (
            policy_decision.decision == PolicyDecisionType.REQUIRE_APPROVAL
            or meta.autonomy_level == AutonomyLevel.LEVEL_3
        )

        if requires_approval:
            is_approved, app_reason, app_req = self.approval_manager.check_approval(
                task_id=task_id,
                tool_id=tool_id,
                parameters=validated_params,
            )

            if is_approved and app_req:
                if self.events:
                    self.events.record(
                        task_id=task_id,
                        event_type=EventTypes.APPROVAL_GRANTED,
                        payload={
                            "request_id": app_req.request_id,
                            "tool_id": tool_id,
                            "approver_id": app_req.approver_id,
                            "reason": app_req.decision_reason,
                        },
                    )
            elif app_reason in ("APPROVAL_PARAMETERS_MISMATCH", "APPROVAL_EXPIRED"):
                if self.events:
                    self.events.record(
                        task_id=task_id,
                        event_type=EventTypes.TOOL_INVOCATION_DENIED,
                        payload={"tool_id": tool_id, "reason": app_reason},
                    )
                return PermissionExecutionResult(
                    decision=PermissionDecision.DENY,
                    reason_code=app_reason,
                    explanation=f"Approval check failed: {app_reason}",
                    policy_decision=policy_decision,
                    approval_request=app_req,
                    executed=False,
                )
            else:
                # Need approval: create request if none active
                if not app_req:
                    app_req = self.approval_manager.create_request(
                        task_id=task_id,
                        tool_id=tool_id,
                        parameters=validated_params,
                        reason=policy_decision.explanation,
                        action_type=request.action_type,
                    )
                if self.events:
                    self.events.record(
                        task_id=task_id,
                        event_type=EventTypes.APPROVAL_REQUESTED,
                        payload={
                            "request_id": app_req.request_id,
                            "tool_id": tool_id,
                            "action_type": app_req.action_type,
                            "reason": app_req.reason,
                        },
                    )
                return PermissionExecutionResult(
                    decision=PermissionDecision.REQUIRE_APPROVAL,
                    reason_code="APPROVAL_REQUIRED",
                    explanation=(
                        f"Action '{request.action_type}' for tool '{tool_id}' "
                        "requires explicit human approval."
                    ),
                    policy_decision=policy_decision,
                    approval_request=app_req,
                    executed=False,
                )

        # 6. Invocation Allowed - Dispatch Tool Execution
        if self.events:
            self.events.record(
                task_id=task_id,
                event_type=EventTypes.TOOL_INVOCATION_ALLOWED,
                payload={"tool_id": tool_id, "decision": "ALLOW"},
            )
            self.events.record(
                task_id=task_id,
                event_type=EventTypes.TOOL_EXECUTION_STARTED,
                payload={"tool_id": tool_id, "step_id": request.step_id},
            )

        tool_result = self.tool_executor.execute_tool(
            tool_id=tool_id,
            parameters=validated_params,
            deadline=deadline,
        )

        if tool_result.success:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_EXECUTION_COMPLETED,
                    payload={
                        "tool_id": tool_id,
                        "step_id": request.step_id,
                        "duration_ms": tool_result.duration_ms,
                        "success": True,
                    },
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.ALLOW,
                output=tool_result.output,
                reason_code="EXECUTION_SUCCESS",
                explanation=f"Tool '{tool_id}' executed successfully.",
                policy_decision=policy_decision,
                executed=True,
            )
        else:
            if self.events:
                self.events.record(
                    task_id=task_id,
                    event_type=EventTypes.TOOL_EXECUTION_FAILED,
                    payload={
                        "tool_id": tool_id,
                        "step_id": request.step_id,
                        "duration_ms": tool_result.duration_ms,
                        "success": False,
                        "error": tool_result.error,
                    },
                )
            return PermissionExecutionResult(
                decision=PermissionDecision.ALLOW,
                error=tool_result.error,
                reason_code="EXECUTION_FAILED",
                explanation=f"Tool '{tool_id}' failed during execution: {tool_result.error}",
                policy_decision=policy_decision,
                executed=False,
            )
