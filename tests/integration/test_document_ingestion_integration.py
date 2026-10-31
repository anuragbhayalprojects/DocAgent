"""Integration Tests for Governed Document Ingestion, Identification, and Subprocess Isolation."""

from pathlib import Path

from tests.fixtures.pdf_builder import create_minimal_digital_pdf, create_minimal_mixed_pdf

from docagent.agent_core.domain import (
    PlanStep,
    Task,
    TaskContext,
    TaskObjective,
    TaskPriority,
)
from docagent.agent_core.execution_loop.executor import GovernedStepExecutor
from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.document_intelligence.config import IngestionConfig
from docagent.document_intelligence.ingestion.service import DocumentIngestionService
from docagent.document_intelligence.tools.identify_tool import IdentifyFileFormatTool
from docagent.document_intelligence.tools.ingest_tool import IngestDocumentTool
from docagent.document_intelligence.tools.inspect_pdf_tool import InspectPDFTool
from docagent.document_intelligence.tools.render_page_tool import RenderPDFPageTool
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


def test_end_to_end_governed_document_pipeline(tmp_path: Path) -> None:
    """Verify end-to-end governed execution of document tools via SubprocessRunner."""
    # 1. Setup persistence and config
    repo = SQLiteTaskRepository(tmp_path / "docagent.db")
    storage_root = tmp_path / "processed"
    staging_root = tmp_path / "temp"
    config = IngestionConfig(storage_root=storage_root, staging_root=staging_root)
    ingestion_service = DocumentIngestionService(repository=repo, config=config)

    # 2. Register tools
    registry = ToolRegistry()
    registry.register(IngestDocumentTool(service=ingestion_service))
    registry.register(IdentifyFileFormatTool())
    registry.register(InspectPDFTool())
    registry.register(RenderPDFPageTool())

    # 3. Setup isolation runner and execution engine
    runner = SubprocessRunner(base_temp_dir=staging_root)
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    from docagent.agent_governance.approval.manager import ApprovalManager

    # 4. Setup governance and permission broker
    policy_engine = PolicyEngine()
    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=ApprovalManager(),
        tool_executor=engine,
        event_recorder=None,
    )

    # 5. Setup step executor
    executor = GovernedStepExecutor(permission_broker=broker)

    # 6. Create parent task
    task = Task(
        task_id="task_doc_pipeline_01",
        objective=TaskObjective(
            description="Ingest and inspect financial annual report",
            success_criteria=["Document ingested and rendered"],
        ),
        context=TaskContext(metadata={"autonomy_level": AutonomyLevel.LEVEL_1.value}),
        priority=TaskPriority.HIGH,
    )
    repo.save_task(task)

    # Prepare input sample PDF
    sample_pdf = create_minimal_digital_pdf(
        tmp_path / "sample_annual_report.pdf", text="Financial Highlights 2026"
    )

    ctx = {"task_id": task.task_id}

    # Step 1: Ingest document
    step1 = PlanStep(
        step_id="step_1_ingest",
        name="Ingest Document",
        operation="ingest_document",
        parameters={
            "source_path": str(sample_pdf),
            "original_filename": "annual_report_2026.pdf",
            "storage_root": str(storage_root),
            "db_path": str(tmp_path / "docagent.db"),
            "metadata": {"task_id": task.task_id},
        },
    )
    res1 = executor.execute(step1, ctx)
    assert res1 is not None
    out1 = res1["result"]
    stored_path = out1["document"]["storage_path"]
    doc_id = out1["document"]["document_id"]
    assert Path(stored_path).exists()

    # Verify persisted in database
    db_doc = repo.get_document(doc_id)
    assert db_doc is not None
    assert db_doc.document_id == doc_id

    # Step 2: Identify file format
    step2 = PlanStep(
        step_id="step_2_identify",
        name="Identify File Format",
        operation="identify_file_format",
        parameters={"file_path": stored_path},
    )
    res2 = executor.execute(step2, ctx)
    out2 = res2["result"]
    assert out2["detected_format"] == "pdf"
    assert out2["modality"] == "DIGITAL"

    # Step 3: Inspect PDF structure
    step3 = PlanStep(
        step_id="step_3_inspect",
        name="Inspect PDF",
        operation="inspect_pdf",
        parameters={"pdf_path": stored_path},
    )
    res3 = executor.execute(step3, ctx)
    out3 = res3["result"]
    assert out3["page_count"] == 1
    assert out3["is_encrypted"] is False

    # Step 4: Render page
    step4 = PlanStep(
        step_id="step_4_render",
        name="Render Page 1",
        operation="render_pdf_page",
        parameters={
            "pdf_path": stored_path,
            "page_number": 1,
            "dpi": 72,
            "output_dir": str(tmp_path / "renders"),
        },
    )
    res4 = executor.execute(step4, ctx)
    out4 = res4["result"]
    assert out4["width_px"] == 612
    assert out4["height_px"] == 792
    assert Path(out4["image_path"]).exists()


def test_mixed_pdf_ingestion_and_streaming(tmp_path: Path) -> None:
    """Verify ingestion and modality inspection for mixed (digital + scanned) multi-page PDF."""
    repo = SQLiteTaskRepository(tmp_path / "docagent.db")
    service = DocumentIngestionService(repository=repo)
    tool_inspect = InspectPDFTool()

    mixed_pdf = create_minimal_mixed_pdf(tmp_path / "mixed_report.pdf")
    ingest_res = service.ingest_file(mixed_pdf)

    assert ingest_res.is_duplicate is False
    stored_path = ingest_res.document.storage_path

    # Inspect
    inspection = tool_inspect.execute({"pdf_path": str(stored_path)})
    assert inspection["modality"] == "MIXED"
    assert inspection["page_count"] == 2
    assert inspection["pages"][0]["modality"] == "DIGITAL"
    assert inspection["pages"][1]["modality"] == "SCANNED"
