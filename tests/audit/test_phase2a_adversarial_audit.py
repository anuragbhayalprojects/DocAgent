"""
DocAgent Phase 2A Independent Adversarial Audit & Verification Probe.

Audits:
1. AgentCore Integration & Architecture Reuse (Zero duplicate loops/runtimes)
2. Workflow Schema Contracts & DAG Compiler Validation (Cycle detection, duplicate IDs, nested refs)
3. Step Registry & Security Boundary (No eval/exec, sandboxing, condition expressions)
4. Execution Lifecycle & Failure Handling (Retries, timeouts, skipping, resumption, skip-dependents)
5. CDO v1.2 Integration & Lineage Integrity (Immutable revisions, parent hashing)
6. Persistence Integrity & Crash Recovery (Staging artifact promotion, orphan reconciliation)
"""

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import time
from typing import Any
import pytest
from pydantic import ValidationError

from docagent.agent_core.domain import PlanStep, StepStatus, Task, TaskObjective, TaskPlan, TaskStatus
from docagent.agent_core.runtime.runtime import AgentRuntime
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.document_intelligence.canonical_document.models import (
    CDO_PROCESSING_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    EvidenceFragment,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionStatus,
)
from docagent.persistence.repository import CanonicalDocumentRecord
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.workflows.compiler import DAGCompiler, WorkflowCompilationError
from docagent.workflows.contracts import (
    CapabilityClassification,
    FailureAction,
    FailurePolicy,
    RetryPolicy,
    SideEffectClassification,
    StepDefinition,
    StepRegistration,
    TimeoutPolicy,
    WorkflowDefinition,
)
from docagent.workflows.execution import (
    GovernedWorkflowStepExecutor,
    WorkflowEngine,
    WorkflowExecutionContext,
)
from docagent.workflows.registry import DuplicateStepRegistrationError, StepRegistry
from docagent.workflows.steps.builtins import register_builtin_steps


def make_test_cdo(document_id: str, revision: int = 1, title: str = "Test Audit Document") -> CanonicalDocumentObject:
    """Helper to create a valid native CDO v1.2."""
    frag = EvidenceFragment(
        evidence_id=f"doc:{document_id}#p1_frag_1",
        page_number=1,
        raw_text=title,
        bbox=BoundingBox(l=50.0, b=700.0, r=400.0, t=720.0),
        extraction_method="native_pdf",
        processor_name="pdfium",
        processor_version="1.0.0",
        confidence=0.99,
    )
    page = CDOPage(
        page_number=1,
        width_pts=612.0,
        height_pts=792.0,
        sequence_element_ids=(frag.evidence_id,),
    )
    section = DocumentSection(
        section_id="sec_1",
        title=title,
        level=1,
        page_range=(1, 1),
        page_number=1,
        block_ids=(frag.evidence_id,),
    )
    return CanonicalDocumentObject(
        identity=DocumentIdentity(
            document_id=document_id,
            original_filename=f"{document_id}.pdf",
            content_hash="c" * 64,
            mime_type="application/pdf",
            detected_format="pdf",
            file_size_bytes=1024,
            storage_ref=f"data/raw/{document_id}.pdf",
            schema_version=CDO_SCHEMA_VERSION,
            processing_version=CDO_PROCESSING_VERSION,
            overall_status=ExtractionStatus.SUCCESS,
        ),
        metadata=DocumentMetadata(title=title),
        evidence=CDOSourceEvidence(fragments=(frag,)),
        reconstruction=CDOReconstructedDocument(pages=(page,), sections=(section,)),
        derived_data=CDODerivedData(),
        interpretation=CDOInterpretation(
            classification=DocumentClassification(
                primary_label=ClassificationLabel(
                    taxonomy_id="general", domain="general", document_type="doc", confidence=1.0
                )
            )
        ),
        revision_number=revision,
        parent_cdo_hash="parent_hash" if revision > 1 else None,
    )


@pytest.fixture
def audit_env(tmp_path: Path):
    db_path = tmp_path / "audit_test.db"
    artifacts_dir = tmp_path / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    repo = SQLiteTaskRepository(db_path=db_path)
    registry = StepRegistry()
    register_builtin_steps(registry)

    compiler = DAGCompiler(step_registry=registry)
    engine = WorkflowEngine(
        task_repository=repo,
        step_registry=registry,
    )

    return {
        "db_path": db_path,
        "artifacts_dir": artifacts_dir,
        "repo": repo,
        "task_manager": engine.task_manager,
        "registry": registry,
        "compiler": compiler,
        "engine": engine,
    }


# =========================================================================
# Workstream A: AgentCore Architecture & Reuse
# =========================================================================

def test_workflow_engine_delegates_to_agent_core_and_records_events(audit_env) -> None:
    """Audit Probe: Verify WorkflowEngine uses AgentRuntime, TaskManager and TaskPlan DAG."""
    engine = audit_env["engine"]
    repo = audit_env["repo"]

    wf = WorkflowDefinition(
        workflow_id="wf_audit_agent_core",
        name="Agent Core Delegation Test",
        steps=[
            StepDefinition(
                step_id="step1",
                step_type="validate_input",
                inputs={"data": {"doc_key": "123"}, "required_keys": ["flag"]},
            ),
        ],
    )

    task = engine.execute_workflow(wf, inputs={"flag": True})
    assert task.status == TaskStatus.COMPLETED

    # Verify task was created and tracked by TaskManager / SQLiteTaskRepository
    loaded_task = repo.get_task(task.task_id)
    assert loaded_task is not None
    assert loaded_task.plan is not None
    assert len(loaded_task.plan.steps) == 1
    assert loaded_task.plan.steps[0].status == StepStatus.COMPLETED

    # Verify standard AgentCore TaskEvents were emitted and recorded
    events = repo.get_events(task.task_id)
    event_types = [e.event_type for e in events]
    assert "TASK_CREATED" in event_types
    assert "STEP_COMPLETED" in event_types


# =========================================================================
# Workstream B: Workflow Contracts & DAG Compiler Validation
# =========================================================================

def test_compiler_detects_cycles_and_self_dependencies(audit_env) -> None:
    """Audit Probe: DAG compiler must catch direct cycles and self dependencies."""
    compiler = audit_env["compiler"]

    # 1. Self dependency
    wf_self = WorkflowDefinition(
        workflow_id="wf_self_dep",
        name="Self Dep",
        steps=[
            StepDefinition(step_id="step1", step_type="validate_input", dependencies=["step1"]),
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="cannot depend on itself"):
        compiler.compile(wf_self)

    # 2. Cycle A -> B -> A
    wf_cycle = WorkflowDefinition(
        workflow_id="wf_cycle",
        name="Cycle Test",
        steps=[
            StepDefinition(step_id="stepA", step_type="validate_input", dependencies=["stepB"]),
            StepDefinition(step_id="stepB", step_type="validate_input", dependencies=["stepA"]),
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="Circular dependency detected"):
        compiler.compile(wf_cycle)


def test_compiler_rejects_duplicate_step_ids(audit_env) -> None:
    """Audit Probe: Duplicate step IDs must be rejected by DAGCompiler."""
    compiler = audit_env["compiler"]

    wf_dup = WorkflowDefinition(
        workflow_id="wf_dup",
        name="Duplicate Steps",
        steps=[
            StepDefinition(step_id="dup_step", step_type="validate_input"),
            StepDefinition(step_id="dup_step", step_type="validate_input"),
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="Duplicate step ID"):
        compiler.compile(wf_dup)


def test_compiler_deterministic_topological_sort(audit_env) -> None:
    """Audit Probe: Independent nodes must be sorted deterministically by ID."""
    compiler = audit_env["compiler"]

    wf = WorkflowDefinition(
        workflow_id="wf_sort",
        name="Sort Test",
        steps=[
            StepDefinition(step_id="zeta", step_type="validate_input"),
            StepDefinition(step_id="alpha", step_type="validate_input"),
            StepDefinition(step_id="gamma", step_type="validate_input"),
            StepDefinition(step_id="beta", step_type="validate_input"),
        ],
    )

    compiled1 = compiler.compile(wf)
    compiled2 = compiler.compile(wf)

    assert list(compiled1.execution_order) == ["alpha", "beta", "gamma", "zeta"]
    assert compiled2.execution_order == compiled1.execution_order


def test_audit_finding_nested_parameter_validation_gap(audit_env) -> None:
    """
    Audit Finding 2 Reproduction:
    DAGCompiler._validate_parameter_references only inspects top-level s.inputs.values().
    When an undeclared step reference is nested inside a dictionary, the compiler does NOT
    detect it, allowing undeclared dependencies through compile time.
    """
    compiler = audit_env["compiler"]

    # Top-level reference to undeclared step is caught:
    wf_top = WorkflowDefinition(
        workflow_id="wf_top_ref",
        name="Top Ref",
        steps=[
            StepDefinition(
                step_id="step1",
                step_type="validate_input",
                inputs={"param": "${steps.ghost_step.outputs.data}"},
                dependencies=[],  # Does NOT declare ghost_step
            ),
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="references output from unknown step"):
        compiler.compile(wf_top)

    # BUT nested reference inside a dict passes compiler without error:
    wf_nested = WorkflowDefinition(
        workflow_id="wf_nested_ref",
        name="Nested Ref",
        steps=[
            StepDefinition(
                step_id="step1",
                step_type="validate_input",
                inputs={"config": {"param": "${steps.ghost_step.outputs.data}"}},
                dependencies=[],  # Does NOT declare ghost_step
            ),
        ],
    )
    # This succeeds at compile time despite referencing unknown step 'ghost_step'
    compiled_nested = compiler.compile(wf_nested)
    assert compiled_nested is not None
    # Verifies Finding 2: Nested parameter validation is missing at compile time!


# =========================================================================
# Workstream C: Step Registry & Security Boundary
# =========================================================================

def test_registry_blocks_arbitrary_code_and_unregistered_steps(audit_env) -> None:
    """Audit Probe: Engine must reject unregistered step types during compilation."""
    compiler = audit_env["compiler"]

    wf_malicious = WorkflowDefinition(
        workflow_id="wf_bad_type",
        name="Malicious Step",
        steps=[
            StepDefinition(
                step_id="exploit",
                step_type="os.system",
                inputs={"cmd": "whoami"},
            ),
        ],
    )
    with pytest.raises(WorkflowCompilationError, match="references unregistered step_type"):
        compiler.compile(wf_malicious)


def test_audit_finding_condition_evaluator_expression_gap(audit_env) -> None:
    """
    Audit Finding 1 Reproduction:
    Workflow condition evaluation in GovernedWorkflowStepExecutor only checks:
    resolved_cond in (False, 'False', 'false', 0, '0').
    It does not evaluate binary comparisons like '${steps.gate.outputs.decision} == \"ESCALATE\"'.
    Thus 'PASS == \"ESCALATE\"' evaluates truthy and the step is NOT skipped.
    """
    engine = audit_env["engine"]
    registry = audit_env["registry"]

    def decision_maker(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        return {"decision": "PASS"}

    def escalate_action(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        return {"escalated": True}

    registry.register(
        StepRegistration(
            step_type="decision_step",
            version="1.0.0",
            description="Decision",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=decision_maker,
        )
    )
    registry.register(
        StepRegistration(
            step_type="escalate_step",
            version="1.0.0",
            description="Escalate",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=escalate_action,
        )
    )

    wf = WorkflowDefinition(
        workflow_id="wf_comparison_condition",
        name="Condition Expression Probe",
        steps=[
            StepDefinition(step_id="gate", step_type="decision_step"),
            StepDefinition(
                step_id="escalate",
                step_type="escalate_step",
                condition="${steps.gate.outputs.decision} == 'ESCALATE'",
                dependencies=["gate"],
            ),
        ],
    )

    task = engine.execute_workflow(wf)
    assert task.status == TaskStatus.COMPLETED

    escalate_step = task.plan.get_step("escalate")
    assert escalate_step is not None
    # Because 'PASS == \"ESCALATE\"' is a non-empty string and not in (False, 'False', '0'),
    # it was executed rather than SKIPPED!
    assert escalate_step.status == StepStatus.COMPLETED  # Proves Finding 1!


# =========================================================================
# Workstream D: Execution Lifecycle & Failure Handling
# =========================================================================

def test_step_skipping_with_direct_boolean_flag(audit_env) -> None:
    """Audit Probe: Direct boolean condition skipping transitions step to SKIPPED."""
    engine = audit_env["engine"]
    registry = audit_env["registry"]

    def dummy_action(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        return {"executed": True}

    registry.register(
        StepRegistration(
            step_type="dummy_probe",
            version="1.0.0",
            description="Dummy",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=dummy_action,
        )
    )

    wf = WorkflowDefinition(
        workflow_id="wf_direct_bool_skip",
        name="Direct Bool Skip",
        steps=[
            StepDefinition(
                step_id="opt_step",
                step_type="dummy_probe",
                condition="${inputs.enable_feature}",
            ),
        ],
    )

    task = engine.execute_workflow(wf, inputs={"enable_feature": False})
    assert task.status == TaskStatus.COMPLETED

    opt_step = task.plan.get_step("opt_step")
    assert opt_step is not None
    assert opt_step.status == StepStatus.SKIPPED


def test_step_timeout_enforcement(audit_env) -> None:
    """Audit Probe: Governed executor enforces step timeout and fails execution."""
    engine = audit_env["engine"]
    registry = audit_env["registry"]

    def slow_action(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        time.sleep(0.3)
        return {"done": True}

    registry.register(
        StepRegistration(
            step_type="slow_probe",
            version="1.0.0",
            description="Slow",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=slow_action,
        )
    )

    wf = WorkflowDefinition(
        workflow_id="wf_timeout",
        name="Timeout Probe",
        steps=[
            StepDefinition(
                step_id="slow1",
                step_type="slow_probe",
                timeout_seconds=0.05,
                retry_policy=RetryPolicy(max_retries=0),
            ),
        ],
    )

    task = engine.execute_workflow(wf)
    assert task.status == TaskStatus.FAILED
    step = task.plan.get_step("slow1")
    assert step is not None
    assert step.status == StepStatus.FAILED
    assert step.execution_history[-1].error is not None
    assert step.execution_history[-1].error.code == "STEP_TIMEOUT"
    assert "deadline" in step.execution_history[-1].error.message.lower()


def test_audit_finding_skip_dependents_policy_behavior(audit_env) -> None:
    """
    Audit Finding 3 Reproduction:
    FailureAction.SKIP_DEPENDENTS is declared in contracts.py, but when a step fails,
    AgentRuntime marks the step FAILED and dependent steps cannot run (DEPENDENCY_DEADLOCK),
    failing the entire task rather than skipping downstream and completing independent branches.
    """
    engine = audit_env["engine"]
    registry = audit_env["registry"]

    def failing_action(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        raise RuntimeError("Non-critical failure")

    def ok_action(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
        return {"success": True}

    registry.register(
        StepRegistration(
            step_type="failing_probe",
            version="1.0.0",
            description="Failing",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=failing_action,
        )
    )
    registry.register(
        StepRegistration(
            step_type="ok_probe",
            version="1.0.0",
            description="OK",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            handler=ok_action,
        )
    )

    wf = WorkflowDefinition(
        workflow_id="wf_skip_dependents_probe",
        name="Skip Dependents Probe",
        steps=[
            StepDefinition(
                step_id="failing_step",
                step_type="failing_probe",
                on_failure=FailureAction.SKIP_DEPENDENTS,
                retry_policy=RetryPolicy(max_retries=0),
            ),
            StepDefinition(
                step_id="dependent_step",
                step_type="ok_probe",
                dependencies=["failing_step"],
            ),
        ],
    )

    task = engine.execute_workflow(wf)
    # Currently fails the workflow rather than skipping dependent steps
    assert task.status == TaskStatus.FAILED
    assert task.plan.get_step("failing_step").status == StepStatus.FAILED
    assert task.plan.get_step("dependent_step").status == StepStatus.PENDING


# =========================================================================
# Workstream E: CDO Integration & Lineage Integrity
# =========================================================================

def test_cdo_inspection_and_immutable_transformation_lineage(audit_env) -> None:
    """Audit Probe: CDO transformation preserves revision 1 and creates immutable revision 2."""
    engine = audit_env["engine"]
    repo = audit_env["repo"]
    artifacts_dir = audit_env["artifacts_dir"]

    # 1. Save original CDO v1.2 revision 1
    cdo1 = make_test_cdo("doc_lineage_audit", revision=1)
    art1_path = artifacts_dir / "doc_lineage_audit_r1.json"
    repo.save_cdo_artifact(cdo1, artifact_path=str(art1_path))

    wf = WorkflowDefinition(
        workflow_id="wf_cdo_audit_lineage",
        name="CDO Lineage Workflow",
        steps=[
            StepDefinition(
                step_id="inspect",
                step_type="inspect_cdo",
                inputs={"document_id": "doc_lineage_audit"},
            ),
            StepDefinition(
                step_id="transform",
                step_type="transform_cdo",
                inputs={
                    "document_id": "doc_lineage_audit",
                    "title_update": "Updated Audit Title",
                },
                dependencies=["inspect"],
            ),
        ],
    )

    task = engine.execute_workflow(wf, inputs={"document_id": "doc_lineage_audit"})
    assert task.status == TaskStatus.COMPLETED

    # Verify original revision 1 still exists in repository and was not mutated
    loaded_rev1 = repo.load_cdo_artifact("doc_lineage_audit", revision_number=1)
    assert loaded_rev1 is not None
    assert loaded_rev1.revision_number == 1
    assert loaded_rev1.metadata.title == "Test Audit Document"

    # Verify new revision 2 was saved with valid lineage
    loaded_rev2 = repo.load_cdo_artifact("doc_lineage_audit", revision_number=2)
    assert loaded_rev2 is not None
    assert loaded_rev2.revision_number == 2
    assert loaded_rev2.metadata.title == "Updated Audit Title"
    assert loaded_rev2.parent_cdo_hash == loaded_rev1.compute_content_hash()


# =========================================================================
# Workstream F: Persistence Hardening & Crash Recovery
# =========================================================================

def test_unpromoted_committed_staging_file_recovers_after_expiration(audit_env) -> None:
    """Audit Probe: Section 2B guarantee - committed staging file past 300s is recovered, not deleted."""
    repo = audit_env["repo"]
    artifacts_dir = audit_env["artifacts_dir"]

    cdo = make_test_cdo("doc_crash_audit_recovery", revision=1)
    cdo_hash = cdo.compute_content_hash()
    cdo_json = cdo.model_dump_json(indent=2)

    # 1. Commit SQLite record directly as if dual-write crashed before rename
    target_path = artifacts_dir / f"{cdo.document_id}_r{cdo.revision_number}.json"
    record = CanonicalDocumentRecord(
        cdo_id=f"cdo_{cdo.document_id}_r{cdo.revision_number}",
        document_id=cdo.document_id,
        file_hash=cdo_hash,
        schema_version=cdo.identity.schema_version,
        status="verified",
        domain="general",
        document_type="doc",
        subtype=None,
        page_count=1,
        section_count=1,
        entity_count=0,
        value_count=0,
        artifact_path=str(target_path),
        created_at=datetime.now(UTC).isoformat(),
        revision_number=cdo.revision_number,
    )
    repo.save_canonical_document(record)

    # 2. Write staging file with matching hash and standard staging name pattern (.stage_<name>_<suffix>)
    staging_path = target_path.with_name(f".stage_{target_path.name}_auditprobe1")
    staging_path.write_text(cdo_json, encoding="utf-8")

    # 3. Simulate age expiration (> 300 seconds)
    expired_timestamp = time.time() - 400.0
    os.utime(staging_path, (expired_timestamp, expired_timestamp))

    # 4. Trigger reconcile_orphans
    orphan_count = repo.reconcile_orphans(directory=str(artifacts_dir), max_age_seconds=300)

    # Must NOT count as orphan deleted, but must be promoted to target artifact path!
    assert orphan_count == 0
    assert not staging_path.exists()
    assert target_path.exists()

    # Load and verify content integrity
    recovered_cdo = repo.load_cdo_artifact(cdo.document_id, revision_number=1)
    assert recovered_cdo is not None
    assert recovered_cdo.compute_content_hash() == cdo_hash


def test_genuine_orphan_staging_file_is_cleaned_up(audit_env) -> None:
    """Audit Probe: Staging file with no committed SQLite record older than 300s is deleted."""
    repo = audit_env["repo"]
    artifacts_dir = audit_env["artifacts_dir"]

    orphan_staging = artifacts_dir / ".stage_genuine_orphan.cdo.json"
    orphan_staging.write_text('{"fake": "data"}', encoding="utf-8")

    # Age past 300 seconds
    expired_timestamp = time.time() - 400.0
    os.utime(orphan_staging, (expired_timestamp, expired_timestamp))

    orphan_count = repo.reconcile_orphans(directory=str(artifacts_dir), max_age_seconds=300)
    assert orphan_count == 1
    assert not orphan_staging.exists()
