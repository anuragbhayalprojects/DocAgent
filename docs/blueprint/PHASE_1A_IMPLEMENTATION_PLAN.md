# DocAgent — Phase 1A Implementation Plan: CDO Source Evidence, Provenance & Immutability

**Document Reference:** `docs/blueprint/PHASE_1A_IMPLEMENTATION_PLAN.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Implementation-Ready Specification  
**Date:** 2026-11-06  
**Context:** Phase 1A Implementation Design (Target Commit Milestone)

---

## 1. Phase 1A Objective & Non-Negotiable Boundary

### Objective
Implement the domain-neutral, 4-layer **Canonical Document Object (CDO v1.2.0)** architecture defined in [CDO_SCHEMA_DESIGN.md](file:///Users/anurag/Projects/DocAgent/docs/blueprint/CDO_SCHEMA_DESIGN.md), establishing:
1. Complete Source Evidence preservation (Layer A).
2. Domain-neutral structural page reconstruction (Layer B).
3. Immutable derived values (Layer C).
4. Generic domain interpretation annotation containers (Layer D).
5. Strict immutability, revision versioning, and legacy CDO v1.1.0 backward compatibility.

### Strict Execution Boundary
**This document specifies the exact implementation plan. No production code is modified during this planning task. Implementation begins only upon user confirmation of this plan.**

---

## 2. In-Scope vs Out-of-Scope

| Workstream | In-Scope for Phase 1A | Out-of-Scope (Deferred to Later Phases) |
| :--- | :--- | :--- |
| **Domain Models** | - Implement `EvidenceFragment`, `WordBox`, `CDOSourceEvidence` (Layer A).<br>- Implement `CDOTableCell` with `is_blank`, `row_span`, `col_span`, `raw_text` (Layer B).<br>- Implement `DocumentSequenceElement` and `CDOReconstructedDocument` (Layer B).<br>- Implement `NormalizedValue` (Layer C).<br>- Implement `DomainAnnotation`, `InconsistencyReport`, `CDOInterpretation` (Layer D).<br>- Implement `CanonicalDocumentObject` v1.2.0. | - Domain-specific reasoning algorithms (Phase 4).<br>- Legal clause extraction rules (Phase 4).<br>- Financial equation balance solvers (Phase 4). |
| **Immutability & Provenance** | - Pydantic `model_config = ConfigDict(frozen=True)` across all models.<br>- Monotonic `revision_number` and `parent_cdo_hash` tracking.<br>- Helper methods for immutable revision copying (`create_revision()`). | - Distributed version control or Git-backed document trees (unnecessary overhead). |
| **Migration & Compatibility** | - `CDOMigrationAdapter` up-converting legacy CDO v1.1.0 JSON records.<br>- Unit tests loading existing Phase 2 CDO artifacts. | - In-place rewriting of legacy SQLite database columns. |
| **Transformation** | - Update `DocumentUnderstandingService` to assemble CDO v1.2.<br>- Update `CDOTransformer` to export CDO v1.2 to JSON and Markdown. | - Rewriting extraction parsers (already verified). |
| **Workflow Engine** | - N/A (Specification established in `WORKFLOW_ENGINE_DESIGN.md`). | - Workflow compiler implementation (Phase 2B). |
| **Strategy Planner** | - N/A. | - Processing planner implementation (Phase 2A). |
| **Active QA Gates** | - N/A. | - Gatekeeper escalation implementation (Phase 3). |

---

## 3. Detailed Technical Specification & Model Changes

### 3.1 Pydantic Model Locations
All model changes will reside within existing domain modules to preserve imports:
- **`src/docagent/document_intelligence/canonical_document/models.py`:**
  - Introduce `EvidenceFragment`, `WordBox`, `CDOSourceEvidence` (Layer A).
  - Update `CDOTableCell`, `CDOTable`, `DocumentSequenceElement`, `CDOPage`, `CDOReconstructedDocument` (Layer B).
  - Introduce `NormalizedValue`, `CDODerivedData` (Layer C).
  - Introduce `DomainAnnotation`, `InconsistencyReport`, `CDOInterpretation` (Layer D).
  - Upgrade `CanonicalDocumentObject` to aggregate Layers A, B, C, D with `schema_version = "1.2.0"`.
- **`src/docagent/document_intelligence/extraction/models.py`:**
  - Update `TableCell` to include `raw_text: str = ""` and `is_blank: bool = False` (defaulting safely to maintain backward compatibility with `EnhancedTableReconstructor`).

### 3.2 Minimum Viable Schema Justification
Every proposed field is strictly justified by product requirements:
1. `raw_text`: Preserves exact source string without normalization or case-folding. Non-negotiable for auditability.
2. `is_blank`: Explicit boolean ensuring empty table cells are never dropped, preventing row/column misalignment.
3. `bbox`: 72 DPI PDF point coordinates required for left-right pane synchronized highlight clicks.
4. `evidence_refs`: String URIs ensuring every derived fact or interpretation can trace back to source coordinates.
5. `DomainAnnotation.payload`: Free-form typed dict allowing domain reasoning (financial, legal) without polluting the core CDO.

---

## 4. Migration & Backward Compatibility Specification

### 4.1 Backward Compatibility Guarantee
Existing system endpoints and tests depend on accessing properties like `cdo.document_id`, `cdo.total_pages`, `cdo.tables`, and `cdo.pages`. CDO v1.2 will implement **property proxies** on `CanonicalDocumentObject`:

```python
class CanonicalDocumentObject(BaseModel):
    model_config = ConfigDict(frozen=True)

    identity: DocumentIdentity
    metadata: DocumentMetadata
    evidence: CDOSourceEvidence                # Layer A
    reconstruction: CDOReconstructedDocument    # Layer B
    derived_data: CDODerivedData                # Layer C
    interpretation: CDOInterpretation          # Layer D
    # ... metadata fields ...

    # Backward compatibility accessors for existing consumers
    @property
    def pages(self) -> list[CDOPage]:
        return self.reconstruction.pages

    @property
    def tables(self) -> list[CDOTable]:
        return list(self.reconstruction.tables.values())

    @property
    def values(self) -> list[NormalizedValue]:
        return self.derived_data.values

    @property
    def classification(self) -> Any:
        # Returns legacy classification adapter
        return self.interpretation.get_classification_profile()
```

### 4.2 Legacy CDO v1.1.0 Up-Converter (`CDOMigrationAdapter`)
In `src/docagent/document_intelligence/canonical_document/migration.py`:
- Detects whether incoming JSON contains legacy fields (`schema_version == "1.1.0"`).
- Automatically converts legacy blocks and tables into `CDOSourceEvidence` and `CDOReconstructedDocument`.
- Ensures existing saved artifacts in `data/processed/` load without errors.

---

## 5. Affected API & Frontend Contracts

### API Contracts
- `GET /api/v1/documents/{document_id}/cdo`:
  - Returns the full CDO JSON representation.
  - Because of property accessors and schema supersetting, existing API responses remain structurally compatible.
- `GET /api/v1/documents/{document_id}/extracted`:
  - Continues to serve `ExtractedContentResponse` consumed by `ExtractedContent.tsx`.
  - Populates sequence elements from Layer B, ensuring accurate table rendering, blank cells, and bounding box clicks.

### Frontend Contracts
- **Zero Breaking Changes:** `frontend/src/components/ExtractedContent.tsx` expects `content.pages` and `content.tables`. The property proxies and API response mappers preserve these contracts verbatim.
- **Enhanced Capabilities (Non-Breaking):** Future UI tabs can optionally display Layer A raw evidence and Layer D domain annotations without altering the default faithful reconstruction view.

---

## 6. Comprehensive Test & Verification Strategy

Phase 1A implementation must pass five rigorous testing gates:

1. **Unit Test Suite (`tests/unit/test_cdo_v12_models.py`):**
   - Test Layer A fragment creation, bounding box validation, and evidence ID indexing.
   - Test Layer B table reconstruction, blank cell preservation, and sequence order.
   - Test Layer C normalized value creation with evidence references.
   - Test Layer D domain annotation creation without hardcoded legal schemas.
   - Test immutability: assert that `setattr` or dictionary mutation raises `ValidationError`.
2. **Backward Compatibility Suite (`tests/unit/test_cdo_legacy_migration.py`):**
   - Load existing CDO v1.1.0 JSON files from `data/processed/` and `tests/fixtures/`.
   - Verify that `CDOMigrationAdapter` up-converts legacy artifacts cleanly.
   - Verify that legacy property accessors (`cdo.pages`, `cdo.tables`) return expected counts.
3. **Serialization Round-Trip Suite:**
   - Serialize CDO v1.2 to JSON -> deserialize back -> verify deep equality (`assert cdo == deserialized_cdo`).
4. **Full Regression Suite:**
   - Execute complete pytest suite: all existing **796 tests must continue to pass**.
5. **Frontend Build Verification:**
   - Run `npm --prefix frontend run build` to verify zero TypeScript errors.

---

## 7. Risks, Failure Modes & Rollback Strategy

| Identified Risk | Severity | Mitigation Strategy | Rollback Action |
| :--- | :---: | :--- | :--- |
| **Breaking existing CDO consumers** | Medium | Implement explicit property proxies (`cdo.pages`, `cdo.tables`) on `CanonicalDocumentObject`. | Revert `models.py` to baseline commit `8f24fda`. |
| **Memory overhead from duplicate layers** | Low | Layer B elements store lightweight integer indices and reference Layer A fragments by string ID rather than copying text strings. | Use lazy string resolvers if RSS exceeds threshold. |
| **Migration failure on malformed legacy JSON** | Low | Permissive fallback in `CDOMigrationAdapter`: unmapped legacy fields populate `metadata_facts`. | Retain raw JSON in `fallback_raw_data`. |

---

## 8. Step-by-Step Phase 1A Execution Steps (Upon Approval)

When Phase 1A implementation is authorized, work will proceed in the following exact order:

1. **Step 1:** Create `tests/unit/test_cdo_v12_models.py` defining expected behaviors for Layers A, B, C, D, immutability, and evidence referencing (TDD approach).
2. **Step 2:** Implement domain-neutral models in `src/docagent/document_intelligence/canonical_document/models.py`.
3. **Step 3:** Implement `CDOMigrationAdapter` in `src/docagent/document_intelligence/canonical_document/migration.py` with legacy v1.1.0 up-conversion.
4. **Step 4:** Update `DocumentUnderstandingService.build_canonical_document()` to assemble CDO v1.2 with complete Layer A evidence and Layer B structure.
5. **Step 5:** Update `CDOTransformer` export targets to support CDO v1.2 JSON and Markdown.
6. **Step 6:** Run full test suite (`pytest tests/`), verify 800+ tests passing, and run `npm run build`.
7. **Step 7:** Run `graphify update .`, verify AST freshness, and commit Phase 1A changes.
