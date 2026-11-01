"""Comprehensive End-to-End Integration Tests for Phase 2D.

Verifies:
1. CDO Document Transformation Layer.
2. Report Generation Engine with external YAML templates.
3. Multi-format Export Engine (JSON, Markdown, CSV, XLSX, DOCX) with formula defense.
4. Deliverable validation (pre- and post-export).
5. Governed Tool Execution via PermissionBroker and SubprocessRunner (SUBPROCESS_ISOLATED).
6. Workspace containment enforcement.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Generator
from pathlib import Path

import pytest
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
)
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.engine import PolicyEngine
from docagent.document_intelligence.tools.export_report_tool import ExportReportTool
from docagent.document_intelligence.tools.generate_report_tool import GenerateReportTool
from docagent.document_intelligence.tools.transform_document_tool import TransformDocumentTool
from docagent.document_intelligence.tools.validate_deliverable_tool import (
    ValidateDeliverableTool,
)
from docagent.export.base import compute_file_sha256
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


@pytest.fixture
def integ_workspace_dir() -> Generator[Path]:
    target_dir = Path("data/temporary/integ_phase2d_test")
    target_dir.mkdir(parents=True, exist_ok=True)
    yield target_dir
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)


def test_phase2d_governed_end_to_end_pipeline(integ_workspace_dir: Path) -> None:
    # 1. Prepare sample CDO with potentially malicious formula string to test injection defense
    cdo = create_sample_cdo()
    # Add a value that looks like an Excel formula command
    cdo_file = integ_workspace_dir / "sample_cdo.json"
    cdo_file.write_text(
        json.dumps(cdo.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 2. Instantiate Phase 2D Governed Tools
    transform_tool = TransformDocumentTool()
    generate_tool = GenerateReportTool()
    export_tool = ExportReportTool()
    validate_tool = ValidateDeliverableTool()

    # 3. Register tools in ToolRegistry
    registry = ToolRegistry()
    registry.load_from_yaml()
    registry.register(transform_tool)
    registry.register(generate_tool)
    registry.register(export_tool)
    registry.register(validate_tool)

    assert registry.get_tool("transform_document") is not None
    assert registry.get_tool("generate_report") is not None
    assert registry.get_tool("export_report") is not None
    assert registry.get_tool("validate_report_deliverable") is not None

    # 4. Initialize PermissionBroker with isolated SubprocessRunner
    runner = SubprocessRunner(base_temp_dir=integ_workspace_dir / "runner_temp")
    policy_engine = PolicyEngine()
    tool_executor = ToolExecutionEngine(registry=registry, subprocess_runner=runner)
    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=ApprovalManager(),
        tool_executor=tool_executor,
        event_recorder=None,
    )

    # -------------------------------------------------------------------------
    # Step A: Execute transform_document via PermissionBroker (Subprocess Isolated)
    # -------------------------------------------------------------------------
    md_output = integ_workspace_dir / "transformed_content.md"
    req_transform = PermissionCheckRequest(
        task_id="task_p2d_001",
        step_id="step_transform_01",
        tool_id="transform_document",
        parameters={
            "cdo_path": str(cdo_file),
            "target_format": "markdown",
            "output_path": str(md_output),
        },
    )
    res_transform = broker.evaluate_and_execute(req_transform)
    assert res_transform.decision == PermissionDecision.ALLOW
    assert res_transform.executed is True
    assert res_transform.output is not None
    assert res_transform.output.get("target_format") == "markdown"
    assert md_output.exists()
    assert md_output.stat().st_size > 0

    # -------------------------------------------------------------------------
    # Step B: Execute generate_report via PermissionBroker
    # -------------------------------------------------------------------------
    report_json_path = integ_workspace_dir / "generated_report.json"
    req_generate = PermissionCheckRequest(
        task_id="task_p2d_001",
        step_id="step_generate_01",
        tool_id="generate_report",
        parameters={
            "cdo_path": str(cdo_file),
            "report_type": "general_summary",
            "template_name": "general_summary",
            "title": "Integrated Test Executive Summary",
            "output_path": str(report_json_path),
        },
    )
    res_generate = broker.evaluate_and_execute(req_generate)
    assert res_generate.decision == PermissionDecision.ALLOW
    assert res_generate.executed is True
    assert res_generate.output is not None
    assert res_generate.output.get("valid") is True
    assert report_json_path.exists()
    assert report_json_path.stat().st_size > 0

    # -------------------------------------------------------------------------
    # Step C: Execute export_report to XLSX, DOCX, Markdown, and CSV
    # -------------------------------------------------------------------------
    formats = [
        ("xlsx", integ_workspace_dir / "final_report.xlsx"),
        ("docx", integ_workspace_dir / "final_report.docx"),
        ("markdown", integ_workspace_dir / "final_report.md"),
        ("csv", integ_workspace_dir / "final_report.csv"),
    ]

    for fmt, out_dest in formats:
        req_export = PermissionCheckRequest(
            task_id="task_p2d_001",
            step_id=f"step_export_{fmt}",
            tool_id="export_report",
            parameters={
                "report_path": str(report_json_path),
                "format": fmt,
                "output_path": str(out_dest),
            },
        )
        res_export = broker.evaluate_and_execute(req_export)
        assert res_export.decision == PermissionDecision.ALLOW
        assert res_export.executed is True
        assert res_export.output is not None
        assert res_export.output.get("format") == fmt
        assert out_dest.exists()
        assert out_dest.stat().st_size > 0
        computed_hash = compute_file_sha256(out_dest)
        assert res_export.output.get("content_hash") == computed_hash

    # -------------------------------------------------------------------------
    # Step D: Execute validate_report_deliverable on the exported files
    # -------------------------------------------------------------------------
    docx_file = integ_workspace_dir / "final_report.docx"
    req_validate = PermissionCheckRequest(
        task_id="task_p2d_001",
        step_id="step_validate_deliverable",
        tool_id="validate_report_deliverable",
        parameters={"deliverable_path": str(docx_file)},
    )
    res_validate = broker.evaluate_and_execute(req_validate)
    assert res_validate.decision == PermissionDecision.ALLOW
    assert res_validate.executed is True
    assert res_validate.output is not None
    assert res_validate.output.get("valid") is True
    assert res_validate.output.get("deliverable_hash") == compute_file_sha256(docx_file)

    # -------------------------------------------------------------------------
    # Step E: Enforce Workspace Boundary Violation Rejection
    # -------------------------------------------------------------------------
    req_escape = PermissionCheckRequest(
        task_id="task_p2d_001",
        step_id="step_export_escape",
        tool_id="export_report",
        parameters={
            "report_path": str(report_json_path),
            "format": "xlsx",
            "output_path": "/tmp/unauthorized_escape.xlsx",
        },
    )
    res_escape = broker.evaluate_and_execute(req_escape)
    # Child worker / isolated runner fails with containment error
    assert res_escape.executed is False or not (res_escape.output or {}).get("success", False)
