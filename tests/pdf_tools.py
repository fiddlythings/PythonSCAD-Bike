# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Independent PDF checks via Poppler (pdfinfo, pdftotext, pdftoppm).

The point of these helpers is that they are NOT our code: they read our PDFs the way
a viewer would. Each raises CalledProcessError when the tool rejects the file.
"""

import html
import math
import re
import subprocess
from pathlib import Path

PT = 72 / 25.4


def _run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def page_sizes_pt(pdf: Path) -> list[tuple[float, float]]:
    """Every page's size in points, as `pdfinfo` reports it."""
    pages = int(re.search(r"^Pages:\s+(\d+)", _run("pdfinfo", str(pdf)), re.M)[1])
    out = _run("pdfinfo", "-f", "1", "-l", str(pages), str(pdf))
    sizes = re.findall(r"^Page\s+\d+ size:\s+([\d.]+) x ([\d.]+) pts", out, re.M)
    return [(float(w), float(h)) for w, h in sizes]


def _pages(page: int | None) -> list[str]:
    return [] if page is None else ["-f", str(page), "-l", str(page)]


def text(pdf: Path, page: int | None = None) -> str:
    """All text (or one page's), `pdftotext -layout`."""
    return _run("pdftotext", "-layout", *_pages(page), str(pdf), "-")


def word_boxes(pdf: Path, page: int | None = None) -> list[tuple[str, float, float, float, float]]:
    """(word, xmin, ymin, xmax, ymax) in pt, top-down y, from `pdftotext -bbox`."""
    out = _run("pdftotext", "-bbox", *_pages(page), str(pdf), "-")
    pattern = (
        r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">'
        r"([^<]*)</word>"
    )
    return [
        (html.unescape(w), float(a), float(b), float(c), float(d))
        for a, b, c, d, w in re.findall(pattern, out)
    ]


def render_png(pdf: Path, prefix: Path, dpi: int = 150) -> list[Path]:
    """Render every page with `pdftoppm -r dpi -png`; return the PNG files."""
    subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-png", str(pdf), str(prefix)],
        check=True,
        capture_output=True,
    )
    return sorted(prefix.parent.glob(prefix.name + "-*.png"))


# --- content-stream reader (independent of the writer's code) -------------------------


# One text object as our writer makes it: font and size, `x y Td` or `a b c d x y Tm`, one
# literal string (escapes and all, so a " ET" or " Tj ET" inside it is part of the text),
# shown with Tj.
TEXT_OBJECT = (r"BT /F1 ([\d.]+) Tf ((?:-?[\d.]+ )+)(Td|Tm) "
               r"\(((?:\\.|[^\\()])*)\) Tj ET")


def content_streams(data: bytes) -> list[str]:
    """Each page's content stream, in page order (our writer: one per page)."""
    return [s.decode("latin-1") for s in re.findall(rb"stream\n(.*?)\nendstream", data, re.S)]


def stroked_paths(stream: str) -> list:
    """Every stroked path: (tags, width_pt, closed, [(x_mm, y_mm), ...])."""
    stream = re.sub(TEXT_OBJECT, "", stream)  # drop text objects
    assert not re.search(r"\bBT\b", stream), "a text object of an unknown form"
    out, tags, width, points, operands = [], [], None, None, []
    for token in stream.split():
        if token == "BMC":
            tags.append(operands[-1].lstrip("/"))
        elif token == "EMC":
            tags.pop()
        elif token == "w":
            width = float(operands[-1])
        elif token == "m":
            points = [(float(operands[-2]) / PT, float(operands[-1]) / PT)]
        elif token == "l":
            points.append((float(operands[-2]) / PT, float(operands[-1]) / PT))
        elif token in ("S", "s"):
            out.append((tuple(tags), width, token == "s", points))
            points = None
        elif re.fullmatch(r"[-\d.]+|/\w+|\[.*|.*\]", token):
            operands.append(token)
            continue
        operands = []
    return out


def title_frame(stream: str) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) in mm of a page's title block frame: its one closed path drawn
    outside every marked group."""
    [pts] = [pts for tags, _, closed, pts in stroked_paths(stream) if closed and not tags]
    return (min(x for x, _ in pts), min(y for _, y in pts),
            max(x for x, _ in pts), max(y for _, y in pts))


def _literal(body: str) -> str:
    """A PDF literal string's text (the bytes between its parentheses), decoded as
    WinAnsiEncoding (Python's cp1252), the font's encoding."""
    raw = re.sub(r"\\([0-7]{1,3}|.)",
                 lambda m: chr(int(m[1], 8)) if m[1][0] in "01234567" else m[1], body)
    return raw.encode("latin-1").decode("cp1252")


def text_runs(stream: str) -> list:
    """Every text-showing run: (tags, text, size_mm, origin_mm, angle_deg).

    The origin is the start of the run's baseline, from `x y Td` or the text matrix
    `a b c d x y Tm`; the angle is the matrix's baseline direction, atan2(b, a). A text
    matrix must be a pure rotation (c = -b, d = a, a^2 + b^2 = 1, to 1e-4): a mirrored,
    sheared or scaled one, or a text object of another form, is an AssertionError.
    """
    out, tags = [], []
    for m in re.finditer(TEXT_OBJECT + r"|/(\w+) BMC|\bEMC\b|\bBT\b", stream):
        if m[5]:
            tags.append(m[5])
        elif m[0] == "EMC":
            tags.pop()
        elif m[0] == "BT":
            raise AssertionError(f"unreadable text object at {stream[m.start():][:80]!r}")
        else:
            nums = [float(v) for v in m[2].split()]
            if m[3] == "Td":
                assert len(nums) == 2, m[0]
                a, b, x, y = 1.0, 0.0, *nums
            else:
                assert len(nums) == 6, m[0]
                a, b, c, d, x, y = nums
                assert (abs(c + b) <= 1e-4 and abs(d - a) <= 1e-4
                        and abs(a * a + b * b - 1) <= 1e-4), f"text matrix not a rotation: {m[0]}"
            out.append((tuple(tags), _literal(m[4]), float(m[1]) / PT, (x / PT, y / PT),
                        math.degrees(math.atan2(b, a))))
    return out


def run_quad(origin, angle_deg: float, length: float, size: float, shrink: float = 0.0):
    """Corners (mm) of a run's box: `length` along its baseline from `origin`, from 0.25 x
    size below the baseline to 1 x size above it (Helvetica's descender is 0.21 em, its
    ascender 0.72 em), shrunk by `shrink` on every side."""
    c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))

    def at(u, v):
        return (origin[0] + u * c - v * s, origin[1] + u * s + v * c)

    lo, hi = -0.25 * size + shrink, size - shrink
    return [at(shrink, lo), at(length - shrink, lo), at(length - shrink, hi), at(shrink, hi)]


def overlap(poly_a, poly_b) -> bool:
    """Separating-axis test for two convex polygons (a segment is a 2-point polygon)."""
    for poly in (poly_a, poly_b):
        for i in range(len(poly)):
            (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % len(poly)]
            axis = (y0 - y1, x1 - x0)
            if axis == (0, 0):
                continue
            pa = [axis[0] * x + axis[1] * y for x, y in poly_a]
            pb = [axis[0] * x + axis[1] * y for x, y in poly_b]
            if max(pa) <= min(pb) or max(pb) <= min(pa):
                return False
    return True


def word_quads(pdf: Path, page: int, shrink: float = 0.2) -> list:
    """(word, box corners in mm, y up) for one page; boxes shrunk by `shrink` mm."""
    h_pt = page_sizes_pt(pdf)[page - 1][1]
    out = []
    for word, x0, y0, x1, y1 in word_boxes(pdf, page):
        box = (x0 / PT + shrink, (h_pt - y1) / PT + shrink,
               x1 / PT - shrink, (h_pt - y0) / PT - shrink)
        out.append((word, [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]),
                           (box[0], box[3])]))
    return out
