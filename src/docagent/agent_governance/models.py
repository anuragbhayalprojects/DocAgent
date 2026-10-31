"""Governance Domain Models, Decisions, and Precedence Hierarchy."""

from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return the current datetime in UTC."""
    return datetime.now(UTC)


class PrecedenceLevel(IntEnum):
    """Enforceable governance precedence hierarchy. Lower numerical value = higher precedence."""

    SYSTEM_SECURITY = 1  # System security restrictions & hardcoded limits (Highest)
    ORGANIZATION_MANDATORY = 2  # Organization mandatory compliance & regulatory rules
    AGENT_CONSTITUTION = 3  # Agent Constitution & ethos
    USER_PREFERENCES = 4  # User explicit preferences
    TASK_CONSTRAINTS = 5  # Task-specific instructions & constraints
    SKILL_PROCEDURES = 6  # Domain skill procedures & heuristics (Lowest)


class PolicyDecisionType(StrEnum):
    """Enumeration of policy decision outcomes."""

    ALLOW = "ALLOW"
    DENY = "DENY"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"


class PolicyRule(BaseModel):
    """Declarative policy rule with strict precedence."""

    rule_id: str
    name: str
    description: str = ""
    precedence: PrecedenceLevel
    action_restrictions: list[str] = Field(default_factory=list)
    tool_restrictions: list[str] = Field(default_factory=list)
    prohibited_tools: list[str] = Field(default_factory=list)
    path_restrictions: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    is_mandatory: bool = True
    is_active: bool = True


class PolicyDecision(BaseModel):
    """Structured, reproducible evaluation outcome from the PolicyEngine."""

    decision: PolicyDecisionType
    applicable_policies: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    explanation: str
    required_approval: dict[str, Any] | None = None
    evaluated_at: datetime = Field(default_factory=utc_now)
    policy_version_or_hash: str = ""
