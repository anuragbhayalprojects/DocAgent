"""Document extraction orchestration service for DocAgent (Phase 2B).

Coordinates document modality identification, native parsing, OCR routing,
layout analysis, table extraction, figure extraction, atomic artifact persistence,
and repository metadata storage.
"""

import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from docagent.document_intelligence.config import ExtractionConfig, load_extraction_config
from docagent.document_intelligence.extraction.models import (
    DocumentExtractionResult,
    ExtractedPage,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.document_intelligence.figures.extractor import FigureExtractor
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.layout.analyzer import LayoutAnalyzer
from docagent.document_intelligence.ocr.base import BaseOCRAdapter
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.router import OCRRouter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.tables.base import BaseTableExtractor
from docagent.document_intelligence.tables.rule_based import RuleBasedTableExtractor
from docagent.persistence.repository import DocumentExtractionRecord, DocumentRepository

logger = logging.getLogger("docagent.document_intelligence.extraction")


class DocumentExtractionService:
    """End-to-end document extraction service coordinating parsing, OCR, layout, and artifacts."""

    def __init__(
        self,
        config: ExtractionConfig | None = None,
        repository: DocumentRepository | None = None,
        ocr_adapter: BaseOCRAdapter | None = None,
        table_extractor: BaseTableExtractor | None = None,
        figure_extractor: FigureExtractor | None = None,
        layout_analyzer: LayoutAnalyzer | None = None,
    ) -> None:
        """Initialize extraction service with pluggable components and configurations."""
        self.config = config or load_extraction_config()
        self.repository = repository

        # Parsing and OCR engines
        self.native_parser = NativePDFParser()
        if ocr_adapter:
            self.ocr_adapter = ocr_adapter
        else:
            tesseract = TesseractOCRAdapter(tesseract_cmd=self.config.tesseract_cmd)
            self.ocr_adapter = tesseract if tesseract.is_available() else MockOCRAdapter()

        self.ocr_router = OCRRouter(
            native_parser=self.native_parser,
            ocr_adapter=self.ocr_adapter,
        )

        # Layout, tables, and figures
        self.layout_analyzer = layout_analyzer or LayoutAnalyzer()
        self.table_extractor = table_extractor or RuleBasedTableExtractor()
        self.figure_extractor = figure_extractor or FigureExtractor(
            artifacts_dir=Path(self.config.figures_dir),
            max_dimension_pixels=self.config.max_figure_dimension_pixels,
            max_figure_bytes=self.config.max_figure_bytes,
        )

        self.modality_detector = PDFModalityDetector()
        self.extractions_dir = Path(self.config.extractions_dir)

    def extract_document(
        self,
        file_path: Path | str,
        document_id: str | None = None,
        page_range: tuple[int, int] | None = None,
        ocr_strategy: str | None = None,
    ) -> DocumentExtractionResult:
        """Execute full extraction workflow on a document.

        Args:
            file_path: Absolute or workspace path to the document.
            document_id: Optional unique identifier. Defaults to uuid4.
            page_range: Optional 1-based (start_page, end_page) inclusive tuple.

        Returns:
            DocumentExtractionResult containing structured pages, layout, tables, and figures.
        """
        start_time = time.perf_counter()
        doc_path = Path(file_path).resolve()
        doc_id = document_id or f"doc_{uuid.uuid4().hex[:12]}"

        # Compute SHA-256 hash of the input file
        hasher = hashlib.sha256()
        with doc_path.open("rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        file_hash = hasher.hexdigest()

        # Step 1: Detect document modality
        inspection = PDFModalityDetector.inspect_pdf(doc_path)
        overall_modality = inspection.modality
        total_pages = inspection.page_count
        page_modalities = {p.page_number: p.modality for p in inspection.pages}

        start_page = 1
        end_page = total_pages
        if page_range:
            start_page = max(1, page_range[0])
            end_page = min(total_pages, page_range[1])

        extracted_pages: list[ExtractedPage] = []
        has_partial_failures = False

        # Step 2: Extract each page using routed extraction
        for p_num in range(start_page, end_page + 1):
            p_start = time.perf_counter()
            p_modality = page_modalities.get(p_num, overall_modality)
            if ocr_strategy:
                strat = ocr_strategy.lower().strip()
                if strat in ("ocr_first", "force_ocr"):
                    p_modality = DocumentModality.SCANNED
                elif strat in ("native_first", "native_only"):
                    p_modality = DocumentModality.DIGITAL
                elif strat == "hybrid":
                    p_modality = DocumentModality.MIXED

            try:
                # Text extraction via OCRRouter
                page_result = self.ocr_router.extract_page(
                    pdf_path=doc_path,
                    page_number=p_num,
                    modality=p_modality,
                    render_dpi=self.config.render_dpi,
                )

                # Step 3: Table extraction
                tables = self.table_extractor.extract_tables(
                    blocks=page_result.blocks,
                    page_width=page_result.width_pts,
                    page_height=page_result.height_pts,
                    page_number=p_num,
                )

                # Step 4: Figure extraction
                figures = self.figure_extractor.extract_figures_from_pdf_page(
                    pdf_path=doc_path,
                    page_number=p_num,
                )

                page_duration = (time.perf_counter() - p_start) * 1000.0

                complete_page = ExtractedPage(
                    page_number=p_num,
                    width_pts=page_result.width_pts,
                    height_pts=page_result.height_pts,
                    rotation=page_result.rotation,
                    modality=page_result.modality,
                    extraction_method=page_result.extraction_method,
                    engine_name=page_result.engine_name,
                    engine_version=page_result.engine_version,
                    blocks=page_result.blocks,
                    tables=tables,
                    figures=figures,
                    header_candidates=page_result.header_candidates,
                    footer_candidates=page_result.footer_candidates,
                    duration_ms=page_duration,
                    warnings=page_result.warnings,
                    errors=page_result.errors,
                )
                extracted_pages.append(complete_page)

            except Exception as exc:
                logger.error("Failed to extract page %d from %s: %s", p_num, doc_path, exc)
                has_partial_failures = True
                failed_page = ExtractedPage(
                    page_number=p_num,
                    width_pts=612.0,
                    height_pts=792.0,
                    modality=p_modality,
                    extraction_method=ExtractionMethod.FALLBACK,
                    engine_name="error_handler",
                    engine_version="1.0",
                    blocks=[],
                    tables=[],
                    figures=[],
                    errors=[str(exc)],
                )
                extracted_pages.append(failed_page)

        # Step 5: Document-wide layout analysis (headings, headers, footers, reading order, charts)
        refined_pages = self.layout_analyzer.analyze_document(extracted_pages)

        # Step 6: Construct DocumentExtractionResult
        total_blocks = sum(len(p.blocks) for p in refined_pages)
        total_tables = sum(len(p.tables) for p in refined_pages)
        total_figures = sum(len(p.figures) for p in refined_pages)

        status = ExtractionStatus.SUCCESS
        has_page_errors = any(len(p.errors) > 0 for p in refined_pages)
        if has_partial_failures or has_page_errors:
            status = ExtractionStatus.PARTIAL if total_blocks > 0 else ExtractionStatus.FAILED

        result = DocumentExtractionResult(
            document_id=doc_id,
            sha256=file_hash,
            original_filename=doc_path.name,
            file_format="pdf",
            page_count=len(refined_pages),
            schema_version="1.0.0",
            status=status,
            completed_at=datetime.now(UTC),
            pages=refined_pages,
            total_blocks=total_blocks,
            total_tables=total_tables,
            total_figures=total_figures,
            metadata={
                "overall_modality": overall_modality.value,
                "duration_ms": (time.perf_counter() - start_time) * 1000.0,
                "ocr_adapter": type(self.ocr_adapter).__name__,
                "table_extractor": type(self.table_extractor).__name__,
            },
        )

        # Step 7: Atomic artifact persistence
        artifact_path = self._persist_extraction_artifact(doc_id, result)

        # Step 8: Repository registration
        if self.repository:
            record = DocumentExtractionRecord(
                extraction_id=f"ext_{uuid.uuid4().hex[:12]}",
                document_id=doc_id,
                file_hash=file_hash,
                schema_version=result.schema_version,
                status=result.status.value,
                page_count=result.page_count,
                total_blocks=result.total_blocks,
                total_tables=result.total_tables,
                total_figures=result.total_figures,
                artifact_path=artifact_path,
                metadata_json=json.dumps(result.metadata),
                created_at=datetime.now(UTC).isoformat(),
            )
            self.repository.save_document_extraction(record)

        return result

    def _persist_extraction_artifact(
        self,
        document_id: str,
        result: DocumentExtractionResult,
    ) -> str:
        """Atomically persist DocumentExtractionResult to disk as JSON."""
        self.extractions_dir.mkdir(parents=True, exist_ok=True)
        target_path = self.extractions_dir / f"{document_id}.json"

        # Serialize Pydantic model to json
        json_content = result.model_dump_json(indent=2)

        # Write to temporary file in same directory and atomically rename
        tmp_path = self.extractions_dir / f".tmp_{document_id}_{uuid.uuid4().hex[:6]}.json"
        tmp_path.write_text(json_content, encoding="utf-8")
        tmp_path.replace(target_path)

        return str(target_path.as_posix())
