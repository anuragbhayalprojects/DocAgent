"""Deterministic Policy Evaluation Engine for DocAgent Governance.

Enforces system security restrictions, organization policies, Agent Constitution,
and autonomy levels with strict precedence handling.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docagent.agent_governance.autonomy import AutonomyLevel, validate_workspace_path
from docagent.agent_governance.constitution import ConstitutionModel, load_constitution
from docagent.agent_governance.models import (
    PolicyDecision,
    PolicyDecisionType,
)
from docagent.agent_governance.organization import (
    OrganizationPoliciesConfig,
    load_organization_policies,
)


class PolicyEngine:
    """Evaluates agent actions and tool invocations against a deterministic hierarchy of rules."""

    def __init__(
        self,
        constitution: ConstitutionModel | None = None,
        org_policies: OrganizationPoliciesConfig | None = None,
    ) -> None:
        self.constitution = constitution or load_constitution()
        self.org_policies = org_policies or load_organization_policies()
        self.version_hash = "gov-v1.0.0"

    def evaluate(
        self,
        tool_id: str,
        action: str,
        parameters: dict[str, Any],
        autonomy_level: AutonomyLevel = AutonomyLevel.LEVEL_1,
        task_context: Any | None = None,
        user_preferences: dict[str, Any] | None = None,
        task_constraints: list[str] | None = None,
    ) -> PolicyDecision:
        """Deterministically evaluate an action against the precedence hierarchy.

        Precedence (highest to lowest):
        1. System Security Restrictions
        2. Organization Mandatory Policies
        3. Agent Constitution & Autonomy Rules
        4. User Preferences
        5. Task Constraints
        6. Skill Procedures
        """
        now = datetime.now(UTC)

        # -------------------------------------------------------------
        # Precedence 1: System Security Restrictions (Hardcoded limits)
        # -------------------------------------------------------------
        # ADR-0012: Prohibition of arbitrary shell and dynamic code execution
        if tool_id == "execute_shell_command" or action in (
            "shell_exec",
            "terminal_command",
            "eval_code",
        ):
            return PolicyDecision(
                decision=PolicyDecisionType.DENY,
                applicable_policies=["SYS-SEC-001-SHELL-PROHIBITED"],
                reason_codes=["PROHIBITED_ARBITRARY_SHELL"],
                explanation=(
                    "Arbitrary shell and dynamic code execution is strictly prohibited by security."
                ),
                evaluated_at=now,
                policy_version_or_hash=self.version_hash,
            )

        # Workspace path validation for all file and directory path parameters (2A-M01)
        path_param_keys = {
            "path",
            "file_path",
            "source_path",
            "pdf_path",
            "output_path",
            "output_dir",
            "storage_root",
            "db_path",
        }
        for pkey in path_param_keys:
            pval = parameters.get(pkey)
            if pval and isinstance(pval, (str, Path)):
                is_out = pkey in {"output_path", "output_dir", "storage_root"}
                if not validate_workspace_path(str(pval), is_output=is_out):
                    return PolicyDecision(
                        decision=PolicyDecisionType.DENY,
                        applicable_policies=["SYS-SEC-002-WORKSPACE-CONTAINMENT"],
                        reason_codes=["WORKSPACE_PATH_VIOLATION"],
                        explanation=(
                            f"Target path '{pval}' for parameter '{pkey}' violates "
                            "designated workspace boundaries."
                        ),
                        evaluated_at=now,
                        policy_version_or_hash=self.version_hash,
                    )

        # -------------------------------------------------------------
        # Precedence 2: Organization Mandatory Policies
        # -------------------------------------------------------------
        for policy in self.org_policies.policies:
            if not policy.is_active:
                continue

            if tool_id in policy.prohibited_tools or tool_id in policy.tool_restrictions:
                return PolicyDecision(
                    decision=PolicyDecisionType.DENY,
                    applicable_policies=[policy.policy_id],
                    reason_codes=["ORG_MANDATORY_POLICY_VIOLATION"],
                    explanation=(
                        f"Tool '{tool_id}' prohibited by organization policy '{policy.name}'."
                    ),
                    evaluated_at=now,
                    policy_version_or_hash=self.version_hash,
                )

            if action in policy.action_restrictions:
                return PolicyDecision(
                    decision=PolicyDecisionType.DENY,
                    applicable_policies=[policy.policy_id],
                    reason_codes=["ORG_MANDATORY_POLICY_VIOLATION"],
                    explanation=(
                        f"Action '{action}' prohibited by organization policy '{policy.name}'."
                    ),
                    evaluated_at=now,
                    policy_version_or_hash=self.version_hash,
                )

            if policy.requires_approval and (
                tool_id in policy.tool_restrictions or action in policy.action_restrictions
            ):
                return PolicyDecision(
                    decision=PolicyDecisionType.REQUIRE_APPROVAL,
                    applicable_policies=[policy.policy_id],
                    reason_codes=["ORG_POLICY_APPROVAL_REQUIRED"],
                    explanation=(f"Action requires approval under policy '{policy.name}'."),
                    required_approval={
                        "policy_id": policy.policy_id,
                        "action": action,
                        "tool_id": tool_id,
                    },
                    evaluated_at=now,
                    policy_version_or_hash=self.version_hash,
                )

        # -------------------------------------------------------------
        # Precedence 3: Agent Constitution & Autonomy Model
        # -------------------------------------------------------------
        if autonomy_level == AutonomyLevel.LEVEL_3:
            # Level 3 operations always require explicit approval
            return PolicyDecision(
                decision=PolicyDecisionType.REQUIRE_APPROVAL,
                applicable_policies=["CONST-AUTO-LEVEL-3"],
                reason_codes=["AUTONOMY_LEVEL_3_APPROVAL_REQUIRED"],
                explanation=(
                    "Level 3 consequential or external operations require explicit human approval."
                ),
                required_approval={
                    "autonomy_level": AutonomyLevel.LEVEL_3.value,
                    "action": action,
                    "tool_id": tool_id,
                },
                evaluated_at=now,
                policy_version_or_hash=self.version_hash,
            )

        # -------------------------------------------------------------
        # Precedence 4 & 5: User Preferences & Task Constraints (Additive restriction only)
        # -------------------------------------------------------------
        # Check if user explicitly prohibited an action
        prefs = user_preferences or {}
        if prefs.get(f"prohibit_{tool_id}", False) or prefs.get(f"prohibit_{action}", False):
            return PolicyDecision(
                decision=PolicyDecisionType.DENY,
                applicable_policies=["USER-PREF-RESTRICTION"],
                reason_codes=["USER_PREFERENCE_RESTRICTION"],
                explanation=f"Action '{action}' or tool '{tool_id}' prohibited by user preference.",
                evaluated_at=now,
                policy_version_or_hash=self.version_hash,
            )

        # -------------------------------------------------------------
        # Default: ALLOW
        # -------------------------------------------------------------
        reason_code = (
            "AUTONOMY_LEVEL_1_ALLOWED"
            if autonomy_level == AutonomyLevel.LEVEL_1
            else "AUTONOMY_LEVEL_2_ALLOWED"
        )
        return PolicyDecision(
            decision=PolicyDecisionType.ALLOW,
            applicable_policies=["CONST-CORE-PRINCIPLES"],
            reason_codes=[reason_code],
            explanation=(
                f"Action '{action}' authorized under Autonomy Level {autonomy_level.value}."
            ),
            evaluated_at=now,
            policy_version_or_hash=self.version_hash,
        )
