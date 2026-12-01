"""Dependency-free PDF writer (FR-17, FR-21, FR-22, FR-23).

Output is deterministic PDF 1.4: one Helvetica font (WinAnsiEncoding), one
uncompressed content stream per page, no dates or IDs. Coordinates are mm on the
page converted to pt (1 mm = 72/25.4 pt) and written with 4 decimals.
"""

from scadbike.drawing.primitives import (
    Arc,
    Circle,
    Line,
    Marked,
    Polyline,
    Text,
    arc_points,
    pdf_text,
    text_left,
)

PT_PER_MM = 72 / 25.4

WIDTHS_MM = {"outline": 0.35, "centre": 0.25, "dim": 0.18}  # FR-21
DASHES_MM = {"outline": (), "centre": (6, 1.5, 0.5, 1.5), "dim": ()}  # dash-dot centre


def _num(value: float) -> str:
    """A PDF number with 4 decimals and no trailing zeros."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _pt(mm: float) -> str:
    return _num(mm * PT_PER_MM)


def _xy(p) -> str:
    return f"{_pt(p[0])} {_pt(p[1])}"


def _string(text: str) -> str:
    """A PDF literal string: specials escaped, non-ASCII bytes as octal."""
    out = []
    for byte in pdf_text(text).encode("latin-1"):
        c = chr(byte)
        if c in "()\\":
            out.append("\\" + c)
        elif byte > 0x7E:
            out.append(f"\\{byte:03o}")
        else:
            out.append(c)
    return "(" + "".join(out) + ")"


class _Content:
    """Builds one page's content stream, setting line style only when it changes."""

    def __init__(self):
        self.ops = ["0 G 0 g"]
        self.style = None

    def _use(self, style: str) -> None:
        if style != self.style:
            dash = " ".join(_pt(d) for d in DASHES_MM[style])
            self.ops.append(f"{_pt(WIDTHS_MM[style])} w [{dash}] 0 d")
            self.style = style

    def _path(self, points, style: str, closed: bool) -> None:
        self._use(style)
        ops = [f"{_xy(points[0])} m"] + [f"{_xy(p)} l" for p in points[1:]]
        ops.append("s" if closed else "S")
        self.ops.append("\n".join(ops))

    def add(self, item) -> None:
        match item:
            case Line():
                self._path([item.a, item.b], item.style, False)
            case Polyline():
                self._path(item.points, item.style, item.closed)
            case Circle():
                pts = arc_points(item.centre, item.r, 0, 360)
                self._path(pts[:-1], item.style, True)
            case Arc():
                pts = arc_points(item.centre, item.r, item.start_deg, item.end_deg)
                self._path(pts, item.style, False)
            case Text():
                x = text_left(item)
                self.ops.append(
                    f"BT /F1 {_pt(item.size)} Tf {_pt(x)} {_pt(item.at[1])} Td "
                    f"{_string(item.text)} Tj ET"
                )
            case Marked():
                self.ops.append(f"/{item.tag} BMC")
                for sub in item.items:
                    self.add(sub)
                self.ops.append("EMC")
            case _:
                raise TypeError(f"not a drawing primitive: {item!r}")

    def bytes(self) -> bytes:
        return "\n".join(self.ops).encode("ascii")


def render_pdf(pages: list) -> bytes:
    """The PDF file for `pages` (scadbike.pdf.page.Page), one PDF page each."""
    if not pages:
        raise ValueError("a PDF needs at least one page")
    # Object numbers: 1 catalog, 2 page tree, 3 font, then (page, content) pairs.
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + " ".join(f"{i} 0 R" for i in page_ids).encode()
        + f"] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
        b" /Encoding /WinAnsiEncoding >>",
    ]
    for page, page_id in zip(pages, page_ids):
        content = _Content()
        for item in page.items:
            content.add(item)
        stream = content.bytes()
        box = f"[0 0 {_pt(page.width_mm)} {_pt(page.height_mm)}]"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox {box}"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode()
        )
        objects.append(
            # The EOL before endstream is not part of the stream's /Length.
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)
