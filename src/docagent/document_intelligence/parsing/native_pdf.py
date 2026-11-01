"""Native Digital PDF Parser implementing PDFium and pure-Python fallbacks."""

import contextlib
import logging
import re
import time
import uuid
from pathlib import Path

from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    ExtractedBlock,
    ExtractedFigure,
    ExtractedPage,
    ExtractedSpan,
    ExtractionMethod,
    FigureType,
)
from docagent.document_intelligence.identification.models import DocumentModality
from docagent.document_intelligence.parsing.base import BaseDocumentParser

logger = logging.getLogger(__name__)


class NativePDFParser(BaseDocumentParser):
    """Parses digital vector PDFs into structured blocks, spans, bboxes, and figures."""

    def __init__(self, force_fallback: bool = False) -> None:
        self.force_fallback = force_fallback

    def parse_document(self, path: Path | str, **kwargs: object) -> list[ExtractedPage]:
        """Parse all pages of the target PDF."""
        pdf_path = Path(path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")

        if not self.force_fallback:
            try:
                return self._parse_with_pdfium(pdf_path)
            except Exception as e:
                logger.warning(
                    "PDFium parsing failed, using deterministic pure-Python fallback: %s", e
                )

        return self._parse_with_pure_python(pdf_path)

    def parse_page(self, path: Path | str, page_number: int, **kwargs: object) -> ExtractedPage:
        """Parse a single page by 1-based page number."""
        pages = self.parse_document(path)
        if page_number < 1 or page_number > len(pages):
            raise ValueError(
                f"Page {page_number} out of range in document (total: {len(pages)} pages)"
            )
        return pages[page_number - 1]

    def _parse_with_pdfium(self, pdf_path: Path) -> list[ExtractedPage]:
        """Extract pages using permissively licensed pypdfium2."""
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_path)
        extracted_pages: list[ExtractedPage] = []

        try:
            for page_idx in range(len(doc)):
                start_time = time.perf_counter()
                page_num = page_idx + 1
                page = doc.get_page(page_idx)
                width, height = page.get_size()
                rotation = page.get_rotation()

                text_page = page.get_textpage()
                n_rects = text_page.count_rects()

                raw_rect_items: list[tuple[BoundingBox, str]] = []
                for i in range(n_rects):
                    rx_l, rx_b, rx_r, rx_t = text_page.get_rect(i)
                    chunk_text = text_page.get_text_bounded(rx_l, rx_b, rx_r, rx_t).strip()
                    if chunk_text:
                        raw_rect_items.append(
                            (BoundingBox(l=rx_l, b=rx_b, r=rx_r, t=rx_t), chunk_text)
                        )

                # Extract image objects
                figures: list[ExtractedFigure] = []
                for obj in page.get_objects():
                    if obj.type == 3:  # FPDF_PAGEOBJ_IMAGE
                        ol, ob, or_, ot = obj.get_bounds()
                        fig_id = f"fig_p{page_num}_{uuid.uuid4().hex[:6]}"
                        figures.append(
                            ExtractedFigure(
                                figure_id=fig_id,
                                page_number=page_num,
                                figure_type=FigureType.IMAGE,
                                bbox=BoundingBox(l=ol, b=ob, r=or_, t=ot),
                                is_embedded_image=True,
                                extraction_method="native_pdfium",
                                confidence=1.0,
                            )
                        )

                # Sort text rects: top-to-bottom (descending t), left-to-right (ascending l)
                raw_rect_items.sort(key=lambda item: (-item[0].t, item[0].l))

                # Group into paragraphs/blocks based on vertical proximity
                blocks: list[ExtractedBlock] = []
                header_candidates: list[str] = []
                footer_candidates: list[str] = []

                for r_idx, (bbox, text) in enumerate(raw_rect_items):
                    block_id = f"blk_p{page_num}_{r_idx + 1}"
                    btype = BlockType.PARAGRAPH

                    # Check header / footer candidate positions in PDF bottom-left origin
                    if bbox.t >= (0.90 * height):
                        btype = BlockType.HEADER
                        header_candidates.append(text)
                    elif bbox.b <= (0.10 * height):
                        btype = BlockType.FOOTER
                        footer_candidates.append(text)

                    span = ExtractedSpan(
                        span_id=f"spn_p{page_num}_{r_idx + 1}",
                        text=text,
                        bbox=bbox,
                    )

                    blocks.append(
                        ExtractedBlock(
                            block_id=block_id,
                            page_number=page_num,
                            block_type=btype,
                            text=text,
                            bbox=bbox,
                            reading_order=r_idx,
                            extraction_method=ExtractionMethod.NATIVE_PDF,
                            confidence=1.0,
                            spans=[span],
                            evidence_ref=f"page:{page_num}#rect:{r_idx}",
                        )
                    )

                duration_ms = (time.perf_counter() - start_time) * 1000.0
                modality = (
                    DocumentModality.MIXED
                    if blocks and figures
                    else (DocumentModality.DIGITAL if blocks else DocumentModality.UNKNOWN)
                )

                extracted_pages.append(
                    ExtractedPage(
                        page_number=page_num,
                        width_pts=width,
                        height_pts=height,
                        rotation=rotation,
                        modality=modality,
                        extraction_method=ExtractionMethod.NATIVE_PDF,
                        engine_name="pypdfium2",
                        engine_version="5.14.0",
                        blocks=blocks,
                        figures=figures,
                        header_candidates=header_candidates,
                        footer_candidates=footer_candidates,
                        duration_ms=duration_ms,
                    )
                )
        finally:
            doc.close()

        return extracted_pages

    def _parse_with_pure_python(self, pdf_path: Path) -> list[ExtractedPage]:
        """Deterministic pure-Python ISO 32000-1 content-stream parser fallback."""
        import zlib

        start_time = time.perf_counter()
        raw_bytes = pdf_path.read_bytes()

        # Find page bodies
        page_chunks = [
            m.group(1)
            for m in re.finditer(rb"\d+\s+\d+\s+obj(.*?)endobj", raw_bytes, re.DOTALL)
            if re.search(rb"/Type\s*/Page\b(?!\s*s)", m.group(1))
        ]

        if not page_chunks:
            page_chunks = [raw_bytes]

        # Extract and decompress all content streams in the PDF
        stream_chunks: list[bytes] = []
        for sm in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", raw_bytes, re.DOTALL):
            data = sm.group(1)
            # Try decompressing in case of FlateDecode
            try:
                decompressed = zlib.decompress(data)
                stream_chunks.append(decompressed)
            except Exception:
                stream_chunks.append(data)

        # Also search raw bytes if stream extraction yields nothing
        all_content = b"\n".join(stream_chunks) if stream_chunks else raw_bytes

        # Extract text from Tj / TJ operators
        text_matches: list[str] = []
        for tm in re.finditer(rb"\((.*?)\)\s*Tj", all_content):
            with contextlib.suppress(Exception):
                text_matches.append(tm.group(1).decode("latin1", errors="replace"))

        for tm in re.finditer(rb"\[(.*?)\]\s*TJ", all_content):
            inner_strings = re.findall(rb"\((.*?)\)", tm.group(1))
            combined = "".join(s.decode("latin1", errors="replace") for s in inner_strings).strip()
            if combined:
                text_matches.append(combined)

        pages: list[ExtractedPage] = []
        num_pages = len(page_chunks)
        texts_per_page = (
            [text_matches]
            if num_pages <= 1
            else [
                text_matches[
                    i * (len(text_matches) // num_pages) : (i + 1)
                    * (len(text_matches) // num_pages)
                ]
                for i in range(num_pages)
            ]
        )
        if num_pages > 1 and len(text_matches) % num_pages != 0:
            texts_per_page[-1].extend(text_matches[num_pages * (len(text_matches) // num_pages) :])

        for idx, page_body in enumerate(page_chunks, start=1):
            width = 612.0
            height = 792.0
            mbox = re.search(
                rb"/MediaBox\s*\[\s*([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s*\]",
                page_body,
            )
            if mbox:
                with contextlib.suppress(ValueError):
                    width = abs(float(mbox.group(3)) - float(mbox.group(1)))
                    height = abs(float(mbox.group(4)) - float(mbox.group(2)))

            p_texts = texts_per_page[idx - 1] if idx - 1 < len(texts_per_page) else []
            blocks: list[ExtractedBlock] = []
            header_candidates: list[str] = []
            footer_candidates: list[str] = []

            for b_idx, text in enumerate(p_texts):
                estimated_y = height - (50.0 + (b_idx * 20.0))
                bbox = BoundingBox(
                    l=50.0,
                    b=max(10.0, estimated_y),
                    r=width - 50.0,
                    t=max(25.0, estimated_y + 15.0),
                )
                btype = BlockType.PARAGRAPH
                if bbox.t >= (0.90 * height):
                    btype = BlockType.HEADER
                    header_candidates.append(text)
                elif bbox.b <= (0.10 * height):
                    btype = BlockType.FOOTER
                    footer_candidates.append(text)

                blocks.append(
                    ExtractedBlock(
                        block_id=f"blk_p{idx}_{b_idx + 1}",
                        page_number=idx,
                        block_type=btype,
                        text=text,
                        bbox=bbox,
                        reading_order=b_idx,
                        extraction_method=ExtractionMethod.FALLBACK,
                        confidence=0.8,
                        spans=[
                            ExtractedSpan(span_id=f"spn_p{idx}_{b_idx + 1}", text=text, bbox=bbox)
                        ],
                        evidence_ref=f"page:{idx}#text:{b_idx}",
                    )
                )

            duration_ms = (time.perf_counter() - start_time) * 1000.0
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    width_pts=width,
                    height_pts=height,
                    rotation=0,
                    modality=DocumentModality.DIGITAL if blocks else DocumentModality.UNKNOWN,
                    extraction_method=ExtractionMethod.FALLBACK,
                    engine_name="pure_python_fallback",
                    engine_version="1.0.0",
                    blocks=blocks,
                    header_candidates=header_candidates,
                    footer_candidates=footer_candidates,
                    duration_ms=duration_ms,
                )
            )

        return pages
