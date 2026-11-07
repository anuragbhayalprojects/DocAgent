"""Figure and image extraction engine for DocAgent (Phase 2B).

Extracts embedded images and graphical regions from documents,
persisting binaries to content-addressed storage without base64 bloat.
"""

import hashlib
import logging
import uuid
from pathlib import Path

from docagent.document_intelligence.pdfium_lock import PDFIUM_LOCK

from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    ExtractedFigure,
    FigureType,
)

logger = logging.getLogger(__name__)

try:
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover
    pdfium = None


class FigureExtractor:
    """Extracts embedded images and persists them to content-addressed storage."""

    def __init__(
        self,
        artifacts_dir: Path | str = "data/artifacts/figures",
        max_dimension_pixels: int = 10000,
        max_figure_bytes: int = 26214400,
    ) -> None:
        """Initialize figure extractor with target artifacts directory and bounds."""
        self.artifacts_dir = Path(artifacts_dir)
        self.max_dimension_pixels = max_dimension_pixels
        self.max_figure_bytes = max_figure_bytes

    def extract_figures_from_pdf_page(
        self,
        pdf_path: Path,
        page_number: int,
    ) -> list[ExtractedFigure]:
        """Extract embedded image figures from a PDF page using pypdfium2.

        Args:
            pdf_path: Path to the target PDF file.
            page_number: 1-based page index.

        Returns:
            List of ExtractedFigure records with content-addressed artifact paths.
        """
        if pdfium is None:
            return []

        figures: list[ExtractedFigure] = []
        doc = None

        try:
            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(str(pdf_path))
                if page_number < 1 or page_number > len(doc):
                    return []

                page = doc[page_number - 1]
                page_w = page.get_width()
                page_h = page.get_height()

            # Iterate through page objects to find FPDF_PAGEOBJ_IMAGE
            # In pypdfium2, page.get_objects() yields PdfObject instances
            for obj_idx, obj in enumerate(page.get_objects()):
                # Check if object is an image
                # In pypdfium2, FPDF_PAGEOBJ_IMAGE == 3 or obj.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE
                obj_type = getattr(obj, "type", None)
                is_image = False
                if obj_type is not None:
                    # In pdfium, image object type is 3
                    is_image = (obj_type == 3) or (
                        hasattr(pdfium.raw, "FPDF_PAGEOBJ_IMAGE")
                        and obj_type == pdfium.raw.FPDF_PAGEOBJ_IMAGE
                    )

                if not is_image:
                    continue

                # Get bounding box in PDF points (left, bottom, right, top)
                try:
                    bounds = obj.get_bounds()
                except Exception:
                    bounds = None

                if not bounds or len(bounds) < 4:
                    continue

                b_l, b_b, b_r, b_t = bounds[0], bounds[1], bounds[2], bounds[3]
                # Filter out degenerate / tiny 0x0 images
                if (b_r - b_l) <= 1.0 or (b_t - b_b) <= 1.0:
                    continue

                bbox = BoundingBox(
                    l=float(b_l),
                    b=float(b_b),
                    r=float(b_r),
                    t=float(b_t),
                    page_width=page_w,
                    page_height=page_h,
                )

                # Extract image dimensions and binary stream bytes
                image_bytes: bytes | None = None
                img_format = "png"
                width_px: int | None = None
                height_px: int | None = None

                try:
                    width_px, height_px = obj.get_px_size()
                    # Validate dimension bounds before reading full stream
                    if (width_px and width_px > self.max_dimension_pixels) or (
                        height_px and height_px > self.max_dimension_pixels
                    ):
                        logger.warning(
                            "Figure %d on page %d dimensions (%sx%s) exceed limit of %d px",
                            obj_idx,
                            page_number,
                            width_px,
                            height_px,
                            self.max_dimension_pixels,
                        )
                        figures.append(
                            ExtractedFigure(
                                figure_id=f"fig_{page_number}_{obj_idx}_{uuid.uuid4().hex[:6]}",
                                page_number=page_number,
                                figure_type=FigureType.IMAGE,
                                bbox=bbox,
                                artifact_path=None,
                                width_px=width_px,
                                height_px=height_px,
                                is_embedded_image=True,
                                extraction_method="dimension_limit_exceeded",
                                confidence=0.0,
                            )
                        )
                        continue

                    raw_data = obj.get_data()
                    if len(raw_data) > self.max_figure_bytes:
                        logger.warning(
                            "Figure %d on page %d size (%d bytes) exceeds limit of %d bytes",
                            obj_idx,
                            page_number,
                            len(raw_data),
                            self.max_figure_bytes,
                        )
                        figures.append(
                            ExtractedFigure(
                                figure_id=f"fig_{page_number}_{obj_idx}_{uuid.uuid4().hex[:6]}",
                                page_number=page_number,
                                figure_type=FigureType.IMAGE,
                                bbox=bbox,
                                artifact_path=None,
                                width_px=width_px,
                                height_px=height_px,
                                is_embedded_image=True,
                                extraction_method="size_limit_exceeded",
                                confidence=0.0,
                            )
                        )
                        continue

                    filters = obj.get_filters()

                    if any("DCTDecode" in str(f) for f in filters) or raw_data.startswith(
                        b"\xff\xd8"
                    ):
                        img_format = "jpg"
                        image_bytes = raw_data
                    elif raw_data.startswith(b"\x89PNG"):
                        img_format = "png"
                        image_bytes = raw_data
                    elif width_px and height_px and len(raw_data) == (width_px * height_px * 3):
                        # Convert raw RGB to standard PPM format with zero dependencies
                        ppm_header = f"P6\n{width_px} {height_px}\n255\n".encode("ascii")
                        image_bytes = ppm_header + raw_data
                        img_format = "ppm"
                    else:
                        image_bytes = raw_data
                        img_format = "bin"
                except Exception as e:
                    logger.debug("Failed extracting image bytes from object %d: %s", obj_idx, e)

                artifact_rel_path: str | None = None
                sha256_hex: str | None = None

                if image_bytes:
                    sha256_hex = hashlib.sha256(image_bytes).hexdigest()
                    artifact_rel_path = self._store_artifact(image_bytes, sha256_hex, img_format)

                figure_id = f"fig_{page_number}_{obj_idx}_{uuid.uuid4().hex[:6]}"
                figures.append(
                    ExtractedFigure(
                        figure_id=figure_id,
                        page_number=page_number,
                        figure_type=FigureType.IMAGE,
                        bbox=bbox,
                        artifact_path=artifact_rel_path,
                        content_hash=sha256_hex,
                        image_format=img_format if image_bytes else None,
                        width_px=width_px,
                        height_px=height_px,
                        is_embedded_image=True,
                        extraction_method="pdfium_object",
                        confidence=0.95 if image_bytes else 0.70,
                    )
                )

            return figures
        except Exception:
            return []
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def save_figure_bytes(
        self,
        image_bytes: bytes,
        page_number: int,
        bbox: BoundingBox,
        image_format: str = "png",
        caption: str | None = None,
        figure_type: FigureType = FigureType.IMAGE,
    ) -> ExtractedFigure:
        """Store externally provided image bytes into content-addressed storage.

        Args:
            image_bytes: Raw binary image payload.
            page_number: Page index.
            bbox: Bounding box of the figure.
            image_format: Image file extension (e.g. 'png', 'jpg').
            caption: Optional caption text.
            figure_type: Semantic figure type.

        Returns:
            ExtractedFigure referencing the stored content-addressed artifact.
        """
        if len(image_bytes) > self.max_figure_bytes:
            raise ValueError(
                f"Image bytes size ({len(image_bytes)} bytes) exceeds maximum allowable limit of "
                f"{self.max_figure_bytes} bytes"
            )

        sha256_hex = hashlib.sha256(image_bytes).hexdigest()
        rel_path = self._store_artifact(image_bytes, sha256_hex, image_format)

        return ExtractedFigure(
            figure_id=f"fig_{page_number}_{uuid.uuid4().hex[:8]}",
            page_number=page_number,
            figure_type=figure_type,
            bbox=bbox,
            caption=caption,
            artifact_path=rel_path,
            content_hash=sha256_hex,
            image_format=image_format,
            is_embedded_image=True,
            extraction_method="binary_storage",
            confidence=1.0,
        )

    def _store_artifact(self, data: bytes, sha256_hex: str, ext: str) -> str:
        """Atomically store binary data into shard directory data/artifacts/figures/ab/abcdef...ext.

        Returns relative path string.
        """
        shard = sha256_hex[:2]
        shard_dir = self.artifacts_dir / shard
        shard_dir.mkdir(parents=True, exist_ok=True)

        target_file = shard_dir / f"{sha256_hex}.{ext}"
        if not target_file.exists():
            temp_file = shard_dir / f".tmp_{sha256_hex}_{uuid.uuid4().hex[:6]}.{ext}"
            temp_file.write_bytes(data)
            temp_file.replace(target_file)

        return str(target_file.as_posix())
