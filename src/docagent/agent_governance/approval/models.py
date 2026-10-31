"""Human Approval Domain Models and Cryptographic Parameter Binding."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return the current datetime in UTC."""
    return datetime.now(UTC)


def generate_uuid() -> str:
    """Generate a standard UUID4 string."""
    return str(uuid.uuid4())


def compute_parameters_hash(parameters: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash of parameters for tamper detection."""
    canonical_json = json.dumps(parameters, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


class ApprovalStatus(StrEnum):
    """Lifecycle statuses for a human approval request."""

    PENDING = "PENDING"
    GRANTED = "GRANTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class ApprovalRequest(BaseModel):
    """Immutable record of an approval request bound to exact action and parameters."""

    request_id: str = Field(default_factory=generate_uuid)
    task_id: str
    action_type: str
    tool_id: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    parameters_hash: str
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime | None = None
    decided_at: datetime | None = None
    approver_id: str | None = None
    decision_reason: str | None = None
