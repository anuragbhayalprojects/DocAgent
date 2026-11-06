# DocAgent — Workflow Definition Schema Specification (Phase 2A)

**Document Reference:** `docs/blueprint/WORKFLOW_DEFINITION_SCHEMA.md`  
**Author:** DocAgent Architecture Team  
**Date:** November 6, 2026  
**Status:** Canonical Schema Specification  
**Implementation Target:** `src/docagent/workflows/contracts.py`

---

## 1. Schema Overview

The DocAgent Workflow Definition Schema defines a declarative, strongly-typed, versioned contract for document-intelligence pipelines. It adheres to the following principles:

1. **Strict Validation:** Implemented using Pydantic V2 with `ConfigDict(extra="forbid", frozen=True)`. Any unknown or malformed fields are strictly rejected.
2. **Deterministic Hashing:** Workflows compute a canonical SHA-256 hash across their structural content (excluding volatile provenance metadata), guaranteeing reproducibility.
3. **No Arbitrary Code Execution:** Steps refer exclusively to approved `step_type` identifiers in the `StepRegistry`. Dynamic code evaluation (`eval`, `exec`) is strictly forbidden.
4. **Declarative Expression Interpolation:** Input and output parameters support explicit path references (`${inputs.key}` or `${steps.step_id.outputs.field}`).

---

## 2. Model Hierarchy

```
WorkflowDefinition
 ├── workflow_id: str (validated: ^[a-zA-Z0-9_-]+$)
 ├── name: str
 ├── description: str
 ├── version: str (Semantic Version, e.g., "1.0.0")
 ├── input_schema: dict[str, Any] (JSON Schema)
 ├── output_schema: dict[str, Any] (JSON Schema)
 ├── config: dict[str, Any] (Static configuration)
 ├── execution_policy: ExecutionPolicy
 │    ├── failure_policy: FailurePolicy
 │    │    ├── default_action: FailureAction (FAIL_WORKFLOW | CONTINUE | RETRY | SKIP_DEPENDENTS)
 │    │    └── allow_partial_completion: bool
 │    ├── retry_policy: RetryPolicy
 │    │    ├── max_retries: int (>= 0)
 │    │    ├── backoff_factor: float (>= 1.0)
 │    │    ├── initial_delay_seconds: float (>= 0.0)
 │    │    └── max_delay_seconds: float (>= 0.0)
 │    ├── timeout_policy: TimeoutPolicy
 │    │    ├── step_timeout_seconds: float (> 0.0)
 │    │    └── workflow_timeout_seconds: float (> 0.0)
 │    └── max_concurrency: int (1..8, default=1)
 ├── steps: list[StepDefinition]
 │    ├── step_id: str (unique within workflow)
 │    ├── step_type: str (registered capability identifier)
 │    ├── name: str
 │    ├── description: str
 │    ├── inputs: dict[str, Any] (parameter values or ${...} references)
 │    ├── outputs: dict[str, Any]
 │    ├── dependencies: list[str] (prerequisite step_ids)
 │    ├── retry_policy: RetryPolicy | None (step-level override)
 │    ├── timeout_seconds: float | None (step-level override)
 │    ├── on_failure: FailureAction
 │    └── condition: str | None (declarative execution condition)
 └── metadata: dict[str, Any] (provenance, author, phase)
```

---

## 3. Parameter Mapping and Expression Syntax

Workflow step inputs can reference static values or dynamic values resolved from previous stages:

| Expression Format | Meaning | Resolution Context |
| :--- | :--- | :--- |
| `"static_value"` | Literal string | Direct pass-through |
| `${inputs.document_id}` | Workflow caller input | Resolved from `workflow_inputs["document_id"]` |
| `${steps.step_a.outputs.status}` | Preceding step output | Resolved from `step_outputs["step_a"]["status"]` |
| `"Prefix ${inputs.id} Suffix"` | String interpolation | Resolved by replacing `${...}` within the string |

---

## 4. Example Specification

```yaml
workflow_id: "document_inspection_demonstration"
name: "Document Input Validation and CDO Inspection Workflow"
description: "Deterministic pipeline: validates inputs, inspects CDO metadata, validates structural integrity, and produces a structured findings report."
version: "1.0.0"

input_schema:
  document_id:
    type: "string"

output_schema:
  report_title:
    type: "string"
  findings_count:
    type: "integer"
  markdown_report:
    type: "string"

execution_policy:
  failure_policy:
    default_action: "FAIL_WORKFLOW"
    allow_partial_completion: false
  retry_policy:
    max_retries: 2
    backoff_factor: 2.0
  timeout_policy:
    step_timeout_seconds: 60.0
    workflow_timeout_seconds: 300.0

steps:
  - step_id: "validate_reqs"
    step_type: "validate_input"
    name: "Validate Input Requirements"
    inputs:
      document_id: "${inputs.document_id}"
      required_keys: ["document_id"]
    dependencies: []

  - step_id: "inspect_cdo_artifact"
    step_type: "inspect_cdo"
    name: "Inspect CDO Artifact"
    inputs:
      document_id: "${steps.validate_reqs.outputs.document_id}"
    dependencies: ["validate_reqs"]

  - step_id: "validate_cdo_structure"
    step_type: "validate_cdo"
    name: "Validate CDO Structural Quality"
    inputs:
      document_id: "${steps.inspect_cdo_artifact.outputs.document_id}"
      revision_number: "${steps.inspect_cdo_artifact.outputs.revision_number}"
    dependencies: ["inspect_cdo_artifact"]

  - step_id: "generate_findings_report"
    step_type: "produce_report"
    name: "Generate Intelligence Report"
    inputs:
      document_id: "${steps.validate_cdo_structure.outputs.document_id}"
      report_title: "Automated Document Quality & CDO Audit Report"
      findings:
        page_count: "${steps.inspect_cdo_artifact.outputs.page_count}"
        validation_status: "${steps.validate_cdo_structure.outputs.validation_status}"
    dependencies: ["validate_cdo_structure"]
```
