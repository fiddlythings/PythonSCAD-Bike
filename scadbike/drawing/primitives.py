"""2D drawing primitives in millimetres, y up (FR-18 to FR-22).

Views are made of these; the page layout moves them and the PDF writer draws them.
"""

import math
from dataclasses import dataclass, replace

STYLES = ("outline", "centre", "dim")
ANCHORS = ("start", "middle", "end")
TEXT_SIZE = 3.5  # mm (FR-21)

# Sagitta tolerance for curves: segments are at most 1 degree, and short enough that
# the chord never strays more than this from the true radius (FR-22 allows 0.01 mm).
CURVE_TOLERANCE = 0.001  # mm

Point = tuple[float, float]


def _check_style(style: str) -> None:
    if style not in STYLES:
        raise ValueError(f"style {style!r} is not one of {', '.join(STYLES)}")


@dataclass(frozen=True)
class Line:
    a: Point
    b: Point
    style: str

    def __post_init__(self):
        _check_style(self.style)


@dataclass(frozen=True)
class Polyline:
    points: tuple[Point, ...]
    style: str
    closed: bool = False

    def __post_init__(self):
        _check_style(self.style)
        object.__setattr__(self, "points", tuple(tuple(p) for p in self.points))
        if len(self.points) < 2:
            raise ValueError("a polyline needs at least two points")


@dataclass(frozen=True)
class Circle:
    centre: Point
    r: float
    style: str

    def __post_init__(self):
        _check_style(self.style)
        if not self.r > 0:
            raise ValueError(f"circle radius must be positive, got {self.r}")


@dataclass(frozen=True)
class Arc:
    """Counter-clockwise from start_deg to end_deg (0 deg = +x)."""

    centre: Point
    r: float
    start_deg: float
    end_deg: float
    style: str

    def __post_init__(self):
        _check_style(self.style)
        if not self.r > 0:
            raise ValueError(f"arc radius must be positive, got {self.r}")
        if not 0 < self.end_deg - self.start_deg <= 360:
            raise ValueError("arc needs start_deg < end_deg <= start_deg + 360")


@dataclass(frozen=True)
class Text:
    at: Point
    text: str
    size: float = TEXT_SIZE
    anchor: str = "start"

    def __post_init__(self):
        if self.anchor not in ANCHORS:
            raise ValueError(f"anchor {self.anchor!r} is not one of {', '.join(ANCHORS)}")


@dataclass(frozen=True)
class Marked:
    """A tagged group; the PDF writer emits it as a marked-content sequence."""

    tag: str
    items: tuple

    def __post_init__(self):
        if not self.tag.isalnum():
            raise ValueError(f"tag must be alphanumeric, got {self.tag!r}")
        object.__setattr__(self, "items", tuple(self.items))


# --- text ------------------------------------------------------------------------

# Helvetica advance widths (1/1000 em) for printable ASCII under WinAnsiEncoding,
# from the Helvetica AFM metrics (checked against the URW metric-compatible clone).
_ASCII_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)  # fmt: skip
# The same for Latin-1 U+00A0..U+00FF (WinAnsi uses the same code points), from the
# URW metric-compatible clone's AFM (NimbusSans-Regular.afm); the degree sign is 400.
_LATIN1_WIDTHS = (
    278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611,
    667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,
)  # fmt: skip


def pdf_text(text: str) -> str:
    """The text as it will be drawn: anything Helvetica/WinAnsi cannot show becomes '?'.

    Allowed: printable ASCII and Latin-1 U+00A0..U+00FF (identical code points in
    WinAnsiEncoding). Controls and U+0080..U+009F differ or are invisible, so they go.
    """
    return "".join(
        c if 0x20 <= ord(c) <= 0x7E or 0xA0 <= ord(c) <= 0xFF else "?" for c in text
    )


def text_width(text: str, size: float = TEXT_SIZE) -> float:
    """Advance width in mm of `text` drawn in Helvetica at `size` mm."""
    units = sum(
        _ASCII_WIDTHS[ord(c) - 0x20] if ord(c) <= 0x7E else _LATIN1_WIDTHS[ord(c) - 0xA0]
        for c in pdf_text(text)
    )
    return units * size / 1000


def text_left(t: Text) -> float:
    """x of the text's left end, after applying its anchor."""
    shift = {"start": 0, "middle": 0.5, "end": 1}[t.anchor]
    return t.at[0] - shift * text_width(t.text, t.size)


# --- geometry --------------------------------------------------------------------


def arc_points(centre: Point, r: float, start_deg: float, end_deg: float) -> list[Point]:
    """Polyline on the arc: segments of at most 1 degree and CURVE_TOLERANCE sagitta."""
    sweep = end_deg - start_deg
    max_step = min(1.0, math.degrees(2 * math.acos(max(-1.0, 1 - CURVE_TOLERANCE / r))))
    n = max(1, math.ceil(sweep / max_step - 1e-9))
    cx, cy = centre
    out = []
    for i in range(n + 1):
        a = math.radians(start_deg + sweep * i / n)
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def item_points(item) -> list[Point]:
    """Points that bound the item (text: its estimated box)."""
    match item:
        case Line():
            return [item.a, item.b]
        case Polyline():
            return list(item.points)
        case Circle():
            (x, y), r = item.centre, item.r
            return [(x - r, y - r), (x + r, y + r)]
        case Arc():
            return arc_points(item.centre, item.r, item.start_deg, item.end_deg)
        case Text():
            left = text_left(item)
            right = left + text_width(item.text, item.size)
            y = item.at[1]
            # Helvetica descender ~0.21 em, ascender ~0.72 em; round out to whole em.
            return [(left, y - 0.25 * item.size), (right, y + item.size)]
        case Marked():
            return [p for sub in item.items for p in item_points(sub)]
    raise TypeError(f"not a drawing primitive: {item!r}")


def bbox(items) -> tuple[float, float, float, float]:
    """(xmin, ymin, xmax, ymax) of the items; ValueError if there are none."""
    pts = [p for item in items for p in item_points(item)]
    if not pts:
        raise ValueError("nothing to bound: no drawing items")
    xs, ys = zip(*pts)
    return min(xs), min(ys), max(xs), max(ys)


def translate(item, dx: float, dy: float):
    """A copy of the item moved by (dx, dy)."""

    def mv(p: Point) -> Point:
        return (p[0] + dx, p[1] + dy)

    match item:
        case Line():
            return replace(item, a=mv(item.a), b=mv(item.b))
        case Polyline():
            return replace(item, points=[mv(p) for p in item.points])
        case Circle() | Arc():
            return replace(item, centre=mv(item.centre))
        case Text():
            return replace(item, at=mv(item.at))
        case Marked():
            return replace(item, items=[translate(i, dx, dy) for i in item.items])
    raise TypeError(f"not a drawing primitive: {item!r}")


@dataclass(frozen=True)
class View:
    """One named drawing (e.g. side elevation) in its own model coordinates."""

    name: str
    items: list

    def bbox(self) -> tuple[float, float, float, float]:
        return bbox(self.items)
