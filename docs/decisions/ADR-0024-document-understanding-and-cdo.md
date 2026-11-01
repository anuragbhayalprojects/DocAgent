# ADR-0024: Document Understanding, Semantic Classification and Canonical Document Object (CDO) Architecture

## Context
Phase 2C of DocAgent establishes the general-purpose Document Understanding layer. This layer transforms parsed, OCR-processed, and layout-analyzed document data into structured, evidence-grounded representations consumable by Agent Core, tools, skills, and governed workflows.

Key architectural and governance principles:
1. **Strict Separation of Understanding Dimensions (ADR-0003):**
   - **File Identification & Inspection (Phase 2A/2B):** Determines physical format, MIME type, file size, integrity checksums, and modality (digital/scanned/mixed).
   - **Document Understanding & Classification (Phase 2C):** Establishes business domain, document taxonomy type, subtype, multi-label profiles, segment boundaries, structural hierarchy, entities, and normalized values.
   - **User Intent (Agent Core):** User objectives and analytical goals remain strictly owned by Agent Core execution loop and planner; document understanding never guesses or conflates user goals with document content.
2. **Canonical Document Object (CDO) v1 Specification (ADR-0005):**
   - The CDO provides an immutable, lossless, evidence-grounded contract across 10 core dimensions: (A) Identity, (B) Metadata, (C) Multi-label & segment classification, (D) Page representations, (E) Structural hierarchy (H1-H3 sections, clauses, headings, paragraphs, lists, captions), (F) Tables, (G) Figures/charts, (H) Grounded entities and syntactically asserted relationships, (I) Extracted & normalized values (monetary, percentage, ratio, date, period), and (J) Layered validation reports.
3. **Explicit Result Classification Semantics (ADR-0013):**
   - All extracted fields, values, entities, and relationships must explicitly declare their provenance classification via `ResultClassification`:
     - `EXTRACTED`: Directly extracted from document text or structure.
     - `CALCULATED`: Computed through deterministic formula or mathematical derivation.
     - `INFERRED`: Derived via statistical classifier, alias matching, or language model reasoning.
     - `CORRECTED`: Overridden through human approval or verified audit intervention.
     - `UNVERIFIED`: Extracted without conclusive validation corroboration.
4. **No Baseless Relationships from Co-Occurrence:**
   - Under Agent Constitution Principle 1 (Truth & Evidence Grounding), two entities merely appearing in the same document or sentence **never** generate a relationship. Relationships (`subsidiary_of`, `director_of`, `owns`) are emitted **only** when explicitly asserted through syntactic relational patterns with traceable evidence references.
5. **Multi-Layered Deterministic Validation Foundation:**
   - Layered validation independent of LLM hallucination:
     - `SOURCE_GROUNDING`: Verifies page numbers exist, bounding boxes are non-inverted ($r \ge l, t \ge b$), and evidence references match valid page patterns.
     - `EXTRACTION`: Verifies non-negative page dimensions and table cell density bounds.
     - `SEMANTIC_TYPE`: Verifies dates conform to ISO 8601 (`YYYY-MM-DD`) and percentages fall within plausible domain bounds.
     - `MATHEMATICAL`: Verifies table grid dimensions ($row < row\_count, col < col\_count$).
     - `CROSS_DOCUMENT`: Verifies relational integrity (source and target entities exist, no self-referential relations).
6. **Extensible, Non-Closed Taxonomy via External Configuration (ADR-0004):**
   - Document taxonomy is externalized in `config/document_taxonomy/taxonomy.yaml` and loaded via `TaxonomyManager`.
   - Initial 10 business domains: `general`, `financial`, `accounting`, `legal`, `corporate`, `regulatory`, `investment`, `commercial`, `technical`, `operational`.
   - Dynamic runtime registration allows new document types and subtypes to be registered without source code changes.
7. **Governed Subprocess Isolation & Tool Integration (ADR-0017):**
   - In accordance with ADR-0017, document-processing tools (`classify_document`, `identify_sections`, `extract_entities_and_values`, `construct_canonical_document`, `validate_canonical_document`) run strictly under `ToolExecutionMode.SUBPROCESS_ISOLATED` with hard execution timeouts and workspace containment checks.
8. **Dual Persistence Model (ADR-0009, ADR-0014):**
   - CDO instances are atomically persisted as JSON artifacts (`data/artifacts/cdos/{document_id}.json`).
   - Summary relational metadata and validation statuses are indexed in SQLite WAL storage (`canonical_documents` table).

## Decision
1. **Domain Models & Enums:**
   - Implement `CanonicalDocumentObject` and supporting domain models in `src/docagent/document_intelligence/canonical_document/models.py`.
   - Implement `ResultClassification`, `ValidationLayer`, `ValidationSeverity`, `ValidationStatus`, `ValidationIssue`, and `ValidationReport` in `src/docagent/document_intelligence/validation/models.py`.
2. **Taxonomy & Classification Engine:**
   - Implement `TaxonomyManager` in `src/docagent/document_intelligence/classification/taxonomy.py` with alias indexing and dynamic registration.
   - Implement `DocumentClassifier` in `src/docagent/document_intelligence/classification/classifier.py` supporting page-level, document-level, multi-label, and mixed document segment classification.
3. **Structure, Entity & Value Extractors:**
   - Implement `SectionIdentifier` in `src/docagent/document_intelligence/document_understanding/sections.py` extracting H1-H3 sections, clauses, and headings with parent-child linkage.
   - Implement `EntityExtractor` in `src/docagent/document_intelligence/document_understanding/entities.py` extracting grounded entities and syntactically asserted relationships only.
   - Implement `ValueExtractor` in `src/docagent/document_intelligence/document_understanding/values.py` normalizing currencies, percentages, ratios, ISO dates, and fiscal periods.
4. **Validation Engine:**
   - Implement `LayeredDocumentValidator` in `src/docagent/document_intelligence/validation/validator.py` executing 5-layer deterministic verification.
5. **Understanding Pipeline & Persistence:**
   - Implement `DocumentUnderstandingService` in `src/docagent/document_intelligence/document_understanding/service.py` orchestrating extraction, classification, understanding, CDO creation, validation, and atomic storage.
   - Extend `TaskRepository` and `SQLiteTaskRepository` with `canonical_documents` table DDL and query/mutation methods.
6. **Governed Tool Integration:**
   - Expose 5 tools in `src/docagent/document_intelligence/tools/` and register them in `config/tools/registry.yaml` under `SUBPROCESS_ISOLATED` mode:
     - `classify_document`
     - `identify_sections`
     - `extract_entities_and_values`
     - `construct_canonical_document`
     - `validate_canonical_document`

## Consequences
- **Positive:** Universal, document-agnostic understanding foundation capable of supporting financial, legal, corporate, regulatory, and general documents.
- **Positive:** Complete evidence traceability and provenance grounding; every entity and section links to coordinates or block evidence references.
- **Positive:** Elimination of relationship hallucination through strict syntactic assertion requirements.
- **Positive:** Zero code modification required to introduce new document domains or types via `taxonomy.yaml` or `TaxonomyManager.register_type`.
- **Positive:** Full ADR-0017 compliance; heavy document parsing and understanding tasks execute in isolated subprocesses with hard timeout limits.
- **Negative:** Highly complex multi-line text blocks with overlapping headings require heuristic line-level partitioning.
