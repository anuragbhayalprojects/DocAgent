"""
Generic Standard Demonstration Steps for DocAgent Workflow Engine (Phase 2A).

Implements generic, deterministic workflow steps:
1. validate_input: Validates presence and types of caller inputs.
2. inspect_cdo: Reads and inspects CDO metadata, revision, and summary stats.
3. validate_cdo: Evaluates structural CDO properties (pages, sections, tables).
4. transform_cdo: Performs governed enrichment and snapshots a new CDO revision.
5. produce_report: Aggregates findings into structured dictionary and markdown summaries.
"""

from __future__ import annotations

import logging
from typing import Any

from docagent.workflows.contracts import (
    CapabilityClassification,
    SideEffectClassification,
    StepRegistration,
)

logger = logging.getLogger(__name__)


def validate_input_step(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
    """Validate required workflow inputs."""
    required = inputs.get("required_keys") or ["document_id"]
    missing = [k for k in required if k not in inputs and k not in getattr(context, "inputs", {})]
    if missing:
        raise ValueError(f"Workflow input validation failed: missing required keys {missing}")

    doc_id = inputs.get("document_id") or getattr(context, "inputs", {}).get("document_id")
    return {
        "status": "VALID",
        "validated_keys": required,
        "document_id": doc_id,
    }


def inspect_cdo_step(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
    """Inspect an existing CDO artifact from persistence or context."""
    doc_id = inputs.get("document_id") or getattr(context, "inputs", {}).get("document_id")
    rev = inputs.get("revision_number") or getattr(context, "inputs", {}).get("revision_number")
    if not doc_id:
        raise ValueError("inspect_cdo requires 'document_id'")

    repo = getattr(context, "repository", None)
    cdo = None
    if repo and hasattr(repo, "load_cdo_artifact"):
        cdo = repo.load_cdo_artifact(doc_id, revision_number=rev)

    if not cdo:
        # Check if CDO was passed directly in context
        cdo = getattr(context, "cdo_object", None)

    if not cdo:
        raise ValueError(f"CDO not found for document '{doc_id}' (revision {rev})")

    # Record CDO reference in context for provenance and lineage
    cdo_hash = cdo.compute_content_hash() if hasattr(cdo, "compute_content_hash") else ""
    if hasattr(context, "record_cdo_reference"):
        context.record_cdo_reference(doc_id, cdo.revision_number, cdo_hash)

    total_pages = getattr(cdo, "total_pages", len(getattr(cdo, "pages", [])))
    sections_count = len(getattr(getattr(cdo, "reconstruction", None), "sections", []))
    tables_count = len(getattr(cdo, "tables", []))

    return {
        "document_id": doc_id,
        "revision_number": cdo.revision_number,
        "content_hash": cdo_hash,
        "schema_version": getattr(cdo, "schema_version", "1.2.0"),
        "page_count": total_pages,
        "section_count": sections_count,
        "table_count": tables_count,
        "title": getattr(getattr(cdo, "metadata", None), "title", ""),
    }


def validate_cdo_step(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
    """Perform structural and semantic validation on CDO."""
    doc_id = inputs.get("document_id") or getattr(context, "inputs", {}).get("document_id")
    rev = inputs.get("revision_number") or getattr(context, "inputs", {}).get("revision_number")
    repo = getattr(context, "repository", None)

    cdo = None
    if repo and hasattr(repo, "load_cdo_artifact"):
        cdo = repo.load_cdo_artifact(doc_id, revision_number=rev)
    if not cdo:
        cdo = getattr(context, "cdo_object", None)

    if not cdo:
        raise ValueError(f"validate_cdo requires valid CDO for document '{doc_id}'")

    issues: list[str] = []
    total_pages = getattr(cdo, "total_pages", len(getattr(cdo, "pages", [])))
    if total_pages == 0:
        issues.append("Document has 0 pages")

    recon = getattr(cdo, "reconstruction", None)
    if recon:
        for idx, sec in enumerate(recon.sections, start=1):
            if not sec.title.strip():
                issues.append(f"Section {idx} has an empty title")

    is_valid = len(issues) == 0
    return {
        "document_id": doc_id,
        "revision_number": cdo.revision_number,
        "is_valid": is_valid,
        "issue_count": len(issues),
        "issues": issues,
        "validation_status": "PASSED" if is_valid else "FAILED",
    }


def transform_cdo_step(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
    """Perform a governed transformation and snapshot a new immutable CDO revision."""
    doc_id = inputs.get("document_id") or getattr(context, "inputs", {}).get("document_id")
    rev = inputs.get("revision_number") or getattr(context, "inputs", {}).get("revision_number")
    title_update = inputs.get("title_update")
    repo = getattr(context, "repository", None)

    cdo = None
    if repo and hasattr(repo, "load_cdo_artifact"):
        cdo = repo.load_cdo_artifact(doc_id, revision_number=rev)
    if not cdo:
        cdo = getattr(context, "cdo_object", None)

    if not cdo:
        raise ValueError(f"transform_cdo requires valid CDO for document '{doc_id}'")

    meta_updates = {}
    if title_update:
        meta_updates["title"] = title_update

    # Snapshot to next revision
    new_cdo = cdo.snapshot(metadata_updates=meta_updates if meta_updates else None)

    # Persist as new immutable revision if repository is available
    if repo and hasattr(repo, "save_cdo_artifact"):
        repo.save_cdo_artifact(new_cdo)
        if hasattr(context, "record_cdo_reference"):
            context.record_cdo_reference(doc_id, new_cdo.revision_number, new_cdo.compute_content_hash())

    return {
        "document_id": doc_id,
        "previous_revision": cdo.revision_number,
        "new_revision": new_cdo.revision_number,
        "new_content_hash": new_cdo.compute_content_hash(),
        "parent_cdo_hash": new_cdo.parent_cdo_hash,
    }


def produce_report_step(inputs: dict[str, Any], context: Any) -> dict[str, Any]:
    """Compile structured workflow findings into an executive report."""
    doc_id = inputs.get("document_id") or getattr(context, "inputs", {}).get("document_id", "unknown_doc")
    report_title = inputs.get("report_title", "Document Intelligence Execution Report")
    findings = inputs.get("findings") or {}

    md_lines = [
        f"# {report_title}",
        f"**Document ID:** `{doc_id}`",
        "",
        "## Summary Findings",
    ]
    for k, v in findings.items():
        md_lines.append(f"- **{k}:** {v}")

    markdown_report = "\n".join(md_lines)
    return {
        "document_id": doc_id,
        "report_title": report_title,
        "findings_count": len(findings),
        "markdown_report": markdown_report,
        "status": "GENERATED",
    }


def register_builtin_steps(registry: Any) -> None:
    """Register all built-in standard steps into the provided registry."""
    registry.register(
        StepRegistration(
            step_type="validate_input",
            version="1.0.0",
            description="Validates presence and format of required workflow inputs",
            capability=CapabilityClassification.VALIDATION,
            side_effect=SideEffectClassification.READ_ONLY,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=30.0,
            handler=validate_input_step,
        )
    )
    registry.register(
        StepRegistration(
            step_type="inspect_cdo",
            version="1.0.0",
            description="Inspects CDO artifact metadata, revision, and summary metrics",
            capability=CapabilityClassification.INSPECTION,
            side_effect=SideEffectClassification.READ_ONLY,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=60.0,
            handler=inspect_cdo_step,
        )
    )
    registry.register(
        StepRegistration(
            step_type="validate_cdo",
            version="1.0.0",
            description="Evaluates structural integrity, section titles, and page completeness",
            capability=CapabilityClassification.VALIDATION,
            side_effect=SideEffectClassification.READ_ONLY,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=60.0,
            handler=validate_cdo_step,
        )
    )
    registry.register(
        StepRegistration(
            step_type="transform_cdo",
            version="1.0.0",
            description="Enriches CDO metadata and creates a versioned, immutable snapshot",
            capability=CapabilityClassification.TRANSFORMATION,
            side_effect=SideEffectClassification.IDEMPOTENT_WRITE,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=120.0,
            handler=transform_cdo_step,
        )
    )
    registry.register(
        StepRegistration(
            step_type="produce_report",
            version="1.0.0",
            description="Compiles findings and metrics into structured dictionary and markdown reports",
            capability=CapabilityClassification.EXPORT,
            side_effect=SideEffectClassification.READ_ONLY,
            idempotent=True,
            retry_safe=True,
            default_timeout_seconds=60.0,
            handler=produce_report_step,
        )
    )
