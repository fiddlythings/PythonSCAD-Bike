"""Deterministic page layout (FR-20, FR-21).

Page, in mm with y up and the origin at the bottom-left corner:

    +--------------------------------------------------+
    |                 15 mm margin                     |
    |  [view 1] 15 mm [view 2] ...   (bottom-aligned)  |
    |                                                  |  <- content starts here
    |  5 mm clear strip                                |
    |  [title block frame, 45 mm, full width]          |
    |                 15 mm margin                     |
    +--------------------------------------------------+

Width  = max(views + gaps, title block's own minimum) + 2 x margin, rounded up.
Height = tallest view + 2 x margin + title block, rounded up.

The title block is a 50 mm band (FR-21); its frame fills the lower 45 mm and the top
5 mm stay empty so the lowest drawing item never touches the frame.
"""

import math
from dataclasses import dataclass

from scadbike.drawing.primitives import (
    Line,
    Marked,
    Polyline,
    Text,
    View,
    text_width,
    translate,
)

MARGIN = 15.0  # mm, all sides
TITLE_HEIGHT = 50.0  # mm
VIEW_GAP = 15.0  # mm between views
MAX_SIDE = 5000.0  # mm

NOTE = "Print at 100 % / actual size"
RULER_TAG = "ScaleRuler"
RULER_LENGTH = 100.0  # mm

# Title block internals (mm).
_CLEARANCE = 5.0  # top strip of the 50 mm band kept empty, so content never touches
_PAD = 5.0  # inside the frame
_SECTION_GAP = 10.0  # between info, ruler and numbers sections
_ROW = 6.0  # baseline pitch
_ROWS_PER_COLUMN = 6
_COLUMN_GAP = 8.0
_LABEL_GAP = 3.0  # between a number's label and its value


class PageTooLarge(ValueError):
    """A page side would exceed MAX_SIDE (FR-21)."""


@dataclass(frozen=True)
class TitleBlock:
    design_name: str
    date: str
    layout: str
    version: str
    numbers: dict[str, float]


@dataclass(frozen=True)
class Page:
    width_mm: float
    height_mm: float
    items: list


def _round_up(mm: float) -> int:
    """Whole mm, ignoring float noise far below drawing precision."""
    return math.ceil(round(mm, 6))


# --- title block -----------------------------------------------------------------


def _info_lines(title: TitleBlock) -> list[str]:
    return [
        title.design_name,
        f"Date: {title.date}",
        f"Layout: {title.layout}",
        f"Version: {title.version}",
    ]


def _number_columns(numbers: dict[str, float]) -> list[list[tuple[str, str]]]:
    rows = [(k, f"{v:.1f}") for k, v in numbers.items()]
    return [rows[i : i + _ROWS_PER_COLUMN] for i in range(0, len(rows), _ROWS_PER_COLUMN)]


def _column_width(column: list[tuple[str, str]]) -> float:
    label = max(text_width(k) for k, _ in column)
    value = max(text_width(v) for _, v in column)
    return label + _LABEL_GAP + value


def _ruler_width() -> float:
    # The "100 mm" label is centred on the ruler's end, so half of it overhangs.
    return max(RULER_LENGTH + text_width("100 mm") / 2, text_width(NOTE))


def _title_sections(title: TitleBlock) -> tuple[float, float, list[float]]:
    info = max(text_width(s) for s in _info_lines(title))
    columns = [_column_width(c) for c in _number_columns(title.numbers)]
    return info, _ruler_width(), columns


def title_min_width(title: TitleBlock) -> float:
    """Narrowest title block that holds its content without overlap."""
    info, ruler, columns = _title_sections(title)
    numbers = sum(columns) + _COLUMN_GAP * max(0, len(columns) - 1)
    return 2 * _PAD + info + _SECTION_GAP + ruler + (_SECTION_GAP + numbers if columns else 0)


def _ruler(x: float, y: float) -> Marked:
    """100 mm scale-check ruler with 10 mm ticks; its first item is the ruler line."""
    items = [Line((x, y), (x + RULER_LENGTH, y), "outline")]
    for i in range(11):
        tick = 4.0 if i in (0, 10) else 2.0
        items.append(Line((x + 10 * i, y), (x + 10 * i, y + tick), "outline"))
    items.append(Text((x, y - 5), "0", anchor="middle"))
    items.append(Text((x + RULER_LENGTH, y - 5), "100 mm", anchor="middle"))
    return Marked(RULER_TAG, items)


def title_block_items(title: TitleBlock, x0: float, y0: float, width: float) -> list:
    """Frame, info, ruler, note and numbers for a title block at (x0, y0)."""
    top = y0 + TITLE_HEIGHT - _CLEARANCE  # frame top
    corners = [(x0, y0), (x0 + width, y0), (x0 + width, top), (x0, top)]
    items: list = [Polyline(corners, "outline", closed=True)]
    first = top - _PAD - 3.5  # first baseline: one text height below the padding

    x = x0 + _PAD
    for i, line in enumerate(_info_lines(title)):
        items.append(Text((x, first - i * _ROW), line))
    info, ruler, columns = _title_sections(title)

    x += info + _SECTION_GAP
    items.append(_ruler(x, first - 8.0))
    items.append(Text((x, first - 4 * _ROW), NOTE))

    x += ruler + _SECTION_GAP
    for column, col_width in zip(_number_columns(title.numbers), columns):
        for i, (label, value) in enumerate(column):
            y = first - i * _ROW
            items.append(Text((x, y), label))
            items.append(Text((x + col_width, y), value, anchor="end"))
        x += col_width + _COLUMN_GAP
    return items


# --- page ------------------------------------------------------------------------


def layout_page(views: list[View], title: TitleBlock) -> Page:
    """Place views left to right above the title block; size the page (FR-21)."""
    if not views:
        raise ValueError("a page needs at least one view")
    boxes = [v.bbox() for v in views]
    content_w = sum(b[2] - b[0] for b in boxes) + VIEW_GAP * (len(views) - 1)
    content_h = max(b[3] - b[1] for b in boxes)

    width = _round_up(max(content_w, title_min_width(title)) + 2 * MARGIN)
    height = _round_up(content_h + 2 * MARGIN + TITLE_HEIGHT)
    if width > MAX_SIDE or height > MAX_SIDE:
        raise PageTooLarge(
            f"page would be {width} x {height} mm; the limit is {MAX_SIDE:g} mm per side"
        )

    items = title_block_items(title, MARGIN, MARGIN, width - 2 * MARGIN)
    x = MARGIN
    base = MARGIN + TITLE_HEIGHT
    for view, (xmin, ymin, xmax, _) in zip(views, boxes):
        items += [translate(i, x - xmin, base - ymin) for i in view.items]
        x += xmax - xmin + VIEW_GAP
    return Page(width, height, items)
