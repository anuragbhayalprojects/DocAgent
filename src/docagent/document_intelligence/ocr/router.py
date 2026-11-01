"""Multimodal OCR Router for DocAgent (Phase 2B).

Routes document pages based on detected modality (DIGITAL, SCANNED, MIXED, UNKNOWN)
to native PDF parsing, OCR adapters, or hybrid extraction workflows.
"""

import logging
import tempfile
import time
from pathlib import Path

from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedPage,
    ExtractedSpan,
    ExtractionMethod,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.ocr.base import BaseOCRAdapter
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter
from docagent.document_intelligence.parsing.native_pdf import NativePDFParser
from docagent.document_intelligence.rendering.renderer import PDFRenderer

logger = logging.getLogger(__name__)


class OCRRouter:
    """Routes and dispatches page-level extraction based on modality and OCR availability."""

    def __init__(
        self,
        ocr_adapter: BaseOCRAdapter | None = None,
        native_parser: NativePDFParser | None = None,
        renderer: PDFRenderer | None = None,
        image_dpi: int = 150,
    ) -> None:
        if ocr_adapter is not None:
            self.ocr_adapter = ocr_adapter
        else:
            tess = TesseractOCRAdapter()
            self.ocr_adapter = tess if tess.is_available() else MockOCRAdapter()

        self.native_parser = native_parser or NativePDFParser()
        self.renderer = renderer or PDFRenderer()
        self.image_dpi = image_dpi

    def extract_page(
        self,
        pdf_path: Path | str,
        page_number: int,
        modality: DocumentModality = DocumentModality.UNKNOWN,
        language: str = "eng",
        render_dpi: int | None = None,
    ) -> ExtractedPage:
        """Process page using deterministic routing based on modality."""
        p_path = Path(pdf_path)
        effective_dpi = render_dpi or self.image_dpi

        if modality == DocumentModality.DIGITAL:
            return self.native_parser.parse_page(p_path, page_number)

        if modality == DocumentModality.SCANNED:
            return self._ocr_scanned_page(p_path, page_number, language=language, dpi=effective_dpi)

        if modality == DocumentModality.MIXED:
            return self._hybrid_extract_mixed_page(
                p_path, page_number, language=language, dpi=effective_dpi
            )

        # UNKNOWN modality: try native first; if zero blocks, fall back to OCR
        native_page = self.native_parser.parse_page(p_path, page_number)
        if native_page.blocks:
            return native_page

        try:
            return self._ocr_scanned_page(p_path, page_number, language=language, dpi=effective_dpi)
        except Exception as e:
            logger.debug("Fallback OCR on UNKNOWN page %d failed: %s", page_number, e)
            return native_page

    def _ocr_scanned_page(
        self,
        pdf_path: Path,
        page_number: int,
        language: str = "eng",
        dpi: int | None = None,
    ) -> ExtractedPage:
        """Render page and execute OCR on full-page raster representation."""
        start_time = time.perf_counter()
        target_dpi = dpi or self.image_dpi
        with tempfile.TemporaryDirectory() as td:
            render_res = self.renderer.render_page(
                pdf_path,
                page_number=page_number,
                output_dir=td,
                dpi=target_dpi,
            )

            scale_to_pts = 72.0 / render_res.dpi if render_res.dpi > 0 else 1.0
            page_w_pts = render_res.width_px * scale_to_pts
            page_h_pts = render_res.height_px * scale_to_pts

            ocr_res = self.ocr_adapter.ocr_image(
                render_res.image_path,
                language=language,
                page_width_pts=page_w_pts,
                page_height_pts=page_h_pts,
                image_dpi=target_dpi,
            )

            blocks: list[ExtractedBlock] = []
            header_candidates: list[str] = []
            footer_candidates: list[str] = []

            for r_idx, b in enumerate(ocr_res.blocks):
                block_id = f"ocr_p{page_number}_{r_idx + 1}"
                btype = BlockType.PARAGRAPH
                if b.bbox.t >= (0.90 * page_h_pts):
                    btype = BlockType.HEADER
                    header_candidates.append(b.text)
                elif b.bbox.b <= (0.10 * page_h_pts):
                    btype = BlockType.FOOTER
                    footer_candidates.append(b.text)

                span = ExtractedSpan(
                    span_id=f"spn_ocr_p{page_number}_{r_idx + 1}",
                    text=b.text,
                    bbox=b.bbox,
                )

                blocks.append(
                    ExtractedBlock(
                        block_id=block_id,
                        page_number=page_number,
                        block_type=btype,
                        text=b.text,
                        bbox=b.bbox,
                        reading_order=r_idx,
                        extraction_method=ExtractionMethod.OCR,
                        confidence=b.confidence,
                        spans=[span],
                        evidence_ref=f"page:{page_number}#ocr_block:{r_idx + 1}",
                    )
                )

            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ExtractedPage(
                page_number=page_number,
                width_pts=page_w_pts,
                height_pts=page_h_pts,
                rotation=0,
                modality=DocumentModality.SCANNED,
                extraction_method=ExtractionMethod.OCR,
                engine_name=ocr_res.engine_name,
                engine_version=ocr_res.engine_version,
                blocks=blocks,
                header_candidates=header_candidates,
                footer_candidates=footer_candidates,
                duration_ms=duration_ms,
            )

    def _hybrid_extract_mixed_page(
        self,
        pdf_path: Path,
        page_number: int,
        language: str = "eng",
        dpi: int | None = None,
    ) -> ExtractedPage:
        """Combine native digital vector text with OCR on unparsed raster regions."""
        native_page = self.native_parser.parse_page(pdf_path, page_number)
        try:
            ocr_page = self._ocr_scanned_page(pdf_path, page_number, language=language, dpi=dpi)
        except Exception as e:
            logger.warning(
                "OCR failed for mixed page %d, returning native blocks only: %s", page_number, e
            )
            return ExtractedPage(
                page_number=native_page.page_number,
                width_pts=native_page.width_pts,
                height_pts=native_page.height_pts,
                rotation=native_page.rotation,
                modality=DocumentModality.MIXED,
                extraction_method=ExtractionMethod.HYBRID,
                engine_name=f"{native_page.engine_name}+ocr_failed",
                engine_version=native_page.engine_version,
                blocks=native_page.blocks,
                tables=native_page.tables,
                figures=native_page.figures,
                header_candidates=native_page.header_candidates,
                footer_candidates=native_page.footer_candidates,
                duration_ms=native_page.duration_ms,
                warnings=list(native_page.warnings) + ["Hybrid OCR failed for raster regions"],
                errors=list(native_page.errors) + [f"Hybrid OCR failed on page {page_number}: {e}"],
            )

        # Merge blocks: keep all native blocks; append OCR blocks only if non-overlapping
        merged_blocks = list(native_page.blocks)
        next_order = len(merged_blocks)

        for ocr_b in ocr_page.blocks:
            is_overlap = any(
                ocr_b.bbox.overlaps(nat_b.bbox, iou_threshold=0.10) for nat_b in native_page.blocks
            )
            if not is_overlap:
                merged_blocks.append(
                    ExtractedBlock(
                        block_id=f"mix_p{page_number}_{next_order + 1}",
                        page_number=page_number,
                        block_type=ocr_b.block_type,
                        text=ocr_b.text,
                        bbox=ocr_b.bbox,
                        reading_order=next_order,
                        extraction_method=ExtractionMethod.OCR,
                        confidence=ocr_b.confidence,
                        spans=ocr_b.spans,
                        evidence_ref=ocr_b.evidence_ref,
                    )
                )
                next_order += 1

        # Re-sort blocks in reading order
        merged_blocks.sort(key=lambda b: (-b.bbox.t, b.bbox.l))
        reindexed_blocks: list[ExtractedBlock] = []
        for idx, b in enumerate(merged_blocks):
            if b.reading_order != idx:
                reindexed_blocks.append(
                    ExtractedBlock(
                        block_id=b.block_id,
                        page_number=b.page_number,
                        block_type=b.block_type,
                        text=b.text,
                        bbox=b.bbox,
                        reading_order=idx,
                        extraction_method=b.extraction_method,
                        confidence=b.confidence,
                        spans=b.spans,
                        evidence_ref=b.evidence_ref,
                    )
                )
            else:
                reindexed_blocks.append(b)

        return ExtractedPage(
            page_number=page_number,
            width_pts=native_page.width_pts,
            height_pts=native_page.height_pts,
            rotation=native_page.rotation,
            modality=DocumentModality.MIXED,
            extraction_method=ExtractionMethod.HYBRID,
            engine_name=f"{native_page.engine_name}+{ocr_page.engine_name}",
            engine_version=f"{native_page.engine_version}/{ocr_page.engine_version}",
            blocks=reindexed_blocks,
            figures=native_page.figures,
            header_candidates=native_page.header_candidates,
            footer_candidates=native_page.footer_candidates,
            duration_ms=native_page.duration_ms + ocr_page.duration_ms,
        )
