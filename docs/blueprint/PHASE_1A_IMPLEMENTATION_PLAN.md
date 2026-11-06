# DocAgent — Phase 1A Implementation Plan: CDO v1.2 Core Schema, Deep Immutability & Migration Adapter

**Document Reference:** `docs/blueprint/PHASE_1A_IMPLEMENTATION_PLAN.md`  
**Author:** Antigravity (Google DeepMind Advanced Agentic Coding)  
**Status:** Implementation-Ready Specification  
**Date:** 2026-11-06  
**Context:** Phase 1A Strict Scope Boundary & Implementation Blueprint

---

## 1. Phase 1A Objective & Strict Non-Negotiable Boundary

### Objective
Implement the domain-neutral, 4-layer **Canonical Document Object (CDO v1.2.0)** core schema, establishing:
1. Complete Source Evidence preservation (Layer A).
2. Domain-neutral structural page reconstruction with typed cell states (Layer B).
3. Derived facts and normalized numbers strictly anchored to Layer A (Layer C).
4. Domain-neutral typed annotation containers (Layer D).
5. Deep immutability using frozen models and immutable sequence types (`tuple[T, ...]`).
6. Comprehensive table cell state semantics (`CellState`) and geometric grid validation.
7. Bi-directional migration adapter with lossless down-conversion enforcement.
8. Serialization and multi-boundary compatibility across SQLite, REST API, and Frontend.

### Strict Phase 1A Execution Boundary
To maintain discipline and avoid scope creep, Phase 1A is strictly bounded:

```
+---------------------------------------------------------------------------------------------------+
| STRICTLY IN SCOPE FOR PHASE 1A:                                                                   |
| 1. CDO v1.2 Pydantic Data Models (Layers A, B, C, D) with tuple[T, ...] collections              |
| 2. Deep Immutability (frozen=True, extra="forbid", nested mutation prevention)                    |
| 3. Source Evidence & Provenance Contracts (EvidenceFragment, WordBox, CDOSourceEvidence)        |
| 4. Table Cell State Representation (CellState enum, CDOTableCell, grid validation rules)          |
| 5. CDOMigrationAdapter (v1.1 -> v1.2 up-conversion, lossless v1.2 -> v1.1 downgrade checks)      |
| 6. Serialization Compatibility (SQLite JSON persistence and REST API response models)             |
| 7. Focused Unit & Migration Test Suite                                                            |
+---------------------------------------------------------------------------------------------------+
| STRICTLY OUT OF SCOPE FOR PHASE 1A (DEFERRED TO FUTURE PHASES):                                   |
| - DO NOT refactor DocumentUnderstandingService (Deferred to Phase 1B)                             |
| - DO NOT implement DocumentIntelligenceEngine facade (Deferred to Phase 5)                       |
| - DO NOT implement WorkflowEngine or DAG compilers (Deferred to Phase 2B)                         |
| - DO NOT change extraction processor behaviour (Surya, Marker, Native PDF remain intact)          |
| - DO NOT modify frontend components (Existing TypeScript contracts preserved via aliases)        |
| - DO NOT implement domain reasoning or financial balance solvers (Deferred to Phase 4)           |
| - DO NOT download new models or introduce runtime dependencies                                   |
+---------------------------------------------------------------------------------------------------+
```

---

## 2. In-Scope vs Out-of-Scope Workstream Matrix

| Workstream | In-Scope for Phase 1A | Out-of-Scope (Deferred to Later Phases) |
| :--- | :--- | :--- |
| **Domain Models** | - Implement `EvidenceFragment`, `WordBox`, `CDOSourceEvidence` (Layer A).<br>- Implement `CellState` enum and `CDOTableCell` (Layer B).<br>- Implement `CDOTable` with `validate_grid_geometry()` (Layer B).<br>- Implement `DocumentSequenceElement` and `CDOReconstructedDocument` (Layer B).<br>- Implement `NormalizedValue` and `CDODerivedData` (Layer C).<br>- Implement `DomainAnnotation`, `InconsistencyReport`, `CDOInterpretation` (Layer D).<br>- Implement `CanonicalDocumentObject` v1.2.0 aggregate. | - Refactoring extraction services to produce CDO v1.2 (Phase 1B).<br>- Domain-specific reasoning algorithms (Phase 4).<br>- Financial equation balance solvers (Phase 4). |
| **Deep Immutability & Collections** | - Pydantic `ConfigDict(frozen=True, extra="forbid")` across all models.<br>- Universal `tuple[T, ...]` sequences instead of mutable `list`.<br>- Nested mutation rejection tests.<br>- Monotonic `revision_number` and `parent_cdo_hash` tracking. | - Distributed version control or Git-backed CDO history. |
| **Table Grid Semantics** | - Explicit `CellState` (`POPULATED`, `BLANK_CONFIRMED`, `UNKNOWN`, `UNMAPPED`, `EXTRACTION_FAILED`).<br>- Validation of table grid geometry (bounds, spans, overlaps, coverage). | - Modifying OCR engines to detect table borders (already completed). |
| **Migration & Compatibility** | - `CDOMigrationAdapter` up-converting legacy CDO v1.1.0 records.<br>- Lossless downgrade validation rejecting lossy down-conversions.<br>- Python property accessors (`cdo.pages`, `cdo.tables`, `cdo.blocks`). | - Automatic in-place database schema migrations. |
| **Persistence & API** | - Verify SQLite serialization and deserialization of tuples.<br>- Verify API response shape backward compatibility. | - New API routes for domain-specific reports (Phase 4). |

---

## 3. Detailed Technical Specification & Model Definitions

### 3.1 Model Locations
All new and updated models reside strictly within:
- **`src/docagent/document_intelligence/canonical_document/models.py`:**
  - Define `WordBox`, `EvidenceFragment`, `CDOSourceEvidence` (Layer A).
  - Define `CellState`, `CDOTableCell`, `CDOTable`, `DocumentSequenceElement`, `CDOPage`, `CDOReconstructedDocument` (Layer B).
  - Define `ValueType`, `VerificationStatus`, `NormalizedValue`, `CDODerivedData` (Layer C).
  - Define `DomainAnnotation`, `InconsistencyReport`, `CDOInterpretation` (Layer D).
  - Define top-level `CanonicalDocumentObject` v1.2.0 with backward-compatible property accessors.
- **`src/docagent/document_intelligence/canonical_document/migration.py`:**
  - Define `CDOMigrationAdapter`, `MigrationResult`, `DowngradeResult`, and `IncompatibleSchemaDowngradeError`.

### 3.2 Deep Immutability Requirements
1. **Model Configuration:** Every model must declare:
   ```python
   model_config = ConfigDict(frozen=True, extra="forbid")
   ```
2. **Collection Typing:** Every sequence attribute must use `tuple[T, ...]`. Mutable lists (`list[T]`) are strictly forbidden inside models.
3. **Reference Protection:** Properties returning collections must return immutable tuples or defensive copies.
4. **Append-Only Evidence:** Source fragments are identified by stable `evidence_id` and cannot be deleted or mutated. Corrections generate new evidence records and a new CDO revision.

### 3.3 Table Cell State Semantics
```python
class CellState(StrEnum):
    POPULATED = "POPULATED"                  # Content extracted with evidence
    BLANK_CONFIRMED = "BLANK_CONFIRMED"      # Empty cell verified by source geometry
    UNKNOWN = "UNKNOWN"                      # Extraction inconclusive
    UNMAPPED = "UNMAPPED"                    # Grid slot unmapped; NEVER silently blank
    EXTRACTION_FAILED = "EXTRACTION_FAILED"  # Extractor error or timeout
```
- **Blank Guarantee:** `state == CellState.BLANK_CONFIRMED` requires valid spatial bounding coordinates or parser cell-boundary evidence.
- **Unmapped Safety:** `UNMAPPED` cells preserve grid indices `(row_index, col_index)` but are flagged for inspection.
- **Grid Validation Method:** `CDOTable.validate_grid_geometry()` strictly validates the 5 geometric rules:
  1. $0 \le \text{row\_index} < \text{row\_count}$ and $0 \le \text{col\_index} < \text{col\_count}$.
  2. $\text{row\_span} \ge 1$ and $\text{col\_span} \ge 1$.
  3. $\text{row\_index} + \text{row\_span} \le \text{row\_count}$ and $\text{col\_index} + \text{col\_span} \le \text{col\_count}$.
  4. Collision / overlap rejection in the expanded $(R \times C)$ grid.
  5. Full grid coverage accounting across all cells.

---

## 4. Migration & Multi-Boundary Compatibility Specification

### 4.1 Up-Conversion Contract (CDO v1.1 $\to$ v1.2)
- Implemented in `CDOMigrationAdapter.migrate_v1_1_to_v1_2(data: dict[str, Any]) -> MigrationResult`.
- **Synthetic Evidence:** Converts legacy `pages[*].blocks` into Layer A `EvidenceFragment` records, marking `extraction_method="legacy_synthetic"` and `uncertainty_flags=("missing_legacy_provenance",)`.
- **Table Cell States:**
  - Legacy `is_blank=True` $\implies$ `state=CellState.BLANK_CONFIRMED`.
  - Non-blank empty strings $\implies$ `state=CellState.UNKNOWN`.
  - Text-populated cells $\implies$ `state=CellState.POPULATED`.
- **Archive Preservation:** The exact input dictionary is stored in `metadata.legacy_payload_archive`.
- **Audit Tagging:** Emits `schema_version="1.2.0"`, `migrated_from="1.1.0"`, and `migration_timestamp`.

### 4.2 Down-Conversion Contract (CDO v1.2 $\to$ v1.1)
- Implemented in `CDOMigrationAdapter.downgrade_v1_2_to_v1_1(cdo: CanonicalDocumentObject) -> DowngradeResult`.
- **Lossless Validation Check:**
  - Must have 0 Layer C derived entities.
  - Must have 0 Layer D domain annotations or inconsistencies.
  - All table cells must be either `POPULATED` or `BLANK_CONFIRMED`.
- **Fast Failure:** If any information would be lost (e.g. `UNMAPPED` cells, `EXTRACTION_FAILED` cells, domain annotations), raises `IncompatibleSchemaDowngradeError`. Never silently discard data.

### 4.3 Multi-Boundary Compatibility Contracts

| System Boundary | Compatibility Mechanism | Verification Method |
| :--- | :--- | :--- |
| **1. Python Properties** | `@property` accessors for `pages`, `tables`, `blocks`, `values`, `document_id` on `CanonicalDocumentObject`. | Unit tests asserting legacy access patterns succeed without deprecation. |
| **2. Pydantic Models** | `CanonicalDocumentObject` validates native v1.2. Adapter provides `from_any_version(data)`. | Round-trip unit tests on legacy and modern payloads. |
| **3. SQLite Persistence** | `CanonicalDocumentRecord` schema in `sqlite_repository.py` stores `cdo_version`. Reads invoke adapter if `"1.1.0"`. | Integration test saving and retrieving legacy and v1.2 records. |
| **4. JSON Serialization** | `model_dump_json()` emits standard JSON arrays for tuples. Fully deserializable back into tuples. | Round-trip equality tests (`cdo == CanonicalDocumentObject.model_validate_json(...)`). |
| **5. REST API Responses** | `GET /api/v1/documents/{id}/cdo` serves v1.2 with existing top-level alias fields preserved. | API contract test with `TestClient`. |
| **6. Frontend UI** | `ExtractedContent.tsx` consumes `pages` and `tables` through existing TypeScript schemas. | Verified by clean frontend build (`npm run build`). |

---

## 5. Test and Verification Baseline

### 5.1 Pre-Implementation Test Baseline (Empirically Verified)
Prior to Phase 1A implementation, the existing test baseline was established:
- **Backend Test Suite:** **796 collected tests, 796 passed (100% success rate)** across all unit and integration suites.
- **Existing CDO Tests:** 5/5 passed (`tests/unit/test_cdo_models.py`).
- **Transformation & Processor Tests:** 16/16 passed (`test_document_transformation.py`, `test_document_processors.py`).
- **Layered Validation Tests:** 6/6 passed (`test_layered_validation.py`).
- **API Unit Tests:** 18/18 passed (`test_api_*.py`).
- **Frontend Build:** Built cleanly in 429ms (`docagent-frontend@0.1.0 build`, `tsc && vite build`).

### 5.2 Phase 1A Targeted Test Plan
Phase 1A will implement two dedicated test modules:

1. **`tests/unit/test_cdo_v1_2_models.py`:**
   - **Deep Immutability Tests:**
     - Assert `cdo.revision_number = 2` raises `ValidationError`.
     - Assert `cdo.reconstruction.pages[0].table_ids.append(...)` raises `AttributeError` (tuple has no append).
     - Assert mutating cell coordinates raises `ValidationError`.
     - Assert passing unexpected extra fields raises `ValidationError` (`extra="forbid"`).
   - **Table Cell State Tests:**
     - Assert `CellState` values: `BLANK_CONFIRMED`, `POPULATED`, `UNKNOWN`, `UNMAPPED`, `EXTRACTION_FAILED`.
     - Assert `cell.is_blank` returns `True` only for `BLANK_CONFIRMED`.
     - Assert `UNMAPPED` cell returns `cell.is_blank == False`.
   - **Table Grid Geometric Validation Tests:**
     - Assert valid table passes `validate_grid_geometry()` with 0 errors.
     - Assert out-of-bounds cell coordinate is caught.
     - Assert negative span (`row_span=0`) is caught.
     - Assert overlapping cells are caught.
     - Assert missing/unaccounted grid positions are caught.
   - **Serialization Round-Trip Tests:**
     - Assert `model_dump_json()` $\implies$ `model_validate_json()` produces identical object.

2. **`tests/unit/test_cdo_migration.py`:**
   - **v1.1 $\to$ v1.2 Migration Tests:**
     - Up-convert real Phase 2 CDO v1.1.0 JSON fixture.
     - Verify Layer A evidence fragments created with synthetic flag.
     - Verify Layer B pages and tables mapped accurately.
     - Verify `metadata.legacy_payload_archive` contains original payload.
     - Verify legacy property accessors (`cdo.pages`, `cdo.tables`, `cdo.blocks`) work seamlessly.
   - **v1.2 $\to$ v1.1 Downgrade Tests:**
     - Assert lossless CDO down-converts cleanly to v1.1 structure.
     - Assert CDO with `UNMAPPED` or `EXTRACTION_FAILED` cells raises `IncompatibleSchemaDowngradeError`.
     - Assert CDO with Layer C entities or Layer D annotations raises `IncompatibleSchemaDowngradeError`.
     - Verify zero silent dropping of information.

---

## 6. Risks, Failure Modes & Rollback Strategy

| Identified Risk | Severity | Mitigation Strategy | Rollback Action |
| :--- | :---: | :--- | :--- |
| **Accidental In-Place List Mutation** | High | Enforce `tuple[T, ...]` across all schema models and test mutation rejection. | Pydantic model rejects non-tuple or immutable sequences. |
| **Unmapped Cell Masquerading as Blank** | High | Enforce `CellState` enum. An unmapped cell has `state=CellState.UNMAPPED` and `is_blank=False`. | Active QA Gate 4 rejects unverified blanks. |
| **Silent Data Loss during Downgrade** | High | Enforce `IncompatibleSchemaDowngradeError` for any lossy down-conversion attempt. | Prevent downgrade; serve v1.2 or reject request. |
| **Regression in Existing 796 Tests** | Critical | Implement property proxies on `CanonicalDocumentObject` matching v1.1 signatures. | Revert to baseline commit `6a7c83b`. |

---

## 7. Step-by-Step Phase 1A Implementation Execution Order

When Phase 1A is authorized for execution, the steps will strictly be:

1. **Step 1: Write Phase 1A Test Suites (TDD):**
   - Create `tests/unit/test_cdo_v1_2_models.py` covering layers, deep immutability, cell states, grid validation, and serialization.
   - Create `tests/unit/test_cdo_migration.py` covering v1.1 $\to$ v1.2 migration and lossless/lossy downgrade.
2. **Step 2: Implement CDO v1.2 Data Models:**
   - Update `src/docagent/document_intelligence/canonical_document/models.py` with Layers A, B, C, D, `CellState`, immutable tuples, and property accessors.
3. **Step 3: Implement Migration Adapter:**
   - Implement `CDOMigrationAdapter` in `src/docagent/document_intelligence/canonical_document/migration.py`.
4. **Step 4: Update SQLite Persistence Deserializer:**
   - Ensure `src/docagent/persistence/sqlite_repository.py` handles tuple-based v1.2 serialization and automatically invokes `CDOMigrationAdapter` on v1.1 records.
5. **Step 5: Run Full Test Suite & Frontend Build:**
   - Run `pytest tests/` (verify 810+ tests pass, 0 failures).
   - Run `cd frontend && npm run build` (verify 0 TypeScript errors).
6. **Step 6: Update Graphify & Commit Phase 1A:**
   - Run `graphify update .` and commit changes.
