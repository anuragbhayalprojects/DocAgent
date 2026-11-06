"""
End-to-End Integration Tests for DocAgent Workflow Engine (Phase 2A).

Executes the production demonstration workflow definition (config/workflows/document_inspection_workflow.yaml)
against a populated CDO artifact and SQLiteTaskRepository.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from docagent.agent_core.domain import TaskStatus
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.workflows.contracts import WorkflowDefinition
from docagent.workflows.execution import WorkflowEngine
from docagent.workflows.registry import get_default_step_registry
from tests.unit.test_workflow_cdo_integration import make_cdo


class TestWorkflowEndToEnd:
    """Verifies complete end-to-end workflow execution using real YAML definitions."""

    def test_complete_demonstration_workflow_execution(self, tmp_path: Path) -> None:
        """Loads and executes document_inspection_workflow.yaml end-to-end."""
        repo = SQLiteTaskRepository(tmp_path / "e2e_wf.db")
        registry = get_default_step_registry()
        engine = WorkflowEngine(task_repository=repo, document_repository=repo, step_registry=registry)

        # 1. Seed a valid CDO v1.2 artifact
        doc_id = "doc_e2e_demonstration"
        cdo = make_cdo(doc_id, revision=1, title="Fiscal Year 2026 Audit Deliverable")
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo, str(art_path))

        # 2. Load declarative workflow definition from file
        yaml_path = Path("config/workflows/document_inspection_workflow.yaml")
        assert yaml_path.exists(), "Demonstration workflow YAML file must exist"
        wf_def = engine.load_workflow_file(yaml_path)

        assert isinstance(wf_def, WorkflowDefinition)
        assert wf_def.workflow_id == "document_inspection_demonstration"
        assert len(wf_def.steps) == 4

        # 3. Execute workflow
        task = engine.execute_workflow(wf_def, inputs={"document_id": doc_id, "revision_number": 1})

        # 4. Assert task completion
        assert task.status == TaskStatus.COMPLETED
        assert task.plan is not None
        assert len(task.plan.steps) == 4

        # 5. Verify individual step outputs
        s1 = task.plan.get_step("validate_reqs")
        assert s1 is not None and s1.execution_history[-1].output["status"] == "VALID"

        s2 = task.plan.get_step("inspect_cdo_artifact")
        assert s2 is not None and s2.execution_history[-1].output["title"] == "Fiscal Year 2026 Audit Deliverable"
        assert s2.execution_history[-1].output["page_count"] == 1

        s3 = task.plan.get_step("validate_cdo_structure")
        assert s3 is not None and s3.execution_history[-1].output["validation_status"] == "PASSED"

        s4 = task.plan.get_step("generate_findings_report")
        assert s4 is not None
        rep_out = s4.execution_history[-1].output
        assert rep_out["status"] == "GENERATED"
        assert "Automated Document Quality & CDO Audit Report" in rep_out["markdown_report"]
        assert "Fiscal Year 2026 Audit Deliverable" or "validation_status" in rep_out["markdown_report"]

        # 6. Verify audit event persistence in SQLite
        events = repo.get_events(task.task_id)
        assert len(events) >= 8
        event_types = [e.event_type for e in events]
        assert "TASK_CREATED" in event_types
        assert "TASK_ACCEPTED" in event_types
        assert "STEP_STARTED" in event_types
        assert "STEP_COMPLETED" in event_types
        assert "TASK_COMPLETED" in event_types
