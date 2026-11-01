# ADR-0025: Document Transformation, Template-Driven Report Generation, and Governed Export Engine

## Context
Following the completion and independent acceptance of Phase 2C (Document Understanding, Semantic Classification, and Canonical Document Object), Phase 2D implements the transformation, report synthesis, and deliverable export capabilities for DocAgent.

DocAgent is a general-purpose, autonomous, persistent, local-first document intelligence agent. Ingested documents (financial filings, legal contracts, corporate filings, technical reports) parsed into Canonical Document Objects (CDO) must be synthesized and delivered in structured formats consumable by agent workflows, tools, human stakeholders, and external downstream systems.

Key architectural and governance principles:
1. **Deterministic, Zero-LLM Document Transformation (ADR-0005, ADR-0014):**
   - The CDO serves as the single source of truth. Document transformation into consumption formats (Structured JSON, Markdown, Normalised Tables, Structured Findings, Evidence-Linked Content) is completely deterministic and requires zero language model calls.
   - All provenance coordinates, page anchors, bounding boxes, confidence values, and epistemological result classifications (`EXTRACTED`, `CALCULATED`, `INFERRED`, `CORRECTED`, `UNVERIFIED`) must be preserved without loss.
2. **Template-Driven Report Generation Architecture:**
   - Reports are structured deliverables adhering to externalized declarative YAML schemas in `config/report_templates/`.
   - Five standard report types are supported:
     - `general_summary`: Executive summary, metadata, high-level structure, top findings, and provenance.
     - `extraction_report`: Technical inventory of extracted tables, blocks, figures, entities, and quality metrics.
     - `findings_report`: Synthesized quantitative metrics, named entities, and complete evidence audit trails.
     - `analytical_report`: Deep analytical breakdown, structural themes, cross-table metrics, and explicit analytical boundaries.
     - `comparison_report`: Multi-document structural comparative scope, page/table deltas, and table inventories. Note: Multi-document comparison is strictly structural; semantic line-item reconciliation across fiscal periods, currency normalisation, and ratio reconciliations are explicitly deferred to Phase 3 analytical skills.
   - Template schemas specify section titles, required vs. optional sections, element types, and ordering.
3. **Spreadsheet Formula Injection Defense and Numeric Preservation (CWE-1236 / DDE):**
   - Spreadsheet applications (Excel, Google Sheets, LibreOffice Calc) automatically interpret cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r` as formulas or shell execution commands, even when preceded by leading whitespace.
   - All string outputs exported to CSV or XLSX pass through `sanitize_for_spreadsheet()`.
   - Strictly recognized numeric strings (e.g. `-1250000`, `-0.25`, negative percentages `-12.5%`, Indian comma grouping `-12,34,567.89`, currency figures `-$1,234.56`, and accounting negatives `(100.50)`) are recognized via strict syntax validation and preserved without text-escaping quotes.
   - Untrusted strings containing formula triggers (including after leading whitespace) are neutralized by prepending an apostrophe (`'`).
4. **Workspace Path Containment, Safe Overwrite, and Atomic File Delivery (ADR-0008, ADR-0017):**
   - All export file operations enforce workspace boundary containment via `validate_workspace_path(path, is_output=True)`. Deliverable exports attempting to write to unauthorized paths (e.g. `/tmp`, `..`) are rejected with `PermissionError`.
   - Explicit safe overwrite control: `overwrite: bool = False` is enforced by default across `ExportOptions`, `atomic_export_write()`, and `ExportManager`. Destination files cannot be silently overwritten; pre-existing targets raise structured `FileExistsError` unless `overwrite=True` is explicitly specified.
   - Exports are written atomically: files are staged in a temporary file in the destination directory, synced, hashed via SHA-256, and promoted via cross-platform atomic no-clobber linking (`os.link`) or replacement (`os.replace`). Temporary files are guaranteed cleaned up on failure.
5. **Permissive Licensing and Follow-On Strategy:**
   - Deliverable exports utilize permissively licensed libraries: `openpyxl` (MIT) for XLSX and `python-docx` (MIT) for DOCX.
   - Direct high-fidelity PDF typesetting (which requires heavyweight headless browsers or complex native rendering binaries) is formally documented as a follow-on adapter; users are directed to DOCX or Markdown.
6. **Subprocess Isolation for Document Tools (ADR-0017):**
   - The 4 new governed tools (`transform_document`, `generate_report`, `export_report`, `validate_report_deliverable`) are registered in `config/tools/registry.yaml` under `ToolExecutionMode.SUBPROCESS_ISOLATED` with hard-kill timeouts enforced via process groups.

## Decision
1. **Document Transformation Layer:**
   - Implement `CDOTransformer` and models (`TransformationTarget`, `TransformedDocument`, `TransformedTable`, `TransformedFinding`, `EvidenceLink`) in `src/docagent/document_intelligence/transformation/`.
   - Support 5 deterministic transformation targets: `STRUCTURED_JSON`, `MARKDOWN`, `NORMALIZED_TABLES`, `STRUCTURED_FINDINGS`, `EVIDENCE_LINKED_CONTENT`.
2. **Report Generation Engine:**
   - Implement `ReportType`, `ReportSection`, `ReportTable`, `ReportFinding`, `ReportCitation`, `ReportMetadata`, and `GeneratedReport` in `src/docagent/reporting/models.py`.
   - Implement `SectionTemplate`, `ReportTemplate`, and `TemplateRegistry` in `src/docagent/reporting/templates.py`, loading templates from `config/report_templates/*.yaml` with built-in fallbacks.
   - Implement `ReportBuilder` in `src/docagent/reporting/builder.py`, generating the 5 report types.
   - Implement `ReportValidator` in `src/docagent/reporting/validator.py`, checking deliverable structure, schema completeness, and citation reference syntax. (Note: CDO ground-truth repository verification is enforced during CDO validation in Phase 2C, and semantic factuality checking is deferred to Phase 3 analytical skills).
3. **Multi-Format Export Engine:**
   - Implement `BaseExportAdapter`, `ExportFormat`, `ExportOptions`, `ExportResult`, `is_strictly_numeric_string()`, `sanitize_for_spreadsheet()`, and `atomic_export_write()` in `src/docagent/export/base.py`.
   - Implement adapters: `JSONExportAdapter`, `MarkdownExportAdapter`, `CSVExportAdapter`, `XLSXExportAdapter`, `DOCXExportAdapter`, and `PDFExportAdapter` (contract/stub).
   - Implement `ExportManager` in `src/docagent/export/manager.py` coordinating adapters, validation, overwrite protection, and post-export file verification.
4. **Governed Tools:**
   - Expose 4 governed tools in `src/docagent/document_intelligence/tools/`:
     - `TransformDocumentTool` (`transform_document`)
     - `GenerateReportTool` (`generate_report`)
     - `ExportReportTool` (`export_report`)
     - `ValidateDeliverableTool` (`validate_report_deliverable`)
   - Register the tools in `config/tools/registry.yaml` under `category: document_tools`, `autonomy_level: level_1`, and `execution_mode: SUBPROCESS_ISOLATED`.
   - Authorize path parameters (`cdo_path`, `report_path`, `deliverable_path`) in `src/docagent/tools/isolation/worker.py` and `src/docagent/tools/executor.py`.

## Consequences
- **Positive:**
  - Complete, grounded delivery pipeline from raw CDO to multi-format executive reports.
  - Zero LLM dependency for deterministic reporting and export.
  - Robust protection against CSV/XLSX formula injection and workspace escape attacks.
  - Multi-sheet Excel workbooks and styled Word documents generated locally with zero external network access.
  - 100% test pass rate and >90% coverage maintained across the codebase.
- **Negative / Constraints:**
  - Direct PDF export requires external conversion or a follow-on headless typesetting adapter.
  - Template YAML schemas must be kept synchronized with domain-specific report evolution.
