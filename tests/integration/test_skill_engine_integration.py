"""Integration Tests for the Declarative Skill Engine (Milestone 2F.2).

Verifies end-to-end execution of real declarative skills using registered document tools,
PermissionBroker governance, ModelGateway integration, and telemetry recording.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from docagent.agent_core.domain import Task, TaskContext, TaskObjective
from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.document_intelligence.tools.classify_document_tool import ClassifyDocumentTool
from docagent.document_intelligence.tools.export_report_tool import ExportReportTool
from docagent.document_intelligence.tools.ingest_tool import IngestDocumentTool
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.registry.registry import ModelRegistry
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.skills.adapters import ModelStepAdapter
from docagent.skills.engine import SkillEngine
from docagent.skills.models import (
    SkillDefinition,
    SkillExecutionStatus,
    SkillInputDefinition,
    SkillOutputDefinition,
    SkillStep,
    StepExecutionStatus,
)
from docagent.skills.registry import SkillRegistry
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


class TestSkillEngineIntegration:
    """Integration test suite executing declarative skills through governed subsystems."""

    @pytest.fixture
    def setup_env(self, tmp_path: Path) -> dict[str, Any]:
        workspace = tmp_path / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        artifacts_dir = workspace / "data" / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)

        db_path = workspace / "tasks.db"
        repo = SQLiteTaskRepository(str(db_path))
        events = EventRecorder(repo)

        # 1. Setup ToolRegistry with implemented tools
        tool_reg = ToolRegistry()
        tool_reg.load_from_yaml()
        tool_reg.register(IngestDocumentTool())
        tool_reg.register(ClassifyDocumentTool())
        tool_reg.register(ExportReportTool())

        # 2. Setup SubprocessRunner and Governed ToolExecutionEngine
        runner = SubprocessRunner(base_temp_dir=workspace / "runner_temp")
        engine = ToolExecutionEngine(registry=tool_reg, subprocess_runner=runner)

        # 3. Setup PermissionBroker
        policy_engine = PolicyEngine()
        approval_manager = ApprovalManager()
        broker = PermissionBroker(
            registry=tool_reg,
            policy_engine=policy_engine,
            approval_manager=approval_manager,
            tool_executor=engine,
            event_recorder=events,
        )

        # 4. Setup CapabilityCatalog
        catalog = CapabilityCatalog(auto_load_builtins=True)

        # 5. Setup SkillRegistry loading skills_registry/
        skill_reg = SkillRegistry(catalog=catalog, auto_load=True)

        # 6. Setup SkillEngine
        skill_engine = SkillEngine(
            skill_registry=skill_reg,
            capability_catalog=catalog,
            permission_broker=broker,
            event_recorder=events,
        )

        return {
            "workspace": workspace,
            "artifacts_dir": artifacts_dir,
            "events": events,
            "repo": repo,
            "skill_reg": skill_reg,
            "skill_engine": skill_engine,
            "catalog": catalog,
            "broker": broker,
        }

    def test_financial_document_analysis_dry_run(self, setup_env: dict[str, Any]) -> None:
        """Verify dry-run plan on canonical financial_document_analysis skill."""
        skill_engine: SkillEngine = setup_env["skill_engine"]

        plan = skill_engine.dry_run(
            "financial_document_analysis",
            {"document_path": "data/sample.pdf", "export_format": "json"},
        )

        assert plan.skill_id == "financial_document_analysis"
        assert plan.ordered_step_ids == ("ingest", "classify", "export_deliverable")
        assert plan.autonomy_level == AutonomyLevel.LEVEL_2
        assert len(plan.errors) == 0
        assert "ingest_document" in plan.required_capabilities
        assert "classify_document" in plan.required_capabilities
        assert "export_report" in plan.required_capabilities

    def test_end_to_end_financial_analysis_execution(self, setup_env: dict[str, Any]) -> None:
        """Verify executing the end-to-end financial_document_analysis skill."""
        workspace: Path = setup_env["workspace"]
        skill_engine: SkillEngine = setup_env["skill_engine"]
        repo: SQLiteTaskRepository = setup_env["repo"]

        # Prepare a sample test text/pdf file in workspace
        sample_file = workspace / "financial_statement.pdf"
        sample_file.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF")

        task_id = "task_skill_e2e_001"
        repo.save_task(
            Task(
                task_id=task_id,
                objective=TaskObjective(description="End-to-end financial analysis"),
                context=TaskContext(),
            )
        )
        res = skill_engine.execute_skill(
            "financial_document_analysis",
            {"document_path": str(sample_file), "export_format": "json"},
            task_id=task_id,
        )

        assert res.status == SkillExecutionStatus.COMPLETED
        assert len(res.step_results) == 3
        assert res.step_results["ingest"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["classify"].status == StepExecutionStatus.COMPLETED
        assert res.step_results["export_deliverable"].status == StepExecutionStatus.COMPLETED

        # Check outputs
        assert res.outputs["document_id"] is not None
        assert res.outputs["document_type"] is not None
        assert res.outputs["deliverable_path"] is not None

        # Verify exported report deliverable file was generated
        deliverable_path = Path(res.outputs["deliverable_path"])
        assert deliverable_path.exists()
        raw_deliverable = json.loads(deliverable_path.read_text(encoding="utf-8"))
        assert raw_deliverable["title"] == "Financial Analysis Report"

        # Check telemetry event sequence
        recorded_events = repo.get_events(task_id)
        event_types = [e.event_type for e in recorded_events]
        assert EventTypes.SKILL_STARTED in event_types
        assert EventTypes.SKILL_STEP_STARTED in event_types
        assert EventTypes.SKILL_STEP_COMPLETED in event_types
        assert EventTypes.SKILL_COMPLETED in event_types

    def test_model_gateway_step_integration(self, setup_env: dict[str, Any]) -> None:
        """Verify skill step executing local model inference via ModelGateway."""
        skill_engine: SkillEngine = setup_env["skill_engine"]
        skill_reg: SkillRegistry = setup_env["skill_reg"]

        # Setup Mock ModelGateway using authoritative config
        config_path = Path("config/models/registry.yaml")
        cap_reg = CapabilityRegistry()
        cap_reg.load_from_yaml(config_path)

        model_reg = ModelRegistry()
        model_reg.load_from_yaml(config_path)

        mock_provider = MockProviderAdapter(
            provider_name="ollama",
            default_response="Executive Summary: Strong financial solvency.",
        )

        gateway = ModelGateway(
            capability_registry=cap_reg,
            model_registry=model_reg,
            provider_adapters={"ollama": mock_provider},
        )
        skill_engine.register_adapter(ModelStepAdapter(model_gateway=gateway))

        # Register skill that invokes model:general_reasoning
        model_skill = SkillDefinition(
            skill_id="model_analysis_skill",
            name="Model Analysis Skill",
            version="1.0.0",
            description="Performs model inference step",
            inputs={"context_text": SkillInputDefinition(type="string", required=True)},
            steps=(
                SkillStep(
                    step_id="reasoning_step",
                    capability_id="model:general_reasoning",
                    parameters={
                        "prompt": "Summarize this: ${inputs.context_text}",
                        "system_prompt": "You are a senior financial analyst.",
                    },
                ),
            ),
            outputs={
                "summary": SkillOutputDefinition(source="${steps.reasoning_step.output.content}")
            },
        )
        skill_reg.register_skill(model_skill)

        task_id = "task_model_step"
        repo: SQLiteTaskRepository = setup_env["repo"]
        repo.save_task(
            Task(
                task_id=task_id,
                objective=TaskObjective(description="Model analysis step"),
                context=TaskContext(),
            )
        )

        res = skill_engine.execute_skill(
            "model_analysis_skill",
            {"context_text": "Q3 revenues grew 15%."},
            task_id=task_id,
        )

        assert res.status == SkillExecutionStatus.COMPLETED
        assert res.step_results["reasoning_step"].status == StepExecutionStatus.COMPLETED
        assert "Executive Summary: Strong financial solvency." in res.outputs["summary"]
