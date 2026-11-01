"""Integration tests for Governed Document Extraction and Subprocess Isolation (Phase 2B)."""

from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_structured_digital_pdf,
)

from docagent.agent_core.domain import (
    PlanStep,
    Task,
    TaskContext,
    TaskObjective,
    TaskPriority,
)
from docagent.agent_core.execution_loop.executor import GovernedStepExecutor
from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.engine import PolicyEngine
from docagent.document_intelligence.config import ExtractionConfig
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.tools.extract_document_tool import ExtractDocumentTool
from docagent.document_intelligence.tools.extract_tables_tool import ExtractTableDataTool
from docagent.document_intelligence.tools.parse_tool import ParseDigitalPDFTool
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


def test_end_to_end_governed_extraction_pipeline(tmp_path: Path) -> None:
    """Verify governed execution of extraction tools via Broker and SubprocessRunner."""
    # 1. Setup repository and configuration
    repo = SQLiteTaskRepository(tmp_path / "docagent.db")
    staging_root = tmp_path / "temp"
    extractions_dir = tmp_path / "artifacts" / "extractions"
    figures_dir = tmp_path / "artifacts" / "figures"

    config = ExtractionConfig(
        output_artifacts_dir=extractions_dir,
        figures_artifacts_dir=figures_dir,
    )
    service = DocumentExtractionService(
        config=config,
        repository=repo,
        ocr_adapter=MockOCRAdapter(),
    )

    # 2. Register tools in registry
    registry = ToolRegistry()
    registry.register(ParseDigitalPDFTool())
    registry.register(ExtractTableDataTool())
    registry.register(ExtractDocumentTool(service=service))

    # 3. Setup subprocess isolation runner and execution engine
    runner = SubprocessRunner(base_temp_dir=staging_root)
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    # 4. Setup governance and permission broker
    policy_engine = PolicyEngine()
    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=ApprovalManager(),
        tool_executor=engine,
        event_recorder=None,
    )

    # 5. Create synthetic test document
    doc_path = tmp_path / "structured_report.pdf"
    create_structured_digital_pdf(doc_path)

    # 6. Create Governed Task and Step
    task = Task(
        objective=TaskObjective(
            description="Extract text, tables, and layout from structured report",
            success_criteria=["Extraction succeeds with tables and text blocks preserved"],
        ),
        priority=TaskPriority.NORMAL,
        context=TaskContext(metadata={"workspace_root": str(tmp_path)}),
    )
    repo.save_task(task)

    step = PlanStep(
        step_id="step_extract_doc",
        name="Execute Full Document Extraction",
        operation="extract_document",
        parameters={
            "file_path": str(doc_path),
            "document_id": "extracted_doc_integration_01",
            "db_path": str(tmp_path / "docagent.db"),
        },
    )

    executor = GovernedStepExecutor(permission_broker=broker)

    # 7. Execute step via GovernedStepExecutor in isolated subprocess
    output = executor.execute(step, {"task_id": task.task_id, "workspace_root": str(tmp_path)})

    assert output is not None
    tool_res = output.get("result", {})
    assert tool_res["document_id"] == "extracted_doc_integration_01"
    assert tool_res["status"] == "success"
    assert tool_res["page_count"] == 2
    assert tool_res["total_blocks"] > 0
    assert tool_res["total_tables"] >= 1

    # Verify output artifact file on disk
    artifact_file = Path(tool_res["artifact_path"])
    assert artifact_file.exists()

    # Verify SQLite persistence
    record = repo.get_document_extraction_by_doc_id("extracted_doc_integration_01")
    assert record is not None
    assert record.page_count == 2
    assert record.total_tables >= 1


def test_governed_parse_digital_pdf_subprocess(tmp_path: Path) -> None:
    """Verify parse_digital_pdf executes cleanly inside an isolated worker process."""
    doc_path = tmp_path / "digital_simple.pdf"
    create_minimal_digital_pdf(doc_path, text="Isolated Worker Digital Text")

    registry = ToolRegistry()
    registry.register(ParseDigitalPDFTool())

    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    policy_engine = PolicyEngine()
    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=ApprovalManager(),
        tool_executor=engine,
        event_recorder=None,
    )

    task = Task(
        objective=TaskObjective(
            description="Parse digital PDF",
            success_criteria=["Parsed text retrieved"],
        ),
        context=TaskContext(metadata={"workspace_root": str(tmp_path)}),
    )
    step = PlanStep(
        step_id="step_parse_1",
        name="Parse Digital PDF Page",
        operation="parse_digital_pdf",
        parameters={"pdf_path": str(doc_path), "page_number": 1},
    )

    repo = SQLiteTaskRepository(tmp_path / "docagent.db")
    repo.save_task(task)

    executor = GovernedStepExecutor(permission_broker=broker)
    output = executor.execute(step, {"task_id": task.task_id, "workspace_root": str(tmp_path)})

    assert output is not None
    tool_res = output.get("result", {})
    assert tool_res["page_number"] == 1
    assert any("Isolated Worker Digital Text" in b["text"] for b in tool_res["blocks"])
