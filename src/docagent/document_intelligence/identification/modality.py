"""Deterministic PDF Modality Detector and Structural Inspector.

Parses ISO 32000-1 PDF cross-references, catalog, pages tree, content streams,
fonts, and image XObjects to classify pages and documents into DIGITAL, SCANNED,
MIXED, or UNKNOWN modalities with bounded decompression and resource enforcement.
"""

import contextlib
import logging
import re
import time
import zlib
from pathlib import Path

from docagent.document_intelligence.config import load_ingestion_config
from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
    PageIdentificationResult,
)

logger = logging.getLogger(__name__)


def _decompress_bounded(
    stream_data: bytes,
    max_decompressed_bytes: int = 5 * 1024 * 1024,
) -> tuple[bytes | None, bool, str | None]:
    """Decompress stream using bounded zlib decompression.

    Returns (decompressed_bytes, was_truncated, error_message).
    """
    try:
        dobj = zlib.decompressobj()
        # Decompress up to max_decompressed_bytes + 1 to detect truncation
        decompressed = dobj.decompress(stream_data, max_decompressed_bytes + 1)
        if len(decompressed) > max_decompressed_bytes:
            return (
                decompressed[:max_decompressed_bytes],
                True,
                f"Stream exceeded maximum decompression limit ({max_decompressed_bytes} bytes)",
            )
        return decompressed, False, None
    except Exception as e:
        return None, False, f"FlateDecode decompression failed: {e}"


class PDFModalityDetector:
    """Inspects PDF binary structures to extract page geometry, encryption, and modality."""

    PAGE_OBJ_PATTERN = re.compile(rb"/Type\s*/Page\b")
    FONT_PATTERN = re.compile(rb"/Font\b")
    IMAGE_PATTERN = re.compile(rb"/Subtype\s*/Image\b|/Image\b")
    TEXT_OP_PATTERN = re.compile(rb"\b(BT|ET|Tj|TJ|Tf|'|\")\b")
    ENCRYPT_PATTERN = re.compile(rb"/Encrypt\b")
    MEDIABOX_PATTERN = re.compile(
        rb"/MediaBox\s*\[\s*([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s*\]"
    )
    ROTATE_PATTERN = re.compile(rb"/Rotate\s*(\d+)")

    @classmethod
    def inspect_pdf(
        cls,
        path: Path | str,
        max_file_size_bytes: int | None = None,
        max_decompressed_stream_bytes: int | None = None,
    ) -> DocumentIdentificationResult:
        """Inspect PDF and return full technical identification and modality assessment."""
        pdf_path = Path(path)
        if not pdf_path.exists():
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=False,
                is_readable=False,
                error_message=f"File not found: {pdf_path}",
            )

        if not pdf_path.is_file():
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=False,
                is_readable=False,
                error_message=f"Path is not a regular file: {pdf_path}",
            )

        cfg = load_ingestion_config()
        limit_bytes = max_file_size_bytes or cfg.max_file_size_bytes
        stream_limit_bytes = max_decompressed_stream_bytes or cfg.max_decompressed_stream_bytes
        cumulative_decompressed_budget = cfg.max_cumulative_decompressed_bytes
        max_inspected_streams = cfg.max_inspected_streams
        max_inspection_time_seconds = cfg.max_inspection_time_seconds

        # Single-pass bounded reading from open file descriptor (Section 5.2)
        try:
            with pdf_path.open("rb") as f:
                content = f.read(limit_bytes + 1)
        except OSError as e:
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=False,
                is_readable=False,
                error_message=f"Cannot read PDF file: {e}",
            )

        if not content:
            return DocumentIdentificationResult(
                detected_format="unknown",
                mime_type="application/octet-stream",
                is_valid_format=False,
                is_readable=False,
                error_message="File is empty (0 bytes)",
            )

        # Enforce bounded file reading (2A-L03)
        if len(content) > limit_bytes:
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=False,
                is_readable=False,
                error_message=(f"File size exceeds maximum allowable limit of {limit_bytes} bytes"),
            )

        # PDF header magic byte check
        if not content.startswith(b"%PDF-"):
            return DocumentIdentificationResult(
                detected_format="unknown",
                mime_type="application/octet-stream",
                is_valid_format=False,
                is_readable=False,
                error_message="Invalid magic bytes: File does not start with %PDF-",
            )

        # Check encryption
        is_encrypted = bool(cls.ENCRYPT_PATTERN.search(content))
        if is_encrypted:
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=True,
                is_encrypted=True,
                is_readable=False,  # Unreadable without credentials
                page_count=0,
                modality=DocumentModality.UNKNOWN,
                error_message="PDF is encrypted / password-protected",
            )

        # Identify /Type /Page objects
        obj_matches = list(re.finditer(rb"\d+\s+\d+\s+obj(.*?)endobj", content, re.DOTALL))
        page_chunks: list[bytes] = []

        for m in obj_matches:
            obj_body = m.group(1)
            # Match /Type /Page (and not /Type /Pages)
            if re.search(rb"/Type\s*/Page\b(?!\s*s)", obj_body):
                page_chunks.append(obj_body)

        # Fallback if linearized or compressed object streams: search /Type /Pages directly
        if not page_chunks:
            count_match = re.search(rb"/Type\s*/Pages.*?/Count\s+(\d+)", content, re.DOTALL)
            estimated_count = int(count_match.group(1)) if count_match else 1

            has_doc_text = bool(
                cls.TEXT_OP_PATTERN.search(content) or cls.FONT_PATTERN.search(content)
            )
            has_doc_img = bool(cls.IMAGE_PATTERN.search(content))

            # Strictly avoid manufactured certainty
            if has_doc_text and has_doc_img:
                doc_modality = DocumentModality.MIXED
            elif has_doc_text:
                doc_modality = DocumentModality.DIGITAL
            elif has_doc_img:
                doc_modality = DocumentModality.SCANNED
            else:
                doc_modality = DocumentModality.UNKNOWN

            fallback_pages: list[PageIdentificationResult] = []
            for i in range(1, estimated_count + 1):
                fallback_pages.append(
                    PageIdentificationResult(
                        page_number=i,
                        width_pts=612.0,
                        height_pts=792.0,
                        rotation=0,
                        has_text=has_doc_text,
                        has_images=has_doc_img,
                        modality=doc_modality,
                        inspection_notes=["Fallback structural inspection without page objects"],
                    )
                )

            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=True,
                is_encrypted=False,
                is_readable=True,
                page_count=estimated_count,
                modality=doc_modality,
                pages=fallback_pages,
            )

        # Inspect individual page objects
        page_results: list[PageIdentificationResult] = []
        has_any_digital = False
        has_any_scanned = False
        has_any_mixed = False

        cumulative_decompressed_bytes = 0
        total_streams_inspected = 0
        inspection_start_time = time.perf_counter()

        for idx, page_body in enumerate(page_chunks, start=1):
            width = 612.0
            height = 792.0
            box_match = cls.MEDIABOX_PATTERN.search(page_body)
            if box_match:
                with contextlib.suppress(ValueError):
                    x1 = float(box_match.group(1))
                    y1 = float(box_match.group(2))
                    x2 = float(box_match.group(3))
                    y2 = float(box_match.group(4))
                    width = abs(x2 - x1)
                    height = abs(y2 - y1)

            rotation = 0
            rot_match = cls.ROTATE_PATTERN.search(page_body)
            if rot_match:
                with contextlib.suppress(ValueError):
                    rotation = int(rot_match.group(1)) % 360

            page_notes: list[str] = []
            has_unsupported_filters = False

            # Check fonts in page body or referenced resources
            has_page_font = bool(cls.FONT_PATTERN.search(page_body))
            has_page_text = bool(cls.TEXT_OP_PATTERN.search(page_body))
            has_page_image = bool(cls.IMAGE_PATTERN.search(page_body))

            # Inspect indirect /Resources if referenced
            res_match = re.search(rb"/Resources\s+(\d+)\s+\d+\s+R", page_body)
            if res_match:
                res_id = res_match.group(1)
                res_pat = re.compile(
                    rb"^" + re.escape(res_id) + rb"\s+\d+\s+obj(.*?)endobj",
                    re.DOTALL | re.MULTILINE,
                )
                res_obj_match = res_pat.search(content)
                if res_obj_match:
                    res_body = res_obj_match.group(1)
                    if cls.FONT_PATTERN.search(res_body):
                        has_page_font = True
                    if cls.IMAGE_PATTERN.search(res_body):
                        has_page_image = True
                    # Check XObjects inside resources object
                    for xid in re.findall(rb"/\w+\s+(\d+)\s+\d+\s+R", res_body):
                        xobj_pat = re.compile(
                            rb"^" + re.escape(xid) + rb"\s+\d+\s+obj(.*?)(?:endobj|endstream)",
                            re.DOTALL | re.MULTILINE,
                        )
                        xm = xobj_pat.search(content)
                        if xm and cls.IMAGE_PATTERN.search(xm.group(1)):
                            has_page_image = True

            # Inspect XObject dictionaries directly referenced in page body
            for xid in re.findall(rb"/\w+\s+(\d+)\s+\d+\s+R", page_body):
                xobj_pat = re.compile(
                    rb"^" + re.escape(xid) + rb"\s+\d+\s+obj(.*?)(?:endobj|endstream)",
                    re.DOTALL | re.MULTILINE,
                )
                xm = xobj_pat.search(content)
                if xm and cls.IMAGE_PATTERN.search(xm.group(1)):
                    has_page_image = True

            # Find all content streams for this page (single or array of indirect references)
            content_ids: list[bytes] = []
            single_content = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", page_body)
            if single_content:
                content_ids.append(single_content.group(1))

            array_content = re.search(rb"/Contents\s*\[(.*?)\]", page_body, re.DOTALL)
            if array_content:
                for cid in re.findall(rb"(\d+)\s+\d+\s+R", array_content.group(1)):
                    if cid not in content_ids:
                        content_ids.append(cid)

            # Inspect each content stream with bounded decompression
            for cid in content_ids:
                if total_streams_inspected >= max_inspected_streams:
                    page_notes.append("Cumulative inspected streams budget reached")
                    break

                if time.perf_counter() - inspection_start_time > max_inspection_time_seconds:
                    page_notes.append("Cumulative inspection time budget reached")
                    break

                stream_pat = re.compile(
                    rb"^"
                    + re.escape(cid)
                    + rb"\s+\d+\s+obj\s*(<<.*?>>)?\s*stream[\r\n]+(.*?)[\r\n]+endstream",
                    re.DOTALL | re.MULTILINE,
                )
                stream_match = stream_pat.search(content)
                if not stream_match:
                    continue

                stream_dict = stream_match.group(1) or b""
                raw_stream_bytes = stream_match.group(2)
                effective_stream = raw_stream_bytes

                # Check if stream is filtered/compressed
                filter_match = re.search(rb"/Filter\s*(/\w+|\[.*?\])", stream_dict)
                if filter_match:
                    filter_val = filter_match.group(1)
                    if b"FlateDecode" in filter_val or b"/Fl" in filter_val:
                        remaining_budget = max(
                            0, cumulative_decompressed_budget - cumulative_decompressed_bytes
                        )
                        if remaining_budget <= 0:
                            page_notes.append("Cumulative decompressed stream budget reached")
                            effective_stream = b""
                        else:
                            effective_limit = min(stream_limit_bytes, remaining_budget)
                            decompressed, was_truncated, err = _decompress_bounded(
                                raw_stream_bytes, max_decompressed_bytes=effective_limit
                            )
                            if decompressed is not None:
                                effective_stream = decompressed
                                cumulative_decompressed_bytes += len(decompressed)
                                total_streams_inspected += 1
                                if was_truncated:
                                    page_notes.append(
                                        "Stream exceeded decompression limit (truncated)"
                                    )
                            else:
                                page_notes.append(f"Decompression error: {err}")
                    else:
                        has_unsupported_filters = True
                        filter_name = filter_val.decode("latin1", errors="replace")
                        page_notes.append(f"Unsupported stream filter: {filter_name}")
                        effective_stream = b""
                else:
                    total_streams_inspected += 1

                # Inspect stream text operators
                if cls.TEXT_OP_PATTERN.search(effective_stream):
                    has_page_text = True

                # Inspect image drawing operator (/Name Do) or inline image (BI ... ID ... EI)
                if re.search(rb"/\w+\s+Do\b", effective_stream) or cls.IMAGE_PATTERN.search(
                    effective_stream
                ):
                    has_page_image = True

            # Page Modality Decision Logic
            if has_page_text and has_page_image:
                page_modality = DocumentModality.MIXED
                has_any_mixed = True
                has_any_digital = True
                has_any_scanned = True
                page_notes.append(
                    "Page contains both raster image and text stream (possible OCR or composite)"
                )
            elif has_page_text:
                page_modality = DocumentModality.DIGITAL
                has_any_digital = True
            elif has_page_image:
                page_modality = DocumentModality.SCANNED
                has_any_scanned = True
            elif has_page_font:
                # Page declares fonts in resources without stream text
                page_modality = DocumentModality.DIGITAL
                has_any_digital = True
            elif has_unsupported_filters:
                page_modality = DocumentModality.UNKNOWN
                page_notes.append("Page modality unknown due to unsupported stream filters")
            else:
                # Insufficient structural evidence: do not manufacture certainty
                page_modality = DocumentModality.UNKNOWN
                page_notes.append("Insufficient evidence to classify modality")

            page_results.append(
                PageIdentificationResult(
                    page_number=idx,
                    width_pts=width,
                    height_pts=height,
                    rotation=rotation,
                    has_text=has_page_text,
                    has_images=has_page_image,
                    has_unsupported_filters=has_unsupported_filters,
                    modality=page_modality,
                    inspection_notes=page_notes,
                )
            )

        # Document-Level Modality Decision Logic:
        # 1. Any MIXED page -> Document is MIXED
        # 2. Both DIGITAL and SCANNED pages present -> Document is MIXED
        # 3. Only DIGITAL pages -> Document is DIGITAL
        # 4. Only SCANNED pages -> Document is SCANNED
        # 5. No conclusive evidence (all UNKNOWN) -> Document is UNKNOWN
        if has_any_mixed or (has_any_digital and has_any_scanned):
            doc_modality = DocumentModality.MIXED
        elif has_any_digital:
            doc_modality = DocumentModality.DIGITAL
        elif has_any_scanned:
            doc_modality = DocumentModality.SCANNED
        else:
            doc_modality = DocumentModality.UNKNOWN

        return DocumentIdentificationResult(
            detected_format="pdf",
            mime_type="application/pdf",
            is_valid_format=True,
            is_encrypted=False,
            is_readable=True,
            page_count=len(page_results),
            modality=doc_modality,
            pages=page_results,
        )
