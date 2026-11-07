"""PDF Page Rendering Engine with Streaming and Configurable DPI Controls."""

import contextlib
import logging
import struct
import time
import zlib
from collections.abc import Generator
from pathlib import Path

from docagent.document_intelligence.config import IngestionConfig, load_ingestion_config
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.pdfium_lock import PDFIUM_LOCK
from docagent.document_intelligence.rendering.models import RenderedPage

logger = logging.getLogger(__name__)


def encode_rgb_to_png(
    width: int, height: int, rgb_data: bytes, stride: int | None = None
) -> bytes:
    """Encode raw RGB pixel buffer directly to valid PNG bytes using standard zlib."""
    row_len = width * 3
    strd = stride or row_len
    raw_scanlines = bytearray()
    for y in range(height):
        raw_scanlines.append(0)  # filter type 0 (None)
        start = y * strd
        raw_scanlines.extend(rgb_data[start : start + row_len])

    compressed = zlib.compress(bytes(raw_scanlines), level=6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    png = bytearray(b"\x89PNG\r\n\x1a\n")
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png.extend(chunk(b"IHDR", ihdr))
    png.extend(chunk(b"IDAT", compressed))
    png.extend(chunk(b"IEND", b""))
    return bytes(png)


class PDFRenderingError(Exception):
    """Raised when page rendering encounters an error or breaches resource bounds."""


class PDFRenderer:
    """Renders PDF pages into images using page-by-page streaming to minimize memory usage."""

    def __init__(self, config: IngestionConfig | None = None) -> None:
        self.config = config or load_ingestion_config()

    def render_page(
        self,
        pdf_path: Path | str,
        page_number: int,
        dpi: int | None = None,
        output_dir: Path | str | None = None,
        image_format: str = "ppm",
    ) -> RenderedPage:
        """Render a single page from a PDF to an image file (PNG or PPM)."""
        start_time = time.perf_counter()
        src = Path(pdf_path)

        if not src.exists():
            raise PDFRenderingError(f"PDF file does not exist: {src}")

        effective_dpi = dpi or self.config.default_rendering_dpi
        if effective_dpi > self.config.max_rendering_dpi:
            raise PDFRenderingError(
                f"Requested DPI ({effective_dpi}) exceeds configured maximum limit of "
                f"{self.config.max_rendering_dpi}"
            )

        # Inspect PDF geometry
        inspection = PDFModalityDetector.inspect_pdf(src)
        if not inspection.is_valid_format or not inspection.is_readable:
            raise PDFRenderingError(
                f"Cannot render unreadable or malformed PDF: {inspection.error_message}"
            )

        if page_number < 1 or page_number > inspection.page_count:
            raise PDFRenderingError(
                f"Requested page {page_number} out of bounds (1..{inspection.page_count})"
            )

        # Retrieve page dimensions
        page_idx = page_number - 1
        page_info = (
            inspection.pages[page_idx] if page_idx < len(inspection.pages) else inspection.pages[0]
        )

        width_px = int(page_info.width_pts * effective_dpi / 72.0)
        height_px = int(page_info.height_pts * effective_dpi / 72.0)

        if (
            width_px > self.config.max_dimension_pixels
            or height_px > self.config.max_dimension_pixels
        ):
            raise PDFRenderingError(
                f"Rendered dimensions ({width_px}x{height_px}) exceed maximum allowed limit of "
                f"{self.config.max_dimension_pixels}px"
            )

        # Determine target output path
        out_dir = Path(output_dir) if output_dir else Path("data/temporary") / "rendered_pages"
        out_dir.mkdir(parents=True, exist_ok=True)
        fmt = image_format.lower()
        img_filename = f"{src.stem}_p{page_number}_{effective_dpi}dpi.{fmt}"
        img_path = out_dir / img_filename

        # Render page via pypdfium2 raw bitmap buffer
        doc = None
        bitmap = None
        actual_w = width_px
        actual_h = height_px
        try:
            import pypdfium2 as pdfium

            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(str(src))
                page = doc.get_page(page_idx)
                scale = effective_dpi / 72.0
                # rev_byteorder=True switches default BGR to standard RGB order
                bitmap = page.render(scale=scale, rev_byteorder=True)
                actual_w = bitmap.width
                actual_h = bitmap.height
                stride = bitmap.stride
                raw_bytes = bytes(bitmap.buffer)
                row_len = actual_w * 3

                if stride == row_len:
                    rgb_data = raw_bytes
                else:
                    rgb_data = b"".join(
                        raw_bytes[y * stride : y * stride + row_len] for y in range(actual_h)
                    )

                tmp_img_path = out_dir / f".tmp_{img_filename}"
                if fmt == "png":
                    png_bytes = encode_rgb_to_png(actual_w, actual_h, rgb_data)
                    tmp_img_path.write_bytes(png_bytes)
                else:
                    header = f"P6\n{actual_w} {actual_h}\n255\n".encode("ascii")
                    tmp_img_path.write_bytes(header + rgb_data)
                tmp_img_path.replace(img_path)
        except ImportError as e:
            raise PDFRenderingError("pypdfium2 is required for PDF page rendering") from e
        except Exception as e:
            logger.error("PDF page rendering failed for %s p%d: %s", src.name, page_number, e)
            raise PDFRenderingError(f"PDF rendering failed for page {page_number}: {e}") from e
        finally:
            if bitmap is not None:
                with contextlib.suppress(Exception):
                    bitmap.close()
            if doc is not None:
                with contextlib.suppress(Exception):
                    doc.close()

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        file_size = img_path.stat().st_size

        return RenderedPage(
            page_number=page_number,
            width_px=actual_w,
            height_px=actual_h,
            dpi=effective_dpi,
            image_format=fmt,
            image_path=img_path,
            file_size_bytes=file_size,
            render_duration_ms=duration_ms,
        )

    def render_pages_stream(
        self,
        pdf_path: Path | str,
        start_page: int = 1,
        end_page: int | None = None,
        dpi: int | None = None,
        output_dir: Path | str | None = None,
    ) -> Generator[RenderedPage]:
        """Stream rendered pages one by one as a generator to preserve constant memory footprint."""
        src = Path(pdf_path)
        inspection = PDFModalityDetector.inspect_pdf(src)
        total_pages = inspection.page_count
        effective_end = min(end_page or total_pages, total_pages)

        for p in range(start_page, effective_end + 1):
            yield self.render_page(pdf_path, page_number=p, dpi=dpi, output_dir=output_dir)
