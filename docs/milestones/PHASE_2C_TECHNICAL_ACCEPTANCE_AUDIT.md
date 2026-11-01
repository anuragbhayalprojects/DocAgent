# DOCAGENT — PHASE 2C INDEPENDENT TECHNICAL ACCEPTANCE AUDIT

**Date:** 2026-11-01  
**Auditor:** Independent Technical Acceptance Auditor  
**Audit Branch:** `audit/phase-2c-acceptance`  
**Audited Branch:** `feature/phase-2c-document-understanding`  
**Audited Commit:** `a88a12c` (with doc update `22299fe`)  
**Verified Baseline/Parent:** `98381a7` (`audit/phase-2b-remediation`)  
**Milestone Under Audit:** Phase 2C – Document Understanding, Semantic Classification and Canonical Document Object (CDO)  
**Implementation Report:** `docs/milestones/PHASE_2C_IMPLEMENTATION_REPORT.md`  
**Architecture Record:** `docs/decisions/ADR-0024-document-understanding-and-cdo.md`  

---

## 1. Executive Summary & Audit Verdict

An independent, rigorous technical acceptance audit of **Phase 2C (Document Understanding, Semantic Classification & Canonical Document Object)** was conducted in accordance with the DocAgent Product Blueprint, Final Architecture, Agent Constitution, and Architectural Decision Records (ADR-0003, ADR-0004, ADR-0005, ADR-0009, ADR-0013, ADR-0014, ADR-0017, and ADR-0024).

The audit established that Phase 2C has delivered an extensive, well-engineered, and modular document understanding foundation comprising an extensible YAML-driven taxonomy with 10 business domains, a 5-layer deterministic validation engine, comprehensive CDO v1 Pydantic models, and 5 governed tools running under strict subprocess isolation.

However, detailed empirical and adversarial testing uncovered two **HIGH** severity defects in the value extraction engine, as well as three **MEDIUM** and four **LOW** severity architectural, structural, and documentation discrepancies:
1. **2C-H01 (HIGH):** `MONETARY_PATTERN` regex truncates South Asian / Indian comma-separated figures (e.g. `₹1,25,00,000` is truncated to `1.0 INR` and `₹12,50,000` to `12.0 INR`) because it assumes Western 3-digit comma grouping.
2. **2C-H02 (HIGH):** `MONETARY_PATTERN` ignores leading minus signs (`-`) and enclosing accounting parentheses (`( ... )`), inverting financial losses and deficits to positive amounts.
3. **2C-M01 (MEDIUM):** Top-level `CanonicalDocumentObject` is left mutable (omits `frozen=True`) to allow in-place mutation of `cdo.validation_report` in `service.py`, violating the immutability guarantee.
4. **2C-M02 (MEDIUM):** Section 9 of the Implementation Report presents a fabricated SQLite DDL schema with 10 non-existent columns and foreign key constraints that do not match the actual code in `sqlite_repository.py`.
5. **2C-M03 (MEDIUM):** `SectionIdentifier` fails to recognize multi-letter Roman numerals (`II.`, `III.`, `IV.`) and legal schedules/annexures (`Schedule 1`, `Annexure A`), causing subsequent document sections to be swallowed into preceding headings.

### Final Acceptance Verdict

# **NOT ACCEPTED**

**Phase 2D Authorization Decision:** **BLOCKED**  
Phase 2D must remain blocked until the identified High and Medium findings are resolved via a dedicated acceptance remediation patch branch (`fix/phase-2c-acceptance-remediation`) and independently re-audited.

---

## 2. Mandatory Graphify Protocol Compliance

| Check | Requirement | Result | Status |
| :--- | :--- | :--- | :---: |
| **Package & CLI Availability** | `graphifyy` (v0.9.100) installed | Installed into `.venv` with Tree-sitter AST parsers | **COMPLETE** |
| **Environment Configuration** | Interpreter & Root tracking | `.graphify_python` and `.graphify_root` configured | **COMPLETE** |
| **Graph Generation** | Rebuilt across active codebase | 237 files parsed, 3,606 nodes, 8,821 edges, 182 communities | **COMPLETE** |
| **Traversal & Navigation** | `query`, `explain`, and `path` live | BFS query, node explanation, and shortest path verified | **COMPLETE** |
| **Working Tree Cleanliness** | Graphify artifacts git-ignored | `graphify-out/` git-ignored, working tree clean | **COMPLETE** |

**Graphify Status:** **COMPLETE** (representing commit `22299fe` on `feature/phase-2c-document-understanding`).

---

## 3. Files and Modules Inspected

The following modules were independently audited against architecture specifications, security policies, and test fixtures:

```
src/docagent/
├── document_intelligence/
│   ├── canonical_document/
│   │   ├── __init__.py
│   │   └── models.py                   # Audited: CDO v1 Pydantic specification, immutability, coordinates
│   ├── classification/
│   │   ├── __init__.py
│   │   ├── classifier.py               # Audited: Page/doc classification, segment boundaries, mixed docs
│   │   └── taxonomy.py                 # Audited: TaxonomyManager, alias indexing, dynamic registration
│   ├── document_understanding/
│   │   ├── __init__.py
│   │   ├── entities.py                 # Audited: EntityExtractor, asserted relationships vs co-occurrence
│   │   ├── sections.py                 # Audited: SectionIdentifier, H1-H3 hierarchy, clauses, headings
│   │   ├── service.py                  # Audited: DocumentUnderstandingService, atomic JSON, SQLite writes
│   │   └── values.py                   # Audited: ValueExtractor, currency, date, percentage, ratio regexes
│   ├── validation/
│   │   ├── __init__.py
│   │   ├── models.py                   # Audited: ResultClassification, ValidationReport, ValidationIssue
│   │   └── validator.py                # Audited: LayeredDocumentValidator 5-layer verification
│   ├── tools/
│   │   ├── build_cdo_tool.py           # Audited: construct_canonical_document governed tool
│   │   ├── classify_document_tool.py   # Audited: classify_document governed tool
│   │   ├── extract_entities_tool.py    # Audited: extract_entities_and_values governed tool
│   │   ├── identify_sections_tool.py   # Audited: identify_sections governed tool
│   │   └── validate_cdo_tool.py        # Audited: validate_canonical_document governed tool
│   └── __init__.py
├── persistence/
│   ├── repository.py                   # Audited: CanonicalDocumentRecord protocol
│   └── sqlite_repository.py            # Audited: canonical_documents DDL, indices, CRUD queries
config/
├── document_taxonomy/
│   └── taxonomy.yaml                   # Audited: 10 domains, types, subtypes, aliases, segments
└── tools/
    └── registry.yaml                   # Audited: SUBPROCESS_ISOLATED declarations, timeouts, schemas
docs/
├── decisions/ADR-0024-document-understanding-and-cdo.md
└── milestones/PHASE_2C_IMPLEMENTATION_REPORT.md
```

---

## 4. Detailed Audit Findings by Dimension

### A. Tri-Layer Architecture (ADR-0003)
- **Status:** **PASS**
- **Evidence:** Grepping across `src/docagent/document_intelligence/` confirms zero coupling to `task_id`, `agent_core`, `planner`, or `user_intent`. Physical file identification remains isolated in Phase 2A/2B models, while semantic document understanding is self-contained. User intent and autonomy decisions remain exclusively in Agent Core.

### B. Canonical Document Object (CDO) Specification (ADR-0005, ADR-0024)
- **Status:** **PARTIAL** (Defect 2C-M01 identified)
- **Findings:**
  - **Schema & Versioning:** `CDO_SCHEMA_VERSION = "1.0.0"` and `CDO_PROCESSING_VERSION = "2.3.0"` are explicitly present. JSON serialization roundtrip (`model_dump_json()` $\rightarrow$ `model_validate_json()`) is lossless.
  - **Immutability Inconsistency (2C-M01):** All 16 nested child models (`DocumentIdentity`, `DocumentMetadata`, `ClassificationLabel`, `CDOPage`, `DocumentSection`, `CDOTable`, `CDOEntity`, etc.) declare `model_config = ConfigDict(frozen=True)`. However, `CanonicalDocumentObject` itself omitted `frozen=True` because `service.py:184` mutates `cdo.validation_report` in-place.
  - **Text Block Granularity:** `CDOPage` stores `reading_order_blocks: list[str]` (block IDs) and `DocumentSection` stores `block_ids: list[str]`. The actual body paragraph text is not embedded in the CDO, requiring consumers needing raw paragraph text to join with `DocumentExtractionResult`.

### C. Taxonomy & Classification Engine (ADR-0004)
- **Status:** **PARTIAL** (Defect 2C-L03 identified)
- **Findings:**
  - `TaxonomyManager` cleanly indexes 10 domains and supports dynamic runtime registration (`register_type`).
  - Unknown documents cleanly fall back to `general.other_unknown` with 0.0 confidence without hallucinating unrelated classifications.
  - **Omission in Typical Segments (2C-L03):** `annual_report` in `taxonomy.yaml` omits `audit_report` from its `typical_segments`. Consequently, a standard corporate annual report containing an auditor's report is falsely flagged as `is_mixed_document=True`.

### D. Section & Structural Identification
- **Status:** **PARTIAL** (Defect 2C-M03 identified)
- **Findings:**
  - H1-H3 sections with parent-child linkage and clause extraction work well for standard numeric headings (`1. `, `1.1`).
  - **Roman Numerals & Legal Schedules (2C-M03):** `HEADING_NUMBER_PATTERN` only matches single-character headings (`[0-9]+|[A-Z]`). Multi-letter Roman numerals (`II.`, `III.`, `IV.`, `VII.`) and legal schedules (`Schedule 1`, `Annexure A`, `Exhibit B`) fail to match. This causes subsequent sections to be swallowed into preceding headings.
  - Unheaded documents safely fall back to a single `Document Content` root section.

### E. Entity & Relationship Extraction
- **Status:** **PARTIAL** (Defect 2C-L02 identified)
- **Findings:**
  - **Evidence Grounding:** Entity mentions have genuine page numbers and bounding box coordinates.
  - **No Co-Occurrence Hallucination:** Co-occurring entities in the same sentence or paragraph generate zero relationships (`assert len(rels) == 0`). Relationships are emitted strictly upon syntactic assertion (`subsidiary_of`, `director_of`, `owns`).
  - **Ampersand Clipping (2C-L02):** Unspaced corporate initialisms (`L&T Infotech Limited`, `M&M Financial Services Ltd`) are clipped to `T Infotech Limited` and `M Financial Services Ltd` due to regex word boundary assumptions.

### F. Value Extraction & Normalization
- **Status:** **FAIL** (Defects 2C-H01, 2C-H02, and 2C-L01 identified)
- **Findings:**
  - **Indian Comma Truncation (2C-H01):** `MONETARY_PATTERN` uses `(?:,[0-9]{3})*`, which strictly requires 3-digit comma groups. South Asian 2-digit comma grouping (`1,25,00,000` or `12,50,000`) breaks matching, causing `₹1,25,00,000` to be extracted as `1.0 INR`.
  - **Negative Parentheses Inversion (2C-H02):** Accounting parentheses `(USD 750,000)` and minus signs `-USD 500,000` are stripped or ignored, extracting financial losses as positive numbers.
  - **Rs. Currency Normalization (2C-L01):** Due to case-mismatch on `"Rs.".upper()`, values like `Rs. 25 lakh` fail to normalize to ISO `"INR"`, preserving raw `"Rs."`.

### G. Evidence & Provenance
- **Status:** **PASS**
- **Evidence:** All extracted values, entity mentions, table cells, figures, and sections maintain valid `evidence_ref` strings referencing origin pages, block IDs, and bounding boxes in PDF points.

### H. Layered Validation Foundation
- **Status:** **PARTIAL** (Defect 2C-L04 identified)
- **Findings:**
  - `LayeredDocumentValidator` executes 5 deterministic validation layers.
  - **Scope Overstatement (2C-L04):** `MATHEMATICAL` only validates table grid indices (`row < row_count`), performing no arithmetic reconciliation. `CROSS_DOCUMENT` only validates entity foreign keys within the same CDO, performing no multi-document reconciliation.
  - Inverted coordinate checks are only applied to entity mentions, omitting tables, figures, and headings.

### I. Persistence & Recovery
- **Status:** **PARTIAL** (Defect 2C-M02 identified)
- **Findings:**
  - **Atomic JSON Artifacts:** Uses temporary file write followed by atomic rename (`temp_path.replace(target_path)`), preventing partial writes.
  - **Documentation vs. Schema Discrepancy (2C-M02):** Section 9 of the Implementation Report presents a fabricated SQLite DDL schema with 10 non-existent columns and foreign key constraints not present in `sqlite_repository.py`.

### J. Tool Registry & Governance
- **Status:** **PASS**
- **Evidence:** All 5 tools (`classify_document`, `identify_sections`, `extract_entities_and_values`, `construct_canonical_document`, `validate_canonical_document`) are registered in `config/tools/registry.yaml` with `execution_mode: SUBPROCESS_ISOLATED`. Live execution through `PermissionBroker` + `SubprocessRunner` + `worker.py` in dedicated OS child processes was verified.

### K. Security
- **Status:** **PASS**
- **Evidence:** Path traversal (`/etc/passwd`) is independently blocked at three levels: (1) `PolicyEngine` returns `DENY`, (2) `SubprocessRunner` raises `PermissionError`, and (3) child `worker.py` enforces `validate_workspace_path`. Untrusted document text is never executed as shell instructions.

---

## 5. Findings Register

| ID | Severity | Affected File & Lines | Description |
| :--- | :---: | :--- | :--- |
| **2C-H01** | **HIGH** | `values.py:64-67` | South Asian / Indian comma grouping (`₹1,25,00,000`) truncated to `1.0 INR` due to Western 3-digit comma regex assumption. |
| **2C-H02** | **HIGH** | `values.py:64-67, 124-135` | Negative accounting parentheses `(USD 750,000)` and minus signs inverted to positive numbers. |
| **2C-M01** | **MEDIUM** | `canonical_document/models.py:408` & `service.py:184` | Top-level `CanonicalDocumentObject` left mutable (omits `frozen=True`) to allow in-place mutation of `cdo.validation_report`. |
| **2C-M02** | **MEDIUM** | `PHASE_2C_IMPLEMENTATION_REPORT.md:220-243` vs `sqlite_repository.py:180-197` | Implementation report documents fabricated SQLite DDL with 10 non-existent columns and foreign key constraints. |
| **2C-M03** | **MEDIUM** | `sections.py:23-28, 70-95` | `SectionIdentifier` fails to recognize multi-letter Roman numerals (`II.`, `IV.`) and legal schedules (`Schedule 1`, `Annexure A`), swallowing subsequent content into preceding headings. |
| **2C-L01** | **LOW** | `values.py:34-35, 129` | Currency normalization case mismatch: `"Rs.".upper()` fails `CURRENCY_MAP` lookup, preserving raw `"Rs."` instead of ISO `"INR"`. |
| **2C-L02** | **LOW** | `entities.py:27-30` | Company names with unspaced internal ampersands (`L&T Infotech Limited`) clipped to `T Infotech Limited`. |
| **2C-L03** | **LOW** | `taxonomy.yaml:55-65` | `annual_report` omits `audit_report` from `typical_segments`, causing standard annual reports to be flagged as mixed documents. |
| **2C-L04** | **LOW** | `validator.py:273-360` | Over-claiming validation scope: `MATHEMATICAL` only checks table grid bounds; `CROSS_DOCUMENT` only checks intra-CDO entity keys. |

---

## 6. Verification Gates & Execution Evidence

| Quality Gate | Requirement | Executed Command | Result | Status |
| :--- | :---: | :--- | :---: | :---: |
| **Pytest Suite** | 100% pass | `pytest tests/` | **287 passed** in 11.46s | **PASS** |
| **Code Coverage** | $\ge 90\%$ | `pytest --cov=src/docagent` | **93% total** (92% `document_intelligence`) | **PASS** |
| **Ruff Format** | Zero diff | `ruff format --check src tests` | 164 files formatted, 0 errors | **PASS** |
| **Ruff Lint** | Zero warnings | `ruff check src tests` | All checks passed, 0 errors | **PASS** |
| **Mypy Typing** | Strict check | `mypy src tests scripts` | Success: 165 source files checked | **PASS** |
| **Phase 0 Check** | Zero errors | `python scripts/verify_phase0.py` | All Phase 0 checks passed | **PASS** |

---

## 7. Recommended Remediation Plan

To resolve findings and achieve acceptance, the following remediation tasks should be executed on branch `fix/phase-2c-acceptance-remediation`:

1. **Remediate 2C-H01 & 2C-H02 (Value Extraction):**
   - Update `MONETARY_PATTERN` in `values.py` to support optional leading minus signs, optional enclosing parentheses, and flexible comma grouping matching both Western (`1,000,000`) and Indian (`1,25,00,000`) partitioning.
   - Detect enclosing parentheses or minus signs to set `normalized_amount = -abs(normalized_amount)`.
2. **Remediate 2C-L01 (Currency Map):**
   - Normalize lookup keys in `CURRENCY_MAP` so `"RS."` and `"RS"` resolve to `"INR"`.
3. **Remediate 2C-M01 (CDO Immutability):**
   - Add `model_config = ConfigDict(frozen=True)` to `CanonicalDocumentObject` in `canonical_document/models.py`.
   - Update `service.py:184` to use `cdo = cdo.model_copy(update={"validation_report": validation_report})`.
4. **Remediate 2C-M02 (Documentation Alignment):**
   - Update Section 9 of `docs/milestones/PHASE_2C_IMPLEMENTATION_REPORT.md` to present the exact DDL schema implemented in `sqlite_repository.py`.
5. **Remediate 2C-M03 (Roman Numerals & Schedules):**
   - Expand `HEADING_NUMBER_PATTERN` in `sections.py` to support Roman numerals (`^(?:[0-9]+|[A-Z]|[IVXLCDM]+)\.\s+(.*)$`).
   - Extend `CLAUSE_PATTERN` to support `Schedule`, `Annexure`, `Exhibit`, and `Appendix`.
6. **Remediate 2C-L02 & 2C-L03 (Entities & Taxonomy):**
   - Update `COMPANY_SUFFIX_PATTERN` in `entities.py` to allow `&` within the initial capitalized token.
   - Add `audit_report` to `typical_segments` of `annual_report` in `config/document_taxonomy/taxonomy.yaml`.
7. **Add Comprehensive Regression Tests:**
   - Add targeted test cases for Indian currency grouping, negative monetary values, Roman numeral headings, and CDO immutability to `tests/unit/test_structure_and_entities.py` and `tests/unit/test_cdo_models.py`.
8. **Update Graphify & Request Independent Re-Audit.**
