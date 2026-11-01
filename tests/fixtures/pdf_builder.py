"""Synthetic PDF generator for unit and integration testing.

Generates standard-compliant, minimal valid PDF documents representing:
1. Pure Digital PDFs (native text operators and font definitions).
2. Pure Scanned PDFs (raster image XObjects with zero text streams).
3. Mixed PDFs (Page 1 digital text, Page 2 scanned image).
4. Encrypted PDFs (/Encrypt trailer marker).
5. Corrupt / Truncated PDFs.
"""

from pathlib import Path


def create_minimal_digital_pdf(output_path: Path, text: str = "DocAgent Digital Test") -> Path:
    """Generate a valid, minimal single-page digital PDF containing native text."""
    stream_content = f"BT\n/F1 18 Tf\n50 700 Td\n({text}) Tj\nET\n".encode("ascii")
    stream_len = len(stream_content)

    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")

    # Catalog
    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    # Pages tree
    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")

    # Page 1
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        b"3 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\n"
        b"endobj\n"
    )

    # Content stream
    o4 = len(pdf_bytes)
    pdf_bytes.extend(f"4 0 obj\n<< /Length {stream_len} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(stream_content)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # Font
    o5 = len(pdf_bytes)
    pdf_bytes.extend(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    # xref
    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for off in (o1, o2, o3, o4, o5):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    # trailer
    pdf_bytes.extend(
        f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path


def create_minimal_scanned_pdf(output_path: Path) -> Path:
    """Generate a valid single-page scanned PDF with image XObject and no text operators."""
    img_data = b"\xff\xff\xff" * 100  # 10x10 white pixels
    img_len = len(img_data)

    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")

    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")

    # Page with image XObject resource and NO fonts or text operators
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        b"3 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /XObject << /Im1 4 0 R >> >> /Contents 5 0 R >>\n"
        b"endobj\n"
    )

    # Image object
    o4 = len(pdf_bytes)
    pdf_bytes.extend(
        f"4 0 obj\n<< /Type /XObject /Subtype /Image /Width 10 /Height 10 "
        f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {img_len} >>\nstream\n".encode("ascii")
    )
    pdf_bytes.extend(img_data)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # Content stream drawing the image
    stream_content = b"q 100 0 0 100 50 600 cm /Im1 Do Q\n"
    o5 = len(pdf_bytes)
    pdf_bytes.extend(f"5 0 obj\n<< /Length {len(stream_content)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(stream_content)
    pdf_bytes.extend(b"endstream\nendobj\n")

    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for off in (o1, o2, o3, o4, o5):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf_bytes.extend(
        f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path


def create_minimal_mixed_pdf(output_path: Path) -> Path:
    """Generate a valid two-page mixed PDF: Page 1 is Digital, Page 2 is Scanned."""
    text_content = b"BT\n/F1 18 Tf\n50 700 Td\n(Page 1 Digital) Tj\nET\n"
    img_data = b"\xff\xff\xff" * 100
    img_content = b"q 100 0 0 100 50 600 cm /Im1 Do Q\n"

    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")

    # 1: Catalog
    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    # 2: Pages tree with 2 pages
    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n")

    # 3: Page 1 (Digital)
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        b"3 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>\n"
        b"endobj\n"
    )

    # 4: Page 2 (Scanned)
    o4 = len(pdf_bytes)
    pdf_bytes.extend(
        b"4 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Rotate 90 "
        b"/Resources << /XObject << /Im1 6 0 R >> >> /Contents 8 0 R >>\n"
        b"endobj\n"
    )

    # 5: Page 1 text stream
    o5 = len(pdf_bytes)
    pdf_bytes.extend(f"5 0 obj\n<< /Length {len(text_content)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(text_content)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # 6: Page 2 Image object
    o6 = len(pdf_bytes)
    pdf_bytes.extend(
        f"6 0 obj\n<< /Type /XObject /Subtype /Image /Width 10 /Height 10 "
        f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_data)} >>\nstream\n".encode(
            "ascii"
        )
    )
    pdf_bytes.extend(img_data)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # 7: Font definition
    o7 = len(pdf_bytes)
    pdf_bytes.extend(b"7 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    # 8: Page 2 stream drawing image
    o8 = len(pdf_bytes)
    pdf_bytes.extend(f"8 0 obj\n<< /Length {len(img_content)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(img_content)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 9\n0000000000 65535 f \n")
    for off in (o1, o2, o3, o4, o5, o6, o7, o8):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf_bytes.extend(
        f"trailer\n<< /Size 9 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path


def create_encrypted_pdf(output_path: Path) -> Path:
    """Generate a valid PDF containing /Encrypt dictionary in trailer."""
    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")
    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n")
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        b"3 0 obj\n<< /Filter /Standard /V 2 /R 3 /O (password) /U (user) /P -4 >>\nendobj\n"
    )

    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for off in (o1, o2, o3):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf_bytes.extend(
        f"trailer\n<< /Size 4 /Root 1 0 R /Encrypt 3 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path


def create_minimal_png(output_path: Path, width: int = 100, height: int = 80) -> Path:
    """Generate a minimal valid 100x80 PNG file with IHDR chunk."""
    import struct
    import zlib

    # PNG magic signature
    png = bytearray(b"\x89PNG\r\n\x1a\n")

    # IHDR chunk: width (4), height (4), bit depth (1), color type (2: RGB), etc.
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data)
    png.extend(struct.pack(">I", len(ihdr_data)))
    png.extend(b"IHDR")
    png.extend(ihdr_data)
    png.extend(struct.pack(">I", ihdr_crc))

    # IDAT chunk (compressed scanlines)
    raw_scanlines = bytearray()
    for _ in range(height):
        raw_scanlines.append(0)  # filter type 0 (None)
        raw_scanlines.extend(b"\xff\xff\xff" * width)  # white pixels
    idat_data = zlib.compress(bytes(raw_scanlines))
    idat_crc = zlib.crc32(b"IDAT" + idat_data)
    png.extend(struct.pack(">I", len(idat_data)))
    png.extend(b"IDAT")
    png.extend(idat_data)
    png.extend(struct.pack(">I", idat_crc))

    # IEND chunk
    iend_crc = zlib.crc32(b"IEND")
    png.extend(struct.pack(">I", 0))
    png.extend(b"IEND")
    png.extend(struct.pack(">I", iend_crc))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(png)
    return output_path


def create_minimal_jpeg(output_path: Path, width: int = 80, height: int = 60) -> Path:
    """Generate a minimal valid JPEG header with SOF0 marker for width and height."""
    import struct

    jpeg = bytearray()
    jpeg.extend(b"\xff\xd8")  # SOI marker

    # APP0 marker
    app0_data = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    jpeg.extend(b"\xff\xe0")
    jpeg.extend(struct.pack(">H", len(app0_data) + 2))
    jpeg.extend(app0_data)

    # SOF0 marker (baseline DCT) containing dimensions
    # precision (1), height (2), width (2), components (3)
    sof0_payload = struct.pack(">BHHB", 8, height, width, 3)
    sof0_payload += b"\x01\x11\x00\x02\x11\x01\x03\x11\x01"
    jpeg.extend(b"\xff\xc0")
    jpeg.extend(struct.pack(">H", len(sof0_payload) + 2))
    jpeg.extend(sof0_payload)

    # EOI marker
    jpeg.extend(b"\xff\xd9")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(jpeg)
    return output_path


def create_flate_compressed_digital_pdf(
    output_path: Path, text: str = "DocAgent Flate Compressed"
) -> Path:
    """Generate a valid digital PDF with FlateDecode-compressed content stream."""
    import zlib

    raw_stream = f"BT\n/F1 14 Tf\n72 700 Td\n({text}) Tj\nET\n".encode("ascii")
    compressed = zlib.compress(raw_stream)

    buf = bytearray()
    buf.extend(b"%PDF-1.4\n")
    buf.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    buf.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    buf.extend(
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources 5 0 R >>\nendobj\n"
    )
    buf.extend(
        f"4 0 obj\n<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
    )
    buf.extend(compressed)
    buf.extend(b"\nendstream\nendobj\n")
    buf.extend(
        b"5 0 obj\n<< /Font << /F1 << /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica >> >> >>\nendobj\n"
    )
    buf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    buf.extend(
        b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
        b"0000000216 00000 n \n0000000320 00000 n \n"
    )
    buf.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n450\n%%EOF\n")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(bytes(buf))
    return output_path


def create_page_with_text_and_image_pdf(output_path: Path) -> Path:
    """Generate a single-page PDF containing both digital text and a raster image XObject."""
    img_data = b"\xff\x00\x00" * 25  # 5x5 red image
    raw_stream = b"BT\n/F1 12 Tf\n50 700 Td\n(Composite Page Header) Tj\nET\n/Im1 Do\n"

    buf = bytearray()
    buf.extend(b"%PDF-1.4\n")
    buf.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    buf.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    buf.extend(
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> /XObject << /Im1 5 0 R >> >> "
        b"/Contents 6 0 R >>\nendobj\n"
    )
    buf.extend(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    buf.extend(
        f"5 0 obj\n<< /Type /XObject /Subtype /Image /Width 5 /Height 5 "
        f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_data)} >>\nstream\n".encode(
            "ascii"
        )
    )
    buf.extend(img_data)
    buf.extend(b"\nendstream\nendobj\n")
    buf.extend(f"6 0 obj\n<< /Length {len(raw_stream)} >>\nstream\n".encode("ascii"))
    buf.extend(raw_stream)
    buf.extend(b"\nendstream\nendobj\n")
    buf.extend(b"xref\n0 7\n0000000000 65535 f \n")
    buf.extend(b"trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n500\n%%EOF\n")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(bytes(buf))
    return output_path


def create_unsupported_filter_pdf(output_path: Path) -> Path:
    """Generate a PDF with an unsupported stream filter (/LZWDecode)."""
    pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length 16 /Filter /LZWDecode >>\nstream\n"
        b"\x80\x0b\x60\x50\x22\x05\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\nendstream\nendobj\n"
        b"xref\n0 5\n0000000000 65535 f \n"
        b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n300\n%%EOF\n"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf)
    return output_path


def create_empty_content_page_pdf(output_path: Path) -> Path:
    """Generate a valid PDF page with zero text and zero images."""
    pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"xref\n0 4\n0000000000 65535 f \n"
        b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n200\n%%EOF\n"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf)
    return output_path


def create_structured_digital_pdf(output_path: Path) -> Path:
    """Generate a multi-page PDF with headers, headings, paragraphs, tables, and footers."""
    # Page 1 text stream
    p1_stream = (
        b"BT\n/F1 10 Tf\n50 750 Td\n(DocAgent Architecture Report) Tj\nET\n"
        b"BT\n/F1 16 Tf\n50 700 Td\n(1. Overview) Tj\nET\n"
        b"BT\n/F1 10 Tf\n50 660 Td\n"
        b"(This is the primary overview paragraph for the document intelligence platform.) Tj\nET\n"
        b"BT\n/F1 10 Tf\n50 580 Td\n(Quarter       Revenue       Expenses) Tj\nET\n"
        b"BT\n/F1 10 Tf\n50 560 Td\n(Q1            1000          750) Tj\nET\n"
        b"BT\n/F1 10 Tf\n50 540 Td\n(Q2            1200          800) Tj\nET\n"
        b"BT\n/F1 9 Tf\n280 40 Td\n(Page 1 of 2) Tj\nET\n"
    )

    # Page 2 text stream
    p2_stream = (
        b"BT\n/F1 10 Tf\n50 750 Td\n(DocAgent Architecture Report) Tj\nET\n"
        b"BT\n/F1 16 Tf\n50 700 Td\n(2. Technical Performance) Tj\nET\n"
        b"BT\n/F1 10 Tf\n50 660 Td\n"
        b"(Second page body text evaluating throughput and latency.) Tj\nET\n"
        b"BT\n/F1 9 Tf\n280 40 Td\n(Page 2 of 2) Tj\nET\n"
    )

    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")

    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n")

    # Page 1
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        b"3 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>\n"
        b"endobj\n"
    )

    # Page 2
    o4 = len(pdf_bytes)
    pdf_bytes.extend(
        b"4 0 obj\n"
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 6 0 R /Resources << /Font << /F1 7 0 R >> >> >>\n"
        b"endobj\n"
    )

    # Stream 1
    o5 = len(pdf_bytes)
    pdf_bytes.extend(f"5 0 obj\n<< /Length {len(p1_stream)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(p1_stream)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # Stream 2
    o6 = len(pdf_bytes)
    pdf_bytes.extend(f"6 0 obj\n<< /Length {len(p2_stream)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(p2_stream)
    pdf_bytes.extend(b"\nendstream\nendobj\n")

    # Font
    o7 = len(pdf_bytes)
    pdf_bytes.extend(b"7 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 8\n0000000000 65535 f \n")
    for off in (o1, o2, o3, o4, o5, o6, o7):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    pdf_bytes.extend(
        f"trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path


def create_scanned_pdf_with_text(
    output_path: Path, text: str = "DOCAGENT OCR ACCEPTANCE TEST 2026"
) -> Path:
    """Generate a pure SCANNED PDF with rasterized text and no native fonts/text operators."""
    import tempfile

    import pypdfium2 as pdfium

    with tempfile.TemporaryDirectory() as td:
        dig_pdf = Path(td) / "temp_digital.pdf"
        create_minimal_digital_pdf(dig_pdf, text=text)
        doc = pdfium.PdfDocument(dig_pdf)
        p0 = doc.get_page(0)
        bm = p0.render(scale=1.0, rev_byteorder=True)
        w, h, stride = bm.width, bm.height, bm.stride
        raw_b = bytes(bm.buffer)
        row_l = w * 3
        rgb = (
            raw_b
            if stride == row_l
            else b"".join(raw_b[y * stride : y * stride + row_l] for y in range(h))
        )
        bm.close()
        doc.close()

    pdf_bytes = bytearray()
    pdf_bytes.extend(b"%PDF-1.4\n")
    o1 = len(pdf_bytes)
    pdf_bytes.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    o2 = len(pdf_bytes)
    pdf_bytes.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    o3 = len(pdf_bytes)
    pdf_bytes.extend(
        f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] "
        f"/Resources << /XObject << /Im1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n".encode("ascii")
    )
    o4 = len(pdf_bytes)
    pdf_bytes.extend(
        f"4 0 obj\n<< /Type /XObject /Subtype /Image /Width {w} /Height {h} "
        f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(rgb)} >>\nstream\n".encode(
            "ascii"
        )
    )
    pdf_bytes.extend(rgb)
    pdf_bytes.extend(b"\nendstream\nendobj\n")
    stream_content = f"q {w} 0 0 {h} 0 0 cm /Im1 Do Q\n".encode("ascii")
    o5 = len(pdf_bytes)
    pdf_bytes.extend(f"5 0 obj\n<< /Length {len(stream_content)} >>\nstream\n".encode("ascii"))
    pdf_bytes.extend(stream_content)
    pdf_bytes.extend(b"endstream\nendobj\n")
    xref = len(pdf_bytes)
    pdf_bytes.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for off in (o1, o2, o3, o4, o5):
        pdf_bytes.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf_bytes.extend(
        f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(pdf_bytes)
    return output_path
