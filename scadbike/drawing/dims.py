"""Dimensions, angle marks and axle marks for the layout sheets (FR-18, FR-19, FR-21).

All in mm, y up, built from the primitives. Text is always horizontal; a label is placed
so that its whole box lies beyond the dimension line, on the dimension's side.
"""

import math

from scadbike.drawing.primitives import TEXT_SIZE, Arc, Circle, Line, Point, Text, text_width

EXT_GAP = 1.5  # extension line starts this far from the feature
EXT_OVERSHOOT = 2.0  # and ends this far past the dimension line
TICK = 3.0  # oblique (45 degree) tick across each end of a dimension line
# Dimension line or arc to the nearest edge of its label. Larger than EXT_OVERSHOOT, so a
# dimension's own extension lines never reach its label, however short the dimension.
LABEL_GAP = 3.0
AXLE_RADIUS = 3.0
AXLE_CROSS = 10.0


def _unit(dx: float, dy: float) -> Point:
    length = math.hypot(dx, dy)
    if length == 0:
        raise ValueError("a dimension needs a non-zero direction")
    return dx / length, dy / length


def _add(p: Point, d: Point, k: float = 1.0) -> Point:
    return p[0] + k * d[0], p[1] + k * d[1]


def label_at(point: Point, direction: Point, text: str, gap: float = LABEL_GAP) -> Text:
    """Text whose box lies wholly `gap` beyond `point` in the unit `direction`.

    The box (primitives.item_points) is w wide and 1.25 x size high; its extent along
    the direction is |dx| w/2 + |dy| h/2 from its centre.
    """
    w, h = text_width(text), 1.25 * TEXT_SIZE
    dx, dy = direction
    reach = gap + abs(dx) * w / 2 + abs(dy) * h / 2
    cx, cy = _add(point, direction, reach)
    # Box centre is 0.375 x size above the baseline (box: -0.25 .. +1.0 x size).
    return Text((cx, cy - 0.375 * TEXT_SIZE), text, anchor="middle")


def linear_dim(a: Point, b: Point, offset: float, label: str,
               direction: Point | None = None) -> list:
    """Dimension from a to b: extension lines, dimension line, tick ends, label.

    Without `direction` the dimension is aligned with a->b. With it (e.g. (1, 0) for a
    horizontal dimension) it measures along that direction. The dimension line lies
    `offset` from a along the left normal of the direction (negative: right side);
    the label goes on the same side as the offset (left side for offset 0).
    """
    u = _unit(*direction) if direction is not None else _unit(b[0] - a[0], b[1] - a[1])
    n = (-u[1], u[0])
    level = a[0] * n[0] + a[1] * n[1] + offset  # dimension line: n . p == level
    side = 1.0 if offset >= 0 else -1.0

    items: list = []
    ends = []
    for p in (a, b):
        s = level - (p[0] * n[0] + p[1] * n[1])  # signed distance p -> dimension line
        end = _add(p, n, s)
        ends.append(end)
        if abs(s) > EXT_GAP:
            sign = 1.0 if s > 0 else -1.0
            items.append(Line(_add(p, n, sign * EXT_GAP), _add(end, n, sign * EXT_OVERSHOOT),
                              "dim"))
    A, B = ends
    items.append(Line(A, B, "dim"))
    t = ((u[0] + n[0]) / math.sqrt(2), (u[1] + n[1]) / math.sqrt(2))
    for end in ends:
        items.append(Line(_add(end, t, -TICK / 2), _add(end, t, TICK / 2), "dim"))
    mid = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
    items.append(label_at(mid, (side * n[0], side * n[1]), label))
    return items


def angle_dim(vertex: Point, from_deg: float, to_deg: float, radius: float,
              label: str) -> list:
    """Arc of `radius` at `vertex`, counter-clockwise from from_deg to to_deg, with its
    label outside the arc at the mid angle. The rays themselves are drawn by the caller."""
    mid = math.radians((from_deg + to_deg) / 2)
    d = (math.cos(mid), math.sin(mid))
    return [Arc(vertex, radius, from_deg, to_deg, "dim"),
            label_at(_add(vertex, d, radius), d, label)]


def axle_mark(centre: Point) -> list:
    """Axle position: a 3 mm radius circle and a 10 mm cross centred on the axle."""
    h = AXLE_CROSS / 2
    x, y = centre
    return [Circle(centre, AXLE_RADIUS, "dim"),
            Line((x - h, y), (x + h, y), "dim"),
            Line((x, y - h), (x, y + h), "dim")]
