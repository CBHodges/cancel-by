"""Write minimal deterministic one-page PDFs: selectable-text pages and image-only scan pages.

No dates, IDs, metadata or compression libraries are used, so bytes are identical everywhere.
"""

PAGE_WIDTH_PT = 612
PAGE_HEIGHT_PT = 792
MARGIN_PT = 36
COURIER_ADVANCE = 0.6
MAX_FONT_PT = 10.0


def _escape(text):
    if any(ord(c) > 126 or ord(c) < 32 for c in text):
        raise ValueError("text PDF fixtures support printable ASCII only")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _assemble(objects):
    """Serialize numbered objects with an exact cross-reference table."""
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref_at
    return bytes(out)


def _stream(dictionary, data):
    return b"<< " + dictionary + b" /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def _page_objects(resources, content):
    return [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources %s /Contents 4 0 R >>"
        % (PAGE_WIDTH_PT, PAGE_HEIGHT_PT, resources),
        _stream(b"", content),
    ]


def font_size_for(lines):
    """Largest Courier size (<= 10 pt) that keeps the longest line inside the margins."""
    longest = max(len(line) for line in lines)
    fit = (PAGE_WIDTH_PT - 2 * MARGIN_PT) / (COURIER_ADVANCE * longest)
    return round(min(MAX_FONT_PT, fit), 2)


def text_pdf(lines):
    """One-page PDF with one selectable Courier text line per source line."""
    size = font_size_for(lines)
    leading = round(size * 1.6, 2)
    top = PAGE_HEIGHT_PT - MARGIN_PT - size
    body = [b"BT", b"/F1 %s Tf" % str(size).encode(), b"%s TL" % str(leading).encode(),
            b"1 0 0 1 %d %s Tm" % (MARGIN_PT, str(top).encode())]
    for line in lines:
        body.append(b"(" + _escape(line).encode("ascii") + b") Tj T*")
    body.append(b"ET")
    objects = _page_objects(b"<< /Font << /F1 5 0 R >> >>", b"\n".join(body))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
    return _assemble(objects)


def image_pdf(encoded_image, width_px, height_px):
    """One-page PDF whose only content is one full-page 1-bit RunLength image (no text objects)."""
    content = b"q %d 0 0 %d 0 0 cm /Im1 Do Q" % (PAGE_WIDTH_PT, PAGE_HEIGHT_PT)
    objects = _page_objects(b"<< /XObject << /Im1 5 0 R >> >>", content)
    image_dict = (b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray"
                  b" /BitsPerComponent 1 /Filter /RunLengthDecode" % (width_px, height_px))
    objects.append(_stream(image_dict, encoded_image))
    return _assemble(objects)
