"""
Unit Tests for Workflow Definition Contracts, Schemas, and Policies (Phase 2A).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docagent.workflows.contracts import (
    ExecutionPolicy,
    FailureAction,
    FailurePolicy,
    RetryPolicy,
    StepDefinition,
    TimeoutPolicy,
    WorkflowDefinition,
    WorkflowStatus,
    WorkflowStepStatus,
)


class TestWorkflowContracts:
    """Verifies schema validation, immutability, and policy governance."""

    def test_valid_step_definition(self) -> None:
        """StepDefinition parses valid fields and enforces defaults."""
        step = StepDefinition(
            step_id="validate_step_01",
            step_type="validate_input",
            name="Validate Inputs",
            inputs={"doc_id": "doc_123"},
            dependencies=[],
        )
        assert step.step_id == "validate_step_01"
        assert step.step_type == "validate_input"
        assert step.on_failure == FailureAction.FAIL_WORKFLOW
        assert step.dependencies == []

    def test_step_definition_rejects_invalid_id(self) -> None:
        """Step IDs with spaces or punctuation must be rejected."""
        with pytest.raises(ValidationError):
            StepDefinition(
                step_id="invalid step id!",
                step_type="validate_input",
            )

    def test_step_definition_rejects_extra_fields(self) -> None:
        """Unknown fields are strictly forbidden."""
        with pytest.raises(ValidationError) as exc_info:
            StepDefinition(
                step_id="step_01",
                step_type="validate_input",
                unknown_arbitrary_field="malicious_payload",  # type: ignore[call-arg]
            )
        assert "extra_forbidden" in str(exc_info.value)

    def test_valid_workflow_definition(self) -> None:
        """WorkflowDefinition parses valid workflow with nested steps and policies."""
        wf = WorkflowDefinition(
            workflow_id="wf_sample_01",
            name="Sample Pipeline",
            version="1.0.0",
            steps=[
                StepDefinition(
                    step_id="s1",
                    step_type="validate_input",
                    inputs={"doc_id": "test_doc"},
                ),
                StepDefinition(
                    step_id="s2",
                    step_type="inspect_cdo",
                    dependencies=["s1"],
                ),
            ],
        )
        assert wf.workflow_id == "wf_sample_01"
        assert len(wf.steps) == 2
        assert wf.execution_policy.retry_policy.max_retries == 2
        assert wf.execution_policy.timeout_policy.step_timeout_seconds == 60.0

    def test_workflow_definition_rejects_extra_fields(self) -> None:
        """WorkflowDefinition strictly forbids unknown attributes."""
        with pytest.raises(ValidationError) as exc_info:
            WorkflowDefinition(
                workflow_id="wf_extra",
                name="Extra Fields Test",
                rogue_attribute="not_allowed",  # type: ignore[call-arg]
            )
        assert "extra_forbidden" in str(exc_info.value)

    def test_workflow_hash_determinism(self) -> None:
        """compute_hash() is deterministic and independent of volatile metadata."""
        wf1 = WorkflowDefinition(
            workflow_id="wf_hash",
            name="Hash Test",
            steps=[StepDefinition(step_id="s1", step_type="validate_input")],
            metadata={"run_at": "2026-01-01"},
        )
        wf2 = WorkflowDefinition(
            workflow_id="wf_hash",
            name="Hash Test",
            steps=[StepDefinition(step_id="s1", step_type="validate_input")],
            metadata={"run_at": "2026-11-06"},
        )
        assert wf1.compute_hash() == wf2.compute_hash()

        # Changing a step alters the hash
        wf3 = WorkflowDefinition(
            workflow_id="wf_hash",
            name="Hash Test",
            steps=[StepDefinition(step_id="s1", step_type="inspect_cdo")],
        )
        assert wf3.compute_hash() != wf1.compute_hash()

    def test_policy_bounds(self) -> None:
        """Policies enforce numeric bounds."""
        with pytest.raises(ValidationError):
            RetryPolicy(max_retries=-1)

        with pytest.raises(ValidationError):
            TimeoutPolicy(step_timeout_seconds=0)

        with pytest.raises(ValidationError):
            ExecutionPolicy(max_concurrency=0)
