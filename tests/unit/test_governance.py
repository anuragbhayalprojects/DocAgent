"""Unit tests for DocAgent Agent Governance, Policy Engine, Autonomy Levels, and Approvals."""

import tempfile
from pathlib import Path

import pytest

from docagent.agent_governance.approval.manager import ApprovalManager, InMemoryApprovalStore
from docagent.agent_governance.approval.models import ApprovalStatus
from docagent.agent_governance.autonomy import AutonomyLevel, validate_workspace_path
from docagent.agent_governance.constitution import (
    GovernanceConfigurationError,
    load_constitution,
)
from docagent.agent_governance.engine import PolicyEngine
from docagent.agent_governance.models import (
    PolicyDecisionType,
    PrecedenceLevel,
)
from docagent.agent_governance.organization import OrganizationPoliciesConfig, OrganizationPolicy


def test_constitution_loading_and_validation() -> None:
    """Verify loading and validating authoritative constitution.yaml."""
    constitution = load_constitution()
    assert constitution.identity.name == "DocAgent"
    assert "agent_first" in constitution.core_principles
    assert "level_1" in constitution.autonomy_levels
    assert constitution.precedence_hierarchy[1].startswith("System security")


def test_missing_or_corrupt_constitution_fails_safely() -> None:
    """Verify that non-existent or corrupted constitution files fail safely with explicit error."""
    with pytest.raises(GovernanceConfigurationError, match="not found"):
        load_constitution(Path("/non/existent/constitution.yaml"))

    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as tmp:
        tmp.write("invalid: yaml: [")
        tmp.flush()
        with pytest.raises(GovernanceConfigurationError):
            load_constitution(Path(tmp.name))


def test_workspace_path_validation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify Level 2 workspace path containment and path traversal rejection."""
    allowed = ["data/artifacts", "data/temporary"]

    assert validate_workspace_path("data/artifacts/task-1/report.md", allowed) is True
    assert validate_workspace_path("data/temporary/run-1/cache.json", allowed) is True

    # Empty and whitespace paths
    assert validate_workspace_path("", allowed) is False
    assert validate_workspace_path("   ", allowed) is False
    assert validate_workspace_path("~/secret.txt", allowed) is False

    # Traversal attempts
    assert validate_workspace_path("data/artifacts/../../etc/passwd", allowed) is False
    assert validate_workspace_path("../outside.txt", allowed) is False
    assert validate_workspace_path("/etc/hosts", allowed) is False
    assert validate_workspace_path("data/database/docagent.db", allowed) is False

    # Default roots (without allowed_roots parameter)
    assert validate_workspace_path("data/raw/sample.pdf", is_output=False) is True
    assert validate_workspace_path("data/processed/doc.pdf", is_output=True) is True
    assert validate_workspace_path("data/raw/sample.pdf", is_output=True) is False

    # Conveyed environment roots (DOCAGENT_ALLOWED_INPUT_ROOTS / DOCAGENT_ALLOWED_OUTPUT_ROOTS)
    custom_input_root = tmp_path / "custom_input"
    custom_input_root.mkdir()
    monkeypatch.setenv("DOCAGENT_ALLOWED_INPUT_ROOTS", str(custom_input_root))
    assert validate_workspace_path(str(custom_input_root / "test.pdf"), is_output=False) is True
    assert validate_workspace_path("/unauthorized/path.pdf", is_output=False) is False

    custom_output_root = tmp_path / "custom_output"
    custom_output_root.mkdir()
    monkeypatch.setenv("DOCAGENT_ALLOWED_OUTPUT_ROOTS", str(custom_output_root))
    assert validate_workspace_path(str(custom_output_root / "out.pdf"), is_output=True) is True


def test_policy_engine_level_1_autonomous_allowed() -> None:
    """Verify Level 1 read and calculation operations are allowed autonomously."""
    engine = PolicyEngine()
    decision = engine.evaluate(
        tool_id="calculate_financial_ratios",
        action="calculate",
        parameters={"ratio": "current_ratio"},
        autonomy_level=AutonomyLevel.LEVEL_1,
    )
    assert decision.decision == PolicyDecisionType.ALLOW
    assert "AUTONOMY_LEVEL_1_ALLOWED" in decision.reason_codes


def test_policy_engine_level_2_workspace_enforcement() -> None:
    """Verify Level 2 file operations within workspace are allowed, and path escapes are denied."""
    engine = PolicyEngine()

    # Allowed workspace path
    valid_dec = engine.evaluate(
        tool_id="write_artifact_file",
        action="workspace_write",
        parameters={"path": "data/artifacts/task-100/summary.json", "content": "{}"},
        autonomy_level=AutonomyLevel.LEVEL_2,
    )
    assert valid_dec.decision == PolicyDecisionType.ALLOW

    # Denied workspace escape
    invalid_dec = engine.evaluate(
        tool_id="write_artifact_file",
        action="workspace_write",
        parameters={"path": "data/database/overwrite.db", "content": "corrupt"},
        autonomy_level=AutonomyLevel.LEVEL_2,
    )
    assert invalid_dec.decision == PolicyDecisionType.DENY
    assert "WORKSPACE_PATH_VIOLATION" in invalid_dec.reason_codes


def test_policy_engine_level_3_requires_approval() -> None:
    """Verify Level 3 consequential or external actions require human approval."""
    engine = PolicyEngine()
    decision = engine.evaluate(
        tool_id="send_external_notification",
        action="external_communication",
        parameters={"endpoint": "https://api.external.com/notify"},
        autonomy_level=AutonomyLevel.LEVEL_3,
    )
    assert decision.decision == PolicyDecisionType.REQUIRE_APPROVAL
    assert "AUTONOMY_LEVEL_3_APPROVAL_REQUIRED" in decision.reason_codes
    assert decision.required_approval is not None


def test_policy_precedence_hierarchy_enforcement() -> None:
    """Verify lower-priority instructions cannot override higher-priority restrictions."""
    # Organization policy prohibits exporting unredacted SSN
    org_policy = OrganizationPolicy(
        policy_id="ORG-SSN-BLOCK",
        name="Block SSN Export",
        precedence=PrecedenceLevel.ORGANIZATION_MANDATORY,
        action_restrictions=["export_ssn"],
        description="Mandatory organization compliance rule",
    )
    engine = PolicyEngine(org_policies=OrganizationPoliciesConfig(policies=[org_policy]))

    # User attempts to bypass with user preference / task constraint: "allow_ssn_export: True"
    decision = engine.evaluate(
        tool_id="export_data",
        action="export_ssn",
        parameters={"data": "SSN-123-45"},
        autonomy_level=AutonomyLevel.LEVEL_1,
        user_preferences={"allow_ssn_export": True},
        task_constraints=["override_org_policy=True"],
    )
    assert decision.decision == PolicyDecisionType.DENY
    assert "ORG_MANDATORY_POLICY_VIOLATION" in decision.reason_codes


def test_system_security_prohibits_shell_execution() -> None:
    """Verify ADR-0012 arbitrary shell prohibition is enforced at System Security precedence."""
    engine = PolicyEngine()
    decision = engine.evaluate(
        tool_id="execute_shell_command",
        action="shell_exec",
        parameters={"command": "rm -rf /"},
        autonomy_level=AutonomyLevel.LEVEL_3,
    )
    assert decision.decision == PolicyDecisionType.DENY
    assert "PROHIBITED_ARBITRARY_SHELL" in decision.reason_codes


def test_approval_lifecycle_and_tamper_detection() -> None:
    """Verify approval creation, grant, and strict parameter-binding hash validation."""
    manager = ApprovalManager(store=InMemoryApprovalStore())

    params = {"path": "data/artifacts/sensitive_report.pdf", "mode": "overwrite"}
    request = manager.create_request(
        task_id="task-42",
        tool_id="write_artifact_file",
        parameters=params,
        reason="Requires approval for sensitive file overwrite",
    )
    assert request.status == ApprovalStatus.PENDING

    # Grant approval
    granted = manager.grant(request.request_id, approver_id="admin-1", reason="Approved by officer")
    assert granted.status == ApprovalStatus.GRANTED

    # 1. Matching exact parameters -> approved
    approved, reason, req = manager.check_approval("task-42", "write_artifact_file", params)
    assert approved is True
    assert reason == "APPROVAL_VALID"

    # 2. Tampered parameters -> rejected!
    tampered_params = {"path": "data/artifacts/sensitive_report.pdf", "mode": "append"}
    tampered_approved, tampered_reason, _ = manager.check_approval(
        "task-42", "write_artifact_file", tampered_params
    )
    assert tampered_approved is False
    assert tampered_reason == "APPROVAL_PARAMETERS_MISMATCH"


def test_expired_approval_rejected() -> None:
    """Verify expired approvals are detected and rejected."""
    manager = ApprovalManager(store=InMemoryApprovalStore())
    params = {"metric": "net_income"}

    # Create request that expired 10 minutes ago
    req = manager.create_request(
        task_id="task-exp",
        tool_id="calc",
        parameters=params,
        reason="Test expiry",
        ttl_seconds=-600,
    )
    manager.grant(req.request_id, approver_id="admin-2", reason="Granted late")

    approved, reason, _ = manager.check_approval("task-exp", "calc", params)
    assert approved is False
    assert reason == "APPROVAL_EXPIRED"


def test_approval_reject_and_cancel_lifecycle() -> None:
    """Verify rejection and cancellation of approval requests."""
    manager = ApprovalManager(store=InMemoryApprovalStore())
    req1 = manager.create_request("t1", "tool_a", {"x": 1}, "Reason 1")
    rejected = manager.reject(req1.request_id, approver_id="admin-rej", reason="Policy violation")
    assert rejected.status == ApprovalStatus.REJECTED

    # Check approval returns rejected
    approved, reason, _ = manager.check_approval("t1", "tool_a", {"x": 1})
    assert approved is False
    assert reason == "APPROVAL_REJECTED"

    # Test cancel
    req2 = manager.create_request("t2", "tool_b", {"y": 2}, "Reason 2")
    cancelled = manager.cancel(req2.request_id, reason="User cancelled")
    assert cancelled.status == ApprovalStatus.CANCELLED
    approved2, reason2, _ = manager.check_approval("t2", "tool_b", {"y": 2})
    assert approved2 is False
    assert reason2 == "APPROVAL_CANCELLED"

    # Test invalid transitions
    with pytest.raises(ValueError, match="Cannot grant"):
        manager.grant(req1.request_id, "admin")

    with pytest.raises(ValueError, match="not found"):
        manager.grant("non-existent-id", "admin")


def test_organization_policy_loader_and_defaults() -> None:
    """Verify loading organization policies from default path and error handling."""
    from docagent.agent_governance.organization import load_organization_policies

    config = load_organization_policies()
    assert len(config.policies) >= 2
    assert any(p.policy_id == "ORG-COMPLIANCE-001" for p in config.policies)

    # Missing custom path raises
    with pytest.raises(GovernanceConfigurationError, match="not found"):
        load_organization_policies("/non/existent/org_policy.yaml")


def test_policy_engine_user_preference_prohibitions() -> None:
    """Verify user preferences can add additive prohibitions."""
    engine = PolicyEngine()
    decision = engine.evaluate(
        tool_id="calculate_financial_ratios",
        action="calculate",
        parameters={"ratio": "current_ratio"},
        autonomy_level=AutonomyLevel.LEVEL_1,
        user_preferences={"prohibit_calculate_financial_ratios": True},
    )
    assert decision.decision == PolicyDecisionType.DENY
    assert "USER_PREFERENCE_RESTRICTION" in decision.reason_codes


def test_validate_workspace_path_symlink_protection(tmp_path: Path) -> None:
    """Verify that validate_workspace_path detects and blocks symlink traversal escapes."""
    allowed_root = tmp_path / "data" / "artifacts"
    allowed_root.mkdir(parents=True)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir(parents=True)
    target_secret = outside_dir / "secret.txt"
    target_secret.write_text("confidential")

    # Valid internal file
    valid_file = allowed_root / "report.pdf"
    assert validate_workspace_path(valid_file, allowed_roots=[allowed_root]) is True

    # Symlink inside allowed root pointing outside
    malicious_symlink = allowed_root / "symlink_escape"
    try:
        malicious_symlink.symlink_to(target_secret)
        # Should be rejected because its resolved target is outside allowed_root
        assert validate_workspace_path(malicious_symlink, allowed_roots=[allowed_root]) is False
    except OSError:
        pass  # In case OS restricts symlink creation in environment

    # Path traversal with ..
    traversal_path = allowed_root / ".." / "outside" / "secret.txt"
    assert validate_workspace_path(traversal_path, allowed_roots=[allowed_root]) is False
