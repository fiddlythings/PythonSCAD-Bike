"""Independent PDF checks via Poppler (pdfinfo, pdftotext, pdftoppm).

The point of these helpers is that they are NOT our code: they read our PDFs the way
a viewer would. Each raises CalledProcessError when the tool rejects the file.
"""

import html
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


def content_streams(data: bytes) -> list[str]:
    """Each page's content stream, in page order (our writer: one per page)."""
    return [s.decode("latin-1") for s in re.findall(rb"stream\n(.*?)\nendstream", data, re.S)]


def stroked_paths(stream: str) -> list:
    """Every stroked path: (tags, width_pt, closed, [(x_mm, y_mm), ...])."""
    stream = re.sub(r"BT .*? ET", "", stream, flags=re.S)  # drop text objects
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
