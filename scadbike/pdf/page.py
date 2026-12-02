# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Deterministic page layout (FR-17, FR-20, FR-21).

A 1:1 page, in mm with y up and the origin at the bottom-left corner:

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
5 mm stay empty so the lowest drawing item never touches the frame. Its last row, under the
info and scale sections, holds a design warning, "Warning: <message>" (FR-5); the scale
section widens when the line needs the room. That is the block's one free row, so more
than one warning is an error.

Page 1, the overview (FR-17), is always landscape A4 instead: the side view drawn at
1:N, its text 3 mm on the paper, centred above the title block band. In the title block a
100 mm scale bar drawn at 1:N takes the place of the 1:1 ruler, and the heading "Overview
- not to scale (1:N)" the place of the print note; all its text is 3 mm, and a design
name too long for it is shortened with "…".
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

from scadbike.drawing.primitives import (
    ELLIPSIS,
    TEXT_SIZE,
    Line,
    Marked,
    Polyline,
    Text,
    View,
    scale,
    text_width,
    translate,
)
from scadbike.model import warning_line

MARGIN = 15.0  # mm, all sides
TITLE_HEIGHT = 50.0  # mm
VIEW_GAP = 15.0  # mm between views
MAX_SIDE = 5000.0  # mm

NOTE = "Print at 100 % / actual size"
RULER_TAG = "ScaleRuler"
RULER_LENGTH = 100.0  # mm

# Page 1, the overview (FR-17).
A4_LANDSCAPE = (297.0, 210.0)  # mm
OVERVIEW_TEXT = 3.0  # mm on the paper, every text on the page
SCALE_BAR_TAG = "ScaleBar"
MAX_OVERVIEW_SCALE = 100  # the 1:N search stops here; a drawing that never fits is an error

# Title block internals (mm).
_CLEARANCE = 5.0  # top strip of the 50 mm band kept empty, so content never touches
_PAD = 5.0  # inside the frame
_SECTION_GAP = 10.0  # between info, ruler and numbers sections
_ROW = 6.0  # baseline pitch
_ROWS_PER_COLUMN = 6
_COLUMN_GAP = 8.0
_LABEL_GAP = 3.0  # between a number's label and its value
_WARNING_ROW = _ROWS_PER_COLUMN - 1  # the last row: free under the info and scale sections


class PageTooLarge(ValueError):
    """A page side would exceed MAX_SIDE (FR-21), or the overview fits no 1:N (FR-17)."""


@dataclass(frozen=True)
class TitleBlock:
    design_name: str
    date: str
    layout: str
    version: str
    numbers: dict[str, float]
    warnings: tuple[str, ...] = ()  # design warning messages (FR-5)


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


def _warning_lines(title: TitleBlock) -> list[str]:
    """The block's warning lines; ValueError if there are more than its one free row."""
    if len(title.warnings) > 1:
        raise ValueError(f"the title block has room for one warning line, not "
                         f"{len(title.warnings)}")
    return [warning_line(m) for m in title.warnings]


def _number_columns(numbers: dict[str, float]) -> list[list[tuple[str, str]]]:
    rows = [(k, f"{v:.1f}") for k, v in numbers.items()]
    return [rows[i : i + _ROWS_PER_COLUMN] for i in range(0, len(rows), _ROWS_PER_COLUMN)]


def _column_width(column: list[tuple[str, str]], size: float) -> float:
    label = max(text_width(k, size) for k, _ in column)
    value = max(text_width(v, size) for _, v in column)
    return label + _LABEL_GAP + value


def scale_bar_label(n: int) -> str:
    """The overview's scale bar label (FR-17)."""
    return f"100 mm at 1:{n}"


def overview_heading(n: int) -> str:
    """What the overview says about its scale (FR-17)."""
    return f"Overview - not to scale (1:{n})"


def _scale_width(bar: int | None, size: float) -> float:
    """Width of the title block's scale section: the 1:1 ruler and its note, or the scale
    bar at 1:`bar`, its label and the overview's heading."""
    if bar is None:
        # The "100 mm" label is centred on the ruler's end, so half of it overhangs.
        return max(RULER_LENGTH + text_width("100 mm", size) / 2, text_width(NOTE, size))
    return max(RULER_LENGTH / bar, text_width(scale_bar_label(bar), size),
               text_width(overview_heading(bar), size))


def _title_sections(title: TitleBlock, bar: int | None,
                    size: float) -> tuple[float, float, list[float]]:
    """Widths of the info, scale and numbers sections. The warning row runs under the info
    and scale sections; the scale section widens if the line needs more room."""
    info = max(text_width(s, size) for s in _info_lines(title))
    scale_w = _scale_width(bar, size)
    for line in _warning_lines(title):
        scale_w = max(scale_w, text_width(line, size) - info - _SECTION_GAP)
    columns = [_column_width(c, size) for c in _number_columns(title.numbers)]
    return info, scale_w, columns


def title_min_width(title: TitleBlock, bar: int | None = None,
                    size: float = TEXT_SIZE) -> float:
    """Narrowest title block that holds its content without overlap (arguments as for
    title_block_items)."""
    info, scale_w, columns = _title_sections(title, bar, size)
    numbers = sum(columns) + _COLUMN_GAP * max(0, len(columns) - 1)
    return 2 * _PAD + info + _SECTION_GAP + scale_w + (_SECTION_GAP + numbers if columns else 0)


def _bar(x: float, y: float, length: float) -> list:
    """A bar `length` long with 11 ticks, 4 mm at its ends and 2 mm between; the bar first."""
    items = [Line((x, y), (x + length, y), "outline")]
    for i in range(11):
        tick = 4.0 if i in (0, 10) else 2.0
        at = x + length * i / 10
        items.append(Line((at, y), (at, y + tick), "outline"))
    return items


def _ruler(x: float, y: float, size: float) -> Marked:
    """100 mm scale-check ruler with 10 mm ticks; its first item is the ruler line."""
    items = _bar(x, y, RULER_LENGTH)
    items.append(Text((x, y - 5), "0", size=size, anchor="middle"))
    items.append(Text((x + RULER_LENGTH, y - 5), "100 mm", size=size, anchor="middle"))
    return Marked(RULER_TAG, items)


def _scale_bar(x: float, y: float, n: int, size: float) -> Marked:
    """The ruler drawn at 1:n and labelled "100 mm at 1:n" (FR-17); its first item is the
    bar."""
    items = _bar(x, y, RULER_LENGTH / n)
    items.append(Text((x, y - 5), scale_bar_label(n), size=size))
    return Marked(SCALE_BAR_TAG, items)


def title_block_items(title: TitleBlock, x0: float, y0: float, width: float,
                      bar: int | None = None, size: float = TEXT_SIZE) -> list:
    """Frame, info, scale section, numbers and warning line for a title block at (x0, y0),
    its text `size` mm. The scale section is the 1:1 ruler and print note (FR-20), or,
    given `bar`, the scale bar at 1:`bar` and the overview's heading in the note's place
    (FR-17). The warning line (FR-5) is the last row, under the info and scale sections."""
    top = y0 + TITLE_HEIGHT - _CLEARANCE  # frame top
    corners = [(x0, y0), (x0 + width, y0), (x0 + width, top), (x0, top)]
    items: list = [Polyline(corners, "outline", closed=True)]
    first = top - _PAD - size  # first baseline: one text height below the padding

    x = x0 + _PAD
    for i, line in enumerate(_info_lines(title)):
        items.append(Text((x, first - i * _ROW), line, size=size))
    info, scale_w, columns = _title_sections(title, bar, size)
    for line in _warning_lines(title):
        items.append(Text((x, first - _WARNING_ROW * _ROW), line, size=size))

    x += info + _SECTION_GAP
    if bar is None:
        items.append(_ruler(x, first - 8.0, size))
        items.append(Text((x, first - 4 * _ROW), NOTE, size=size))
    else:
        items.append(_scale_bar(x, first - 8.0, bar, size))
        items.append(Text((x, first - 4 * _ROW), overview_heading(bar), size=size))

    x += scale_w + _SECTION_GAP
    for column, col_width in zip(_number_columns(title.numbers), columns):
        for i, (label, value) in enumerate(column):
            y = first - i * _ROW
            items.append(Text((x, y), label, size=size))
            items.append(Text((x + col_width, y), value, size=size, anchor="end"))
        x += col_width + _COLUMN_GAP
    return items


# --- 1:1 page --------------------------------------------------------------------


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


# --- page 1, the overview (FR-17) ------------------------------------------------


def overview_view(view_at: Callable[[float], View], n: int) -> View:
    """The drawing at 1:n. `view_at(size)` lays the drawing out for text `size` mm tall
    in its own units; laid out for OVERVIEW_TEXT x n and scaled by 1/n, its text is
    OVERVIEW_TEXT tall on the paper and its labels are placed for that size."""
    view = view_at(OVERVIEW_TEXT * n)
    return View(view.name, [scale(i, 1 / n) for i in view.items])


def shortened_title(title: TitleBlock, bar: int, size: float, width: float) -> TitleBlock:
    """The title block with its design name cut, and ended with "…", just enough for the
    block (scale bar at 1:`bar`, text `size`) to fit `width` (FR-17); unchanged if it
    fits. PageTooLarge if even a name of "…" alone does not fit."""
    if title_min_width(title, bar, size) <= width:
        return title
    name = title.design_name
    for end in range(len(name) - 1, -1, -1):
        shorter = replace(title, design_name=name[:end].rstrip() + ELLIPSIS)
        if title_min_width(shorter, bar, size) <= width:
            return shorter
    raise PageTooLarge(f"the overview's title block does not fit an A4 page "
                       f"({title_min_width(replace(title, design_name=ELLIPSIS), bar, size):.0f}"
                       f" mm wide; the page has {width:g} mm)")


def overview_page(view_at: Callable[[float], View], title: TitleBlock) -> Page:
    """Page 1 (FR-17), always landscape A4: the drawing at 1:N, N the smallest whole number
    at which it fits inside the margins and above the title block band, centred there.
    The title block has the scale bar at 1:N and the heading "Overview - not to scale
    (1:N)"; all text is OVERVIEW_TEXT. A design name too long for the title block is
    shortened with "…" (shortened_title), on this page only.

    PageTooLarge if the drawing fits at no N up to MAX_OVERVIEW_SCALE, or the title block
    does not fit even with the name shortened."""
    width, height = A4_LANDSCAPE
    area_w, area_h = width - 2 * MARGIN, height - 2 * MARGIN - TITLE_HEIGHT
    for n in range(1, MAX_OVERVIEW_SCALE + 1):
        view = overview_view(view_at, n)
        xmin, ymin, xmax, ymax = view.bbox()
        if xmax - xmin <= area_w and ymax - ymin <= area_h:
            break
    else:
        raise PageTooLarge(f"the overview does not fit an A4 page even at "
                           f"1:{MAX_OVERVIEW_SCALE}")

    shown = shortened_title(title, n, OVERVIEW_TEXT, area_w)
    items = title_block_items(shown, MARGIN, MARGIN, area_w, n, OVERVIEW_TEXT)
    dx = MARGIN + (area_w - (xmax - xmin)) / 2 - xmin
    dy = MARGIN + TITLE_HEIGHT + (area_h - (ymax - ymin)) / 2 - ymin
    items += [translate(i, dx, dy) for i in view.items]
    return Page(width, height, items)
