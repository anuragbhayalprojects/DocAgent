"""End-to-End Integration Tests for Phase 2C Document Understanding & CDO Pipeline."""

from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
)

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_core.permissions.models import (
    PermissionCheckRequest,
    PermissionDecision,
)
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.engine import PolicyEngine
from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
)
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.document_intelligence.tools.build_cdo_tool import BuildCDOTool
from docagent.document_intelligence.tools.classify_document_tool import ClassifyDocumentTool
from docagent.document_intelligence.tools.extract_entities_tool import ExtractEntitiesTool
from docagent.document_intelligence.tools.identify_sections_tool import IdentifySectionsTool
from docagent.document_intelligence.tools.validate_cdo_tool import ValidateCDOTool
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry


def test_end_to_end_cdo_pipeline_and_persistence(tmp_path: Path) -> None:
    """Verify complete understanding pipeline: PDF -> extraction -> CDO -> JSON & SQLite."""
    # 1. Create a rich digital document
    doc_text = (
        "1. Executive Summary\n"
        "Global Horizon Technologies Ltd is a wholly owned subsidiary of Vertex Corporation LLC.\n"
        "The Integrated Annual Report 2024 was presented to the board.\n"
        "Total revenue reached USD 150 million, up 22.5% from previous year.\n"
        "Filing date was 31 March 2024 as per SEBI regulations.\n"
    )
    pdf_path = create_minimal_digital_pdf(tmp_path / "annual_report_filing.pdf", text=doc_text)

    # 2. Setup SQLite repository and Understanding service
    db_path = tmp_path / "test_docagent.db"
    repo = SQLiteTaskRepository(db_path)
    artifacts_dir = tmp_path / "cdos"

    service = DocumentUnderstandingService(
        repository=repo,
        artifacts_dir=artifacts_dir,
    )

    # 3. Process document into CDO
    cdo = service.process_document(file_path=pdf_path, document_id="doc_int_test_001")

    assert isinstance(cdo, CanonicalDocumentObject)
    assert cdo.document_id == "doc_int_test_001"
    assert cdo.total_pages == 1
    assert cdo.identity.original_filename == "annual_report_filing.pdf"

    # 4. Classification verification
    assert cdo.classification.primary_label.document_type == "annual_report"
    assert cdo.classification.primary_label.confidence >= 0.50

    # 5. Structure verification
    assert len(cdo.structure.sections) >= 1
    assert "1. Executive Summary" in cdo.structure.sections[0].title

    # 6. Entities and relationships verification
    entity_names = {e.name for e in cdo.entities}
    assert any("Global Horizon" in n for n in entity_names)
    assert any("Vertex Corporation" in n for n in entity_names)
    assert any("SEBI" in n or "Securities and Exchange" in n for n in entity_names)

    # Explicit relationship extracted
    assert len(cdo.relationships) == 1
    assert cdo.relationships[0].relation_type == "subsidiary_of"

    # 7. Values verification
    monetary_vals = [v for v in cdo.values if v.value_type == "monetary"]
    assert len(monetary_vals) >= 1
    assert monetary_vals[0].normalized_value == 150_000_000.0  # 150 million
    assert monetary_vals[0].currency == "USD"

    pct_vals = [v for v in cdo.values if v.value_type == "percentage"]
    assert len(pct_vals) >= 1
    assert pct_vals[0].normalized_value == 22.5

    # 8. Layered validation verification
    assert cdo.validation_report is not None
    assert cdo.validation_report.is_valid is True
    assert cdo.validation_report.failed_checks == 0

    # 9. Artifact file persistence verification
    artifact_file = artifacts_dir / "doc_int_test_001.json"
    assert artifact_file.exists()
    assert artifact_file.stat().st_size > 500

    # 10. SQLite relational record verification
    db_record = repo.get_canonical_document_by_doc_id("doc_int_test_001")
    assert db_record is not None
    assert db_record.document_id == "doc_int_test_001"
    assert db_record.document_type == "financial.annual_report"
    assert db_record.entity_count >= 2
    assert db_record.value_count >= 2

    # 11. Recovery / retrieval verification
    reloaded_cdo = service.get_canonical_document("doc_int_test_001")
    assert reloaded_cdo is not None
    assert reloaded_cdo.document_id == cdo.document_id
    assert reloaded_cdo.metadata.title == cdo.metadata.title
    assert len(reloaded_cdo.entities) == len(cdo.entities)


def test_governed_tools_execution_and_registry(tmp_path: Path) -> None:
    """Verify governed tools integrate cleanly with ToolRegistry and PermissionBroker."""
    pdf_path = create_minimal_digital_pdf(
        tmp_path / "sha_sample.pdf",
        text=(
            "1. Definitions and Parties\n"
            "This Shareholders Agreement (SHA) is entered into between Acme Corp and Beta LLC.\n"
            "Section 1.1 Scope\n"
            "The total subscription amount is USD 10 million.\n"
        ),
    )

    db_path = str(tmp_path / "tools_test.db")
    artifacts_dir = tmp_path / "tool_cdos"

    repo = SQLiteTaskRepository(db_path)
    service = DocumentUnderstandingService(repository=repo, artifacts_dir=artifacts_dir)

    # 1. Instantiate tools
    classify_tool = ClassifyDocumentTool()
    sections_tool = IdentifySectionsTool()
    entities_tool = ExtractEntitiesTool()
    build_cdo_tool = BuildCDOTool(service=service)
    validate_cdo_tool = ValidateCDOTool(service=service)

    # 2. Register tools into ToolRegistry
    registry = ToolRegistry()
    registry.register(classify_tool)
    registry.register(sections_tool)
    registry.register(entities_tool)
    registry.register(build_cdo_tool)
    registry.register(validate_cdo_tool)

    assert registry.get_tool("classify_document") is not None
    assert registry.get_tool("identify_sections") is not None
    assert registry.get_tool("extract_entities_and_values") is not None
    assert registry.get_tool("construct_canonical_document") is not None
    assert registry.get_tool("validate_canonical_document") is not None

    # 3. Test PermissionBroker authorization
    runner = SubprocessRunner(base_temp_dir=tmp_path / "staging")
    policy_engine = PolicyEngine()
    broker = PermissionBroker(
        registry=registry,
        policy_engine=policy_engine,
        approval_manager=ApprovalManager(),
        tool_executor=ToolExecutionEngine(registry=registry, subprocess_runner=runner),
        event_recorder=None,
    )
    req = PermissionCheckRequest(
        task_id="task_001",
        step_id="step_001",
        tool_id="construct_canonical_document",
        parameters={"file_path": str(pdf_path), "document_id": "doc_tool_perm_001"},
    )
    perm_res = broker.evaluate_and_execute(req)
    assert perm_res.decision == PermissionDecision.ALLOW
    assert perm_res.executed is True
    assert perm_res.output is not None

    # 4. Execute classify_document tool
    cls_res = classify_tool.execute({"file_path": str(pdf_path), "document_id": "doc_tool_001"})
    assert cls_res["primary_label"]["document_type"] == "shareholders_agreement"

    # 5. Execute identify_sections tool
    sec_res = sections_tool.execute({"file_path": str(pdf_path)})
    assert sec_res["section_count"] >= 1
    assert sec_res["clause_count"] >= 1

    # 6. Execute extract_entities_and_values tool
    ent_res = entities_tool.execute({"file_path": str(pdf_path)})
    assert ent_res["entity_count"] >= 2
    assert ent_res["value_count"] >= 1

    # 7. Execute construct_canonical_document tool
    cdo_res = build_cdo_tool.execute(
        {
            "file_path": str(pdf_path),
            "document_id": "doc_tool_cdo_001",
            "db_path": db_path,
        }
    )
    assert cdo_res["document_id"] == "doc_tool_cdo_001"
    assert cdo_res["validation_status"] == "valid"

    # 8. Execute validate_canonical_document tool
    val_res = validate_cdo_tool.execute({"document_id": "doc_tool_cdo_001"})
    assert val_res["overall_status"] == "valid"
    assert val_res["failed_checks"] == 0
