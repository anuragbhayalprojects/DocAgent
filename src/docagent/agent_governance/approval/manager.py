"""Human Approval Manager and Storage Adapters."""

import threading
from abc import ABC, abstractmethod
from datetime import timedelta
from typing import Any

from docagent.agent_governance.approval.models import (
    ApprovalRequest,
    ApprovalStatus,
    compute_parameters_hash,
    utc_now,
)


class ApprovalStore(ABC):
    """Abstract interface for approval request persistence."""

    @abstractmethod
    def save_request(self, request: ApprovalRequest) -> None:
        """Persist or update an approval request."""
        ...

    @abstractmethod
    def get_request(self, request_id: str) -> ApprovalRequest | None:
        """Retrieve approval request by ID."""
        ...

    @abstractmethod
    def find_requests(
        self,
        task_id: str,
        tool_id: str | None = None,
        status: ApprovalStatus | None = None,
    ) -> list[ApprovalRequest]:
        """Find approval requests by task, tool, and status."""
        ...


class InMemoryApprovalStore(ApprovalStore):
    """Thread-safe in-memory approval storage adapter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[str, ApprovalRequest] = {}

    def save_request(self, request: ApprovalRequest) -> None:
        with self._lock:
            self._requests[request.request_id] = request.model_copy(deep=True)

    def get_request(self, request_id: str) -> ApprovalRequest | None:
        with self._lock:
            req = self._requests.get(request_id)
            return req.model_copy(deep=True) if req else None

    def find_requests(
        self,
        task_id: str,
        tool_id: str | None = None,
        status: ApprovalStatus | None = None,
    ) -> list[ApprovalRequest]:
        with self._lock:
            results: list[ApprovalRequest] = []
            for req in self._requests.values():
                if req.task_id != task_id:
                    continue
                if tool_id and req.tool_id != tool_id:
                    continue
                if status and req.status != status:
                    continue
                results.append(req.model_copy(deep=True))
            return sorted(results, key=lambda r: r.created_at, reverse=True)


class ApprovalManager:
    """Manages human approval lifecycle and enforces cryptographic parameter-binding."""

    def __init__(self, store: ApprovalStore | None = None) -> None:
        self.store = store or InMemoryApprovalStore()

    def create_request(
        self,
        task_id: str,
        tool_id: str,
        parameters: dict[str, Any],
        reason: str,
        action_type: str = "tool_invocation",
        ttl_seconds: int = 3600,
    ) -> ApprovalRequest:
        """Create a new pending approval request bound to exact parameters."""
        now = utc_now()
        expires_at = (
            now + timedelta(seconds=ttl_seconds)
            if ttl_seconds > 0
            else now + timedelta(seconds=ttl_seconds)
        )
        param_hash = compute_parameters_hash(parameters)

        request = ApprovalRequest(
            task_id=task_id,
            action_type=action_type,
            tool_id=tool_id,
            parameters=parameters,
            parameters_hash=param_hash,
            reason=reason,
            status=ApprovalStatus.PENDING,
            created_at=now,
            expires_at=expires_at,
        )
        self.store.save_request(request)
        return request

    def grant(
        self,
        request_id: str,
        approver_id: str,
        reason: str = "Approved by human operator",
    ) -> ApprovalRequest:
        """Grant an approval request."""
        req = self.store.get_request(request_id)
        if not req:
            raise ValueError(f"Approval request '{request_id}' not found")
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"Cannot grant approval request in status '{req.status.value}'")

        req.status = ApprovalStatus.GRANTED
        req.approver_id = approver_id
        req.decided_at = utc_now()
        req.decision_reason = reason
        self.store.save_request(req)
        return req

    def reject(
        self,
        request_id: str,
        approver_id: str,
        reason: str = "Rejected by human operator",
    ) -> ApprovalRequest:
        """Reject an approval request."""
        req = self.store.get_request(request_id)
        if not req:
            raise ValueError(f"Approval request '{request_id}' not found")
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"Cannot reject approval request in status '{req.status.value}'")

        req.status = ApprovalStatus.REJECTED
        req.approver_id = approver_id
        req.decided_at = utc_now()
        req.decision_reason = reason
        self.store.save_request(req)
        return req

    def cancel(self, request_id: str, reason: str = "Cancelled") -> ApprovalRequest:
        """Cancel a pending approval request."""
        req = self.store.get_request(request_id)
        if not req:
            raise ValueError(f"Approval request '{request_id}' not found")
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"Cannot cancel approval request in status '{req.status.value}'")

        req.status = ApprovalStatus.CANCELLED
        req.decided_at = utc_now()
        req.decision_reason = reason
        self.store.save_request(req)
        return req

    def check_approval(
        self,
        task_id: str,
        tool_id: str,
        parameters: dict[str, Any],
    ) -> tuple[bool, str, ApprovalRequest | None]:
        """Check whether valid, non-expired approval exists for this exact action and parameters.

        Returns (is_approved, reason_code, request_or_none).
        """
        requests = self.store.find_requests(task_id=task_id, tool_id=tool_id)
        if not requests:
            return False, "APPROVAL_NOT_FOUND", None

        now = utc_now()
        target_hash = compute_parameters_hash(parameters)

        for req in requests:
            # Check expiration
            if req.expires_at and now > req.expires_at:
                if req.status in (ApprovalStatus.PENDING, ApprovalStatus.GRANTED):
                    req.status = ApprovalStatus.EXPIRED
                    self.store.save_request(req)
                return False, "APPROVAL_EXPIRED", req

            # Check parameter hash binding
            if req.parameters_hash != target_hash:
                return False, "APPROVAL_PARAMETERS_MISMATCH", req

            if req.status == ApprovalStatus.GRANTED:
                return True, "APPROVAL_VALID", req
            elif req.status == ApprovalStatus.PENDING:
                return False, "APPROVAL_PENDING", req
            elif req.status == ApprovalStatus.REJECTED:
                return False, "APPROVAL_REJECTED", req
            elif req.status == ApprovalStatus.CANCELLED:
                return False, "APPROVAL_CANCELLED", req

        return False, "APPROVAL_NOT_FOUND", None
