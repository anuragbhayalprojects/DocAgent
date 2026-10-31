"""Deterministic PDF Modality Detector and Structural Inspector.

Parses ISO 32000-1 PDF cross-references, catalog, pages tree, content streams,
fonts, and image XObjects to classify pages and documents into DIGITAL, SCANNED,
or MIXED modalities without external OCR or third-party C bindings.
"""

import contextlib
import re
from pathlib import Path

from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
    PageIdentificationResult,
)


class PDFModalityDetector:
    """Inspects PDF binary structures to extract page geometry, encryption, and modality."""

    PAGE_OBJ_PATTERN = re.compile(rb"/Type\s*/Page\b")
    FONT_PATTERN = re.compile(rb"/Font\b")
    IMAGE_PATTERN = re.compile(rb"/Subtype\s*/Image\b|/Image\b")
    TEXT_OP_PATTERN = re.compile(rb"\b(BT|ET|Tj|TJ|Tf)\b")
    ENCRYPT_PATTERN = re.compile(rb"/Encrypt\b")
    MEDIABOX_PATTERN = re.compile(
        rb"/MediaBox\s*\[\s*([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s+([\d\.\-]+)\s*\]"
    )
    ROTATE_PATTERN = re.compile(rb"/Rotate\s*(\d+)")

    @classmethod
    def inspect_pdf(cls, path: Path | str) -> DocumentIdentificationResult:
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

        try:
            content = pdf_path.read_bytes()
        except OSError as e:
            return DocumentIdentificationResult(
                detected_format="pdf",
                mime_type="application/pdf",
                is_valid_format=False,
                is_readable=False,
                error_message=f"Cannot read PDF file: {e}",
            )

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

        # Split content into objects to identify /Type /Page objects
        # Objects start with '<id> <gen> obj' and end with 'endobj'
        obj_matches = list(re.finditer(rb"\d+\s+\d+\s+obj(.*?)endobj", content, re.DOTALL))
        page_chunks: list[bytes] = []

        for m in obj_matches:
            obj_body = m.group(1)
            # Match /Type /Page (and not /Type /Pages which is the page tree node)
            if re.search(rb"/Type\s*/Page\b(?!\s*s)", obj_body):
                page_chunks.append(obj_body)

        # Fallback if linearized or compressed object streams: search /Type /Page directly
        if not page_chunks:
            # Look for /Count in /Pages
            count_match = re.search(rb"/Type\s*/Pages.*?/Count\s+(\d+)", content, re.DOTALL)
            estimated_count = int(count_match.group(1)) if count_match else 1
            # Check presence of text ops and images in the entire document stream
            has_doc_text = bool(
                cls.TEXT_OP_PATTERN.search(content) or cls.FONT_PATTERN.search(content)
            )
            has_doc_img = bool(cls.IMAGE_PATTERN.search(content))

            doc_modality = (
                DocumentModality.DIGITAL
                if has_doc_text
                else (DocumentModality.SCANNED if has_doc_img else DocumentModality.UNKNOWN)
            )

            fallback_pages: list[PageIdentificationResult] = []
            for i in range(1, estimated_count + 1):
                fallback_pages.append(
                    PageIdentificationResult(
                        page_number=i,
                        width_pts=612.0,  # Standard US Letter default
                        height_pts=792.0,
                        rotation=0,
                        has_text=has_doc_text,
                        has_images=has_doc_img,
                        modality=doc_modality,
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

        for idx, page_body in enumerate(page_chunks, start=1):
            # Page geometry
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

            # Rotation
            rotation = 0
            rot_match = cls.ROTATE_PATTERN.search(page_body)
            if rot_match:
                with contextlib.suppress(ValueError):
                    rotation = int(rot_match.group(1)) % 360

            # Associated content inspection
            # In a page object, /Contents references stream object(s)
            has_page_text = bool(
                cls.FONT_PATTERN.search(page_body) or cls.TEXT_OP_PATTERN.search(page_body)
            )
            has_page_image = bool(cls.IMAGE_PATTERN.search(page_body))

            # Inspect XObject dictionaries referenced in page body
            for xid in re.findall(rb"/\w+\s+(\d+)\s+\d+\s+R", page_body):
                xobj_pat = re.compile(
                    rb"^" + xid + rb"\s+\d+\s+obj(.*?)(?:endobj|endstream)",
                    re.DOTALL | re.MULTILINE,
                )
                xm = xobj_pat.search(content)
                if xm and cls.IMAGE_PATTERN.search(xm.group(1)):
                    has_page_image = True

            # Also resolve referenced content streams if referenced by ID
            contents_match = re.search(rb"/Contents\s+(\d+)\s+(\d+)\s+R", page_body)
            if contents_match:
                cid = contents_match.group(1)
                # Find that stream object
                stream_pat = re.compile(
                    rb"^" + cid + rb"\s+\d+\s+obj.*?stream[\r\n]+(.*?)[\r\n]+endstream",
                    re.DOTALL | re.MULTILINE,
                )
                stream_match = stream_pat.search(content)
                if stream_match:
                    stream_bytes = stream_match.group(1)
                    if cls.TEXT_OP_PATTERN.search(stream_bytes):
                        has_page_text = True
                    if cls.IMAGE_PATTERN.search(stream_bytes) or re.search(
                        rb"/\w+\s+Do\b", stream_bytes
                    ):
                        has_page_image = True

            # Determine page modality
            if has_page_text:
                page_modality = DocumentModality.DIGITAL
                has_any_digital = True
            elif has_page_image:
                page_modality = DocumentModality.SCANNED
                has_any_scanned = True
            else:
                page_modality = DocumentModality.DIGITAL
                has_any_digital = True

            page_results.append(
                PageIdentificationResult(
                    page_number=idx,
                    width_pts=width,
                    height_pts=height,
                    rotation=rotation,
                    has_text=has_page_text,
                    has_images=has_page_image,
                    modality=page_modality,
                )
            )

        # Compute document-level modality
        if has_any_digital and has_any_scanned:
            doc_modality = DocumentModality.MIXED
        elif has_any_scanned:
            doc_modality = DocumentModality.SCANNED
        else:
            doc_modality = DocumentModality.DIGITAL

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
