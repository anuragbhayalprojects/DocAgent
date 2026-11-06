"""
Unit Tests for Workflow Engine CDO v1.2 Integration and Immutability Lineage (Phase 2A).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from docagent.agent_core.domain import TaskStatus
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
    DocumentModality,
    DocumentSection,
    EvidenceFragment,
)
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractionStatus,
)
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.workflows.contracts import (
    StepDefinition,
    WorkflowDefinition,
)
from docagent.workflows.execution import (
    WorkflowEngine,
    WorkflowExecutionContext,
)
from docagent.workflows.registry import get_default_step_registry


def make_cdo(document_id: str, revision: int = 1, title: str = "Test Title") -> CanonicalDocumentObject:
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
                primary_label=ClassificationLabel(taxonomy_id="general", domain="general", document_type="doc", confidence=1.0)
            )
        ),
        revision_number=revision,
    )


class TestWorkflowCDOIntegration:
    """Verifies workflow CDO loading, inspection, transformation, and lineage tracking."""

    @pytest.fixture
    def cdo_env(self, tmp_path: Path):
        repo = SQLiteTaskRepository(tmp_path / "cdo_wf.db")
        doc_id = "doc_wf_cdo_01"
        cdo1 = make_cdo(doc_id, revision=1, title="Q1 Operating Report")
        art_path = tmp_path / f"{doc_id}_r1.json"
        repo.save_cdo_artifact(cdo1, str(art_path))

        registry = get_default_step_registry()
        engine = WorkflowEngine(task_repository=repo, document_repository=repo, step_registry=registry)
        return {"repo": repo, "engine": engine, "doc_id": doc_id, "cdo1": cdo1, "tmp_path": tmp_path}

    def test_workflow_inspects_and_validates_existing_cdo(self, cdo_env) -> None:
        """Workflow inspects an existing CDO revision and validates its structure."""
        engine = cdo_env["engine"]
        doc_id = cdo_env["doc_id"]

        wf = WorkflowDefinition(
            workflow_id="wf_inspect_cdo",
            name="CDO Inspection Pipeline",
            steps=[
                StepDefinition(
                    step_id="inspect_step",
                    step_type="inspect_cdo",
                    inputs={"document_id": "${inputs.document_id}"},
                    dependencies=[],
                ),
                StepDefinition(
                    step_id="validate_step",
                    step_type="validate_cdo",
                    inputs={
                        "document_id": "${steps.inspect_step.outputs.document_id}",
                        "revision_number": "${steps.inspect_step.outputs.revision_number}",
                    },
                    dependencies=["inspect_step"],
                ),
            ],
        )

        task = engine.execute_workflow(wf, inputs={"document_id": doc_id})
        assert task.status == TaskStatus.COMPLETED

        inspect_out = task.plan.get_step("inspect_step").execution_history[-1].output
        assert inspect_out["document_id"] == doc_id
        assert inspect_out["revision_number"] == 1
        assert inspect_out["title"] == "Q1 Operating Report"

        validate_out = task.plan.get_step("validate_step").execution_history[-1].output
        assert validate_out["is_valid"] is True
        assert validate_out["validation_status"] == "PASSED"

    def test_workflow_transforms_cdo_and_persists_new_revision(self, cdo_env) -> None:
        """Workflow transforms CDO and persists an immutable revision 2 with parent hash lineage."""
        engine = cdo_env["engine"]
        repo = cdo_env["repo"]
        doc_id = cdo_env["doc_id"]
        cdo1_hash = cdo_env["cdo1"].compute_content_hash()

        wf = WorkflowDefinition(
            workflow_id="wf_transform_cdo",
            name="CDO Transformation Pipeline",
            steps=[
                StepDefinition(
                    step_id="transform_step",
                    step_type="transform_cdo",
                    inputs={
                        "document_id": "${inputs.document_id}",
                        "title_update": "Q1 Operating Report (Enriched)",
                    },
                    dependencies=[],
                ),
            ],
        )

        task = engine.execute_workflow(wf, inputs={"document_id": doc_id})
        assert task.status == TaskStatus.COMPLETED

        out = task.plan.get_step("transform_step").execution_history[-1].output
        assert out["previous_revision"] == 1
        assert out["new_revision"] == 2
        assert out["parent_cdo_hash"] == cdo1_hash

        # Verify persisted revision 2 in repository
        cdo_rev2 = repo.load_cdo_artifact(doc_id, revision_number=2)
        assert cdo_rev2 is not None
        assert cdo_rev2.revision_number == 2
        assert cdo_rev2.metadata.title == "Q1 Operating Report (Enriched)"
        assert cdo_rev2.parent_cdo_hash == cdo1_hash

        # Verify revision 1 remains pristine and untouched
        cdo_rev1 = repo.load_cdo_artifact(doc_id, revision_number=1)
        assert cdo_rev1.metadata.title == "Q1 Operating Report"
