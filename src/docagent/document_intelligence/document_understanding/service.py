"""Document Understanding and Canonical Document Object (CDO) Service for DocAgent (Phase 2C).

Orchestrates full document understanding: ingestion/extraction -> structure -> classification ->
entity & relationship extraction -> value normalization -> CDO assembly -> layered validation ->
atomic JSON and SQLite persistence.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from docagent.document_intelligence.canonical_document.models import (
    CDO_PROCESSING_VERSION,
    CDO_SCHEMA_VERSION,
    CanonicalDocumentObject,
    CDODerivedData,
    CDOFigure,
    CDOInterpretation,
    CDOPage,
    CDOReconstructedDocument,
    CDOSourceEvidence,
    CDOTable,
    CDOTableCell,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentStructure,
    EvidenceFragment,
    FrozenDict,
    WordBox,
)
from docagent.document_intelligence.classification.classifier import DocumentClassifier
from docagent.document_intelligence.document_understanding.entities import EntityExtractor
from docagent.document_intelligence.document_understanding.sections import SectionIdentifier
from docagent.document_intelligence.document_understanding.values import ValueExtractor
from docagent.document_intelligence.extraction.models import (
    DocumentExtractionResult,
    ExtractedPage,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.validation.validator import LayeredDocumentValidator
from docagent.persistence.repository import CanonicalDocumentRecord, DocumentRepository

logger = logging.getLogger(__name__)


class DocumentUnderstandingService:
    """Central orchestrator for document understanding, classification, and CDO lifecycle."""

    def __init__(
        self,
        classifier: DocumentClassifier | None = None,
        section_identifier: SectionIdentifier | None = None,
        entity_extractor: EntityExtractor | None = None,
        value_extractor: ValueExtractor | None = None,
        validator: LayeredDocumentValidator | None = None,
        extraction_service: DocumentExtractionService | None = None,
        repository: DocumentRepository | None = None,
        artifacts_dir: Path | str = "data/artifacts/cdos",
    ) -> None:
        self.classifier = classifier or DocumentClassifier()
        self.section_identifier = section_identifier or SectionIdentifier()
        self.entity_extractor = entity_extractor or EntityExtractor()
        self.value_extractor = value_extractor or ValueExtractor()
        self.validator = validator or LayeredDocumentValidator()
        self.extraction_service = extraction_service or DocumentExtractionService(
            repository=repository
        )
        self.repository = repository
        self.artifacts_dir = Path(artifacts_dir)

    def process_document(
        self,
        file_path: Path | str,
        document_id: str | None = None,
    ) -> CanonicalDocumentObject:
        """Execute full end-to-end pipeline from source file to Canonical Document Object."""
        p_path = Path(file_path).resolve()
        extraction = self.extraction_service.extract_document(p_path, document_id=document_id)
        return self.build_cdo_from_extraction(extraction, file_path=p_path)

    def build_cdo_from_extraction(
        self,
        extraction: DocumentExtractionResult,
        file_path: Path | str | None = None,
    ) -> CanonicalDocumentObject:
        """Transform DocumentExtractionResult into a validated Canonical Document Object."""
        start_time = time.perf_counter()
        doc_id = extraction.document_id

        file_size = 0
        storage_ref = ""
        if file_path:
            fp = Path(file_path)
            if fp.exists():
                file_size = fp.stat().st_size
                storage_ref = str(fp)

        # 1. Classification
        classification = self.classifier.classify_document(
            pages=extraction.pages,
            document_title=extraction.original_filename,
        )

        # 2. Structural Analysis (Sections, Headings, Clauses)
        structure = self.section_identifier.identify_structure(extraction.pages)

        # 3. Entity and Relationship Extraction
        entities, relationships = self.entity_extractor.extract_entities_and_relationships(
            extraction.pages
        )

        # 4. Value and Quantitative Extraction
        values, relevant_dates, primary_period = self.value_extractor.extract_values(
            extraction.pages
        )

        # 5. Page Mapping
        cdo_pages = self._build_cdo_pages(extraction.pages, classification, structure)

        # 6. Tables Mapping
        cdo_tables = self._build_cdo_tables(extraction.pages)

        # 7. Figures Mapping
        cdo_figures = self._build_cdo_figures(extraction.pages)

        # 8. Document Identity
        identity = DocumentIdentity(
            document_id=doc_id,
            original_filename=extraction.original_filename,
            content_hash=extraction.sha256,
            mime_type="application/pdf",
            detected_format=extraction.file_format,
            file_size_bytes=file_size,
            ingested_at=extraction.started_at,
            storage_ref=storage_ref,
            schema_version=CDO_SCHEMA_VERSION,
            processing_version=CDO_PROCESSING_VERSION,
            overall_status=extraction.status,
        )

        # 9. Document Metadata
        primary_title = extraction.original_filename
        if structure.sections:
            primary_title = structure.sections[0].title

        metadata = DocumentMetadata(
            title=primary_title,
            document_type=classification.primary_label.taxonomy_id,
            subtype=classification.primary_label.subtype,
            domain=classification.primary_label.domain,
            relevant_dates=relevant_dates,
            reporting_period=primary_period,
            language="en",
            confidence=classification.primary_label.confidence,
            evidence_ref=classification.primary_label.evidence_ref,
        )

        # 10. Assemble CDO Layers (A, B, C, D)
        duration_ms = (time.perf_counter() - start_time) * 1000.0

        # Layer A: Source Evidence
        evidence_fragments: list[EvidenceFragment] = []
        for p in extraction.pages:
            for b in p.blocks:
                word_boxes = [
                    WordBox(text=s.text, bbox=s.bbox or b.bbox)
                    for s in b.spans
                    if s.text
                ]
                method_str = (
                    b.extraction_method.value
                    if hasattr(b.extraction_method, "value")
                    else str(b.extraction_method)
                )
                evidence_fragments.append(
                    EvidenceFragment(
                        evidence_id=f"doc:{doc_id}#p{p.page_number}_b{b.block_id}",
                        page_number=p.page_number,
                        raw_text=b.text,
                        bbox=b.bbox,
                        word_boxes=tuple(word_boxes),
                        extraction_method=method_str,
                        processor_name=getattr(extraction, "processor_name", "native_pdf"),
                        confidence=b.confidence if b.confidence is not None else 1.0,
                        uncertainty_flags=(),
                    )
                )
        evidence = CDOSourceEvidence(
            fragments=tuple(evidence_fragments),
            content_hash=extraction.sha256,
        )

        # Layer B: Reconstructed Document
        reconstruction = CDOReconstructedDocument(
            pages=tuple(cdo_pages),
            tables=tuple(cdo_tables),
            figures=tuple(cdo_figures),
            sections=tuple(structure.sections),
            headings=tuple(structure.headings),
            clauses=tuple(structure.clauses),
        )

        # Layer C: Derived Data
        derived_data = CDODerivedData(
            values=tuple(values),
            entities=tuple(entities),
            relationships=tuple(relationships),
        )

        # Layer D: Domain Interpretation
        interpretation = CDOInterpretation(
            primary_domain=metadata.domain,
            document_type=metadata.document_type,
            subtype=metadata.subtype,
            classification_confidence=classification.primary_label.confidence,
            classification=classification,
        )

        # Stage 4: Processing Strategy Selection & Explainability
        is_tabular = any(len(p.blocks) > 0 and classification.primary_label.domain == "financial" for p in extraction.pages) or len(cdo_tables) > 0
        if is_tabular:
            selected_route = "deterministic_native_vector_with_table_reconstruction"
            strategy_reasoning = (
                "Document contains tabular financial structures and native vector text streams. "
                "Selected deterministic parser with spatial alignment and rule-based table reconstruction."
            )
            caps_invoked = ("parse_digital_pdf", "extract_table_data", "identify_sections", "extract_entities_and_values", "validate_layered_cdo")
            caps_skipped = ("datalab_chandra_v2", "datalab_surya_layout", "tesseract_full_ocr")
        else:
            selected_route = "deterministic_native_vector"
            strategy_reasoning = (
                "Document contains standard digital vector text. "
                "Selected native vector parsing and hierarchical structure analysis."
            )
            caps_invoked = ("parse_digital_pdf", "identify_sections", "extract_entities_and_values", "validate_layered_cdo")
            caps_skipped = ("datalab_chandra_v2", "datalab_surya_layout", "tesseract_full_ocr")

        # Assemble Native CDO v1.2
        cdo = CanonicalDocumentObject(
            identity=identity,
            metadata=metadata,
            evidence=evidence,
            reconstruction=reconstruction,
            derived_data=derived_data,
            interpretation=interpretation,
            processing_history=(
                FrozenDict(
                    {
                        "stage": "processing_strategy_selection",
                        "route": selected_route,
                        "reasoning": strategy_reasoning,
                        "capabilities_invoked": caps_invoked,
                        "capabilities_skipped": caps_skipped,
                        "selected_at": datetime.now(UTC).isoformat(),
                    }
                ),
                FrozenDict(
                    {
                        "stage": "document_understanding",
                        "duration_ms": duration_ms,
                        "completed_at": datetime.now(UTC).isoformat(),
                        "sections_count": len(structure.sections),
                        "entities_count": len(entities),
                        "values_count": len(values),
                        "tables_count": len(cdo_tables),
                        "figures_count": len(cdo_figures),
                    }
                ),
            ),
            revision_number=1,
        )

        # 11. Run Layered Validation
        validation_report = self.validator.validate(cdo)
        cdo = cdo.model_copy(update={"validation_report": validation_report})

        # 12. Authoritative Persistence (DEF-03)
        artifact_file_path = str(self.artifacts_dir / f"{doc_id}.json")
        if self.repository and hasattr(self.repository, "save_cdo_artifact"):
            self.repository.save_cdo_artifact(cdo, artifact_path=artifact_file_path)
        else:
            artifact_file_path = self._persist_cdo_artifact(cdo)
            if self.repository:
                val_status = (
                    validation_report.overall_status.value
                    if validation_report and hasattr(validation_report.overall_status, "value")
                    else "VALID"
                )
                record = CanonicalDocumentRecord(
                    cdo_id=f"cdo_{doc_id}_r{cdo.revision_number}",
                    document_id=doc_id,
                    file_hash=extraction.sha256,
                    schema_version=CDO_SCHEMA_VERSION,
                    status=cdo.identity.overall_status.value if hasattr(cdo.identity.overall_status, "value") else str(cdo.identity.overall_status),
                    domain=metadata.domain,
                    document_type=metadata.document_type,
                    subtype=metadata.subtype,
                    page_count=len(cdo_pages),
                    section_count=len(structure.sections),
                    entity_count=len(entities),
                    value_count=len(values),
                    artifact_path=artifact_file_path,
                    metadata_json=json.dumps(
                        {
                            "revision_number": cdo.revision_number,
                            "validation_status": val_status,
                            "primary_label": classification.primary_label.model_dump(),
                            "is_mixed": classification.is_mixed_document,
                        }
                    ),
                    revision_number=cdo.revision_number,
                    parent_cdo_hash=cdo.parent_cdo_hash,
                )
                self.repository.save_canonical_document(record)

        return cdo

    def get_canonical_document(
        self, document_id: str, revision_number: int | None = None
    ) -> CanonicalDocumentObject | None:
        """Retrieve and deserialize a persisted CDO artifact by document_id and optional revision."""
        if self.repository and hasattr(self.repository, "load_cdo_artifact"):
            cdo = self.repository.load_cdo_artifact(document_id, revision_number=revision_number)
            if cdo is not None:
                return cdo

        target_path = self.artifacts_dir / f"{document_id}.json"
        if not target_path.exists():
            return None

        try:
            with target_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return CanonicalDocumentObject.model_validate(data)
        except Exception as e:
            logger.error("Failed to deserialize CDO artifact for %s: %s", document_id, e)
            return None

    def _build_cdo_pages(
        self,
        pages: Sequence[ExtractedPage],
        classification: DocumentClassification,
        structure: DocumentStructure,
    ) -> list[CDOPage]:
        """Convert ExtractedPage models to enriched CDOPage representations."""
        cdo_pages: list[CDOPage] = []
        for p in pages:
            # Blocks in reading order
            sorted_blocks = sorted(p.blocks, key=lambda b: b.reading_order)
            b_ids = [b.block_id for b in sorted_blocks]

            # Find active sections spanning this page
            active_sections = [
                s.section_id
                for s in structure.sections
                if s.page_range[0] <= p.page_number <= s.page_range[1]
            ]

            p_labels = classification.page_classifications.get(p.page_number, [])

            cdo_pages.append(
                CDOPage(
                    page_number=p.page_number,
                    width_pts=p.width_pts,
                    height_pts=p.height_pts,
                    rotation=p.rotation,
                    modality=p.modality,
                    provenance=p.extraction_method,
                    status="partial" if p.errors else "success",
                    errors=p.errors,
                    warnings=p.warnings,
                    reading_order_blocks=b_ids,
                    classification=p_labels,
                    sections=active_sections,
                    evidence_ref=f"page:{p.page_number}",
                )
            )
        return cdo_pages

    def _build_cdo_tables(self, pages: Sequence[ExtractedPage]) -> list[CDOTable]:
        """Convert extracted tables into canonical CDOTable models."""
        cdo_tables: list[CDOTable] = []
        for p in pages:
            for t in p.tables:
                headers: list[str] = []
                for cell in t.cells:
                    if cell.is_header and cell.text:
                        headers.append(cell.text)

                cdo_tables.append(
                    CDOTable(
                        table_id=t.table_id,
                        page_number=t.page_number,
                        bbox=t.bbox,
                        row_count=t.row_count,
                        col_count=t.col_count,
                        headers=tuple(headers),
                        cells=tuple(
                            CDOTableCell(
                                cell_id=getattr(c, "cell_id", f"c_{idx}"),
                                row_index=getattr(c, "row_index", getattr(c, "row", 0)),
                                col_index=getattr(c, "col_index", getattr(c, "col", 0)),
                                row_span=getattr(c, "row_span", 1),
                                col_span=getattr(c, "col_span", 1),
                                raw_text=getattr(c, "raw_text", getattr(c, "text", "")),
                                is_header=getattr(c, "is_header", False),
                                bbox=getattr(c, "bbox", None),
                                confidence=getattr(c, "confidence", 1.0),
                            )
                            for idx, c in enumerate(t.cells)
                        ),
                        extraction_method=t.extraction_method,
                        confidence=t.confidence,
                        evidence_ref=f"page:{t.page_number}#table:{t.table_id}",
                        csv_repr=t.csv_repr,
                    )
                )
        return cdo_tables

    def _build_cdo_figures(self, pages: Sequence[ExtractedPage]) -> list[CDOFigure]:
        """Convert extracted figures into canonical CDOFigure models."""
        cdo_figures: list[CDOFigure] = []
        for p in pages:
            for f in p.figures:
                cdo_figures.append(
                    CDOFigure(
                        figure_id=f.figure_id,
                        page_number=f.page_number,
                        figure_type=f.figure_type,
                        bbox=f.bbox,
                        artifact_path=f.artifact_path,
                        content_hash=f.content_hash,
                        is_chart_candidate=(f.figure_type.value == "chart"),
                        extracted_data=None,
                        caption=f.caption,
                        confidence=f.confidence,
                    )
                )
        return cdo_figures

    def _persist_cdo_artifact(self, cdo: CanonicalDocumentObject) -> str:
        """Atomically persist CDO as versioned JSON artifact."""
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{cdo.document_id}.json"
        target_path = self.artifacts_dir / filename
        temp_path = self.artifacts_dir / f".tmp_{filename}_{uuid.uuid4().hex[:6]}"

        json_bytes = cdo.model_dump_json(indent=2).encode("utf-8")
        temp_path.write_bytes(json_bytes)
        temp_path.replace(target_path)

        logger.info("Atomically persisted CDO artifact for %s to %s", cdo.document_id, target_path)
        return str(target_path.as_posix())
