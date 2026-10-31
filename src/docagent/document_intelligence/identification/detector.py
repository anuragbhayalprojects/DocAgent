"""Deterministic File Format Detector and Magic Byte Signature Validator.

Implements pure binary signature checking for PDF, PNG, and JPEG files without
relying on untrusted file extensions or external dependencies.
"""

import struct
from pathlib import Path


class FileFormatDetector:
    """Detects and validates file signatures using binary headers and structural markers."""

    PDF_MAGIC = b"%PDF-"
    PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
    JPEG_MAGIC = b"\xff\xd8\xff"

    @classmethod
    def detect(cls, path: Path | str) -> tuple[str, str, bool, str | None]:
        """Inspect file header and return (detected_format, mime_type, is_valid, error)."""
        file_path = Path(path)
        if not file_path.exists():
            return "unknown", "application/octet-stream", False, f"File not found: {file_path}"

        try:
            file_size = file_path.stat().st_size
        except OSError as e:
            return "unknown", "application/octet-stream", False, f"Cannot stat file: {e}"

        if file_size == 0:
            return "unknown", "application/octet-stream", False, "File is empty (0 bytes)"

        try:
            with file_path.open("rb") as f:
                header = f.read(1024)
        except OSError as e:
            return "unknown", "application/octet-stream", False, f"Cannot read file header: {e}"

        # 1. PDF Detection
        if header.startswith(cls.PDF_MAGIC):
            # Check EOF marker near the tail
            try:
                tail_size = min(file_size, 2048)
                with file_path.open("rb") as f:
                    f.seek(file_size - tail_size)
                    tail = f.read(tail_size)
                has_eof = b"%%EOF" in tail
                if not has_eof:
                    return (
                        "pdf",
                        "application/pdf",
                        False,
                        "PDF file is truncated or missing %%EOF marker",
                    )
                return "pdf", "application/pdf", True, None
            except OSError as e:
                return "pdf", "application/pdf", False, f"Error validating PDF tail: {e}"

        # 2. PNG Detection
        if header.startswith(cls.PNG_MAGIC):
            if len(header) < 24:
                return "png", "image/png", False, "Truncated PNG header (less than 24 bytes)"
            # Validate IHDR chunk presence
            ihdr_tag = header[12:16]
            if ihdr_tag != b"IHDR":
                return "png", "image/png", False, "Malformed PNG: Missing initial IHDR chunk"
            return "png", "image/png", True, None

        # 3. JPEG Detection
        if header.startswith(cls.JPEG_MAGIC):
            return "jpeg", "image/jpeg", True, None

        # 4. Unknown / Unsupported
        return (
            "unknown",
            "application/octet-stream",
            False,
            "Unrecognized file signature; expected PDF, PNG, or JPEG",
        )

    @classmethod
    def get_image_dimensions(cls, path: Path | str) -> tuple[int, int] | None:
        """Extract pixel dimensions (width, height) from PNG or JPEG headers."""
        file_path = Path(path)
        if not file_path.exists():
            return None

        try:
            with file_path.open("rb") as f:
                header = f.read(2048)

            # PNG dimensions: IHDR width and height are at offset 16-24
            if header.startswith(cls.PNG_MAGIC) and len(header) >= 24:
                width, height = struct.unpack(">II", header[16:24])
                return int(width), int(height)

            # JPEG dimensions: parse SOF0 / SOF2 markers
            if header.startswith(cls.JPEG_MAGIC):
                with file_path.open("rb") as f:
                    f.seek(2)
                    while True:
                        marker_prefix = f.read(1)
                        if not marker_prefix:
                            break
                        if marker_prefix != b"\xff":
                            continue
                        marker = f.read(1)
                        if not marker:
                            break
                        # SOF0 (baseline) through SOF2 (progressive)
                        if marker in (b"\xc0", b"\xc1", b"\xc2", b"\xc3"):
                            f.read(3)  # skip length and precision
                            height, width = struct.unpack(">HH", f.read(4))
                            return int(width), int(height)
                        elif marker in (b"\xd9", b"\xda"):  # EOI or SOS
                            break
                        else:
                            length_bytes = f.read(2)
                            if len(length_bytes) < 2:
                                break
                            length = struct.unpack(">H", length_bytes)[0]
                            f.seek(length - 2, 1)
        except Exception:
            return None
        return None
