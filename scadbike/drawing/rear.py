# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Rear triangle of a solved frame (FR-19, FR-22): page 3 of the layout sheet.

Three views, all at 1:1:

- plan: top-down, model (x, y) -> drawing (x, y), so the rider's left is up and the front
  is to the right. Both chainstays and both seat stays as centre lines and outlines (a
  straight stay projects to a band of its OD), the BB shell as a width x OD rectangle with
  the chainstay outlines ending on its rear face, a dropout plate on each side (FR-11,
  scadbike.dropouts: 40 mm long in x, centred on the axle, inner face at y = +-rear_old/2,
  dropout_thickness thick outward), an axle mark, and the dimensions O.L.D. (between the
  plates' inner faces), the chainstay and seat stay spacings at the dropouts (stacked
  behind the dropouts, STACK_STEP apart, smallest span innermost), the chainstay spacing
  at the BB (in front of the shell) and the seat stay spacing at the top (next to the seat
  stay junction). Labelled "O.L.D. <value>mm" and "<value>mm" (FR-18).
- chainstay_true / seat_stay_true: the left stay in its own plane, the vertical plane
  that contains the stay (and so the vertical through its rear end). Drawing coordinates:
  x = horizontal distance from the stay's rear (dropout) end, measured along the stay's
  top-down direction; y = model z. The drawn length is therefore the true 3D length and
  the drawn slope the stay's angle to horizontal. Each view has the centre line, both
  outline edges, an axle mark at the dropout end, the length dimension "<L>mm" and the
  angle to horizontal "<A>°", measured at the dropout end from a horizontal ray pointing
  forward.

Every group is a marked-content sequence (Centre*, Outline*, Axle*, Dim*), as on page 2.
In each view, dimension and extension lines are broken where they would pass behind
another dimension's label (FR-18, dims.break_dim_lines).
"""

import math

from scadbike.drawing.dims import (
    axle_mark,
    break_dim_lines,
    deg_label,
    label_at,
    linear_dim,
    mm_label,
)
from scadbike.drawing.primitives import Arc, Line, Marked, Point, Polyline, View, bbox
from scadbike.drawing.side import _Body, _outline
from scadbike.dropouts import PLATE_LENGTH, plate_mid
from scadbike.model import Frame

DIM_GAP = 15.0  # first dimension line this far from the feature it measures
# Stacked parallel dimension lines this far apart (FR-18): their labels, enlarged on
# screen at Fit (FR-28), still clear each other.
STACK_STEP = 20.0
CLEAR = 3.0  # a dimension kept this far from the BB shell zone
TRUE_OFFSET = 12.0  # length dimension this far beyond the stay's outline
ANGLE_RADIUS = 120.0


def _xy(p) -> Point:
    return (p[0], p[1])


def _rect(cx: float, cy: float, w: float, h: float) -> Polyline:
    return Polyline([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2),
                     (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)], "outline", closed=True)


def _across(x_feature: float, x_line: float, span: float, label: str) -> list:
    """Dimension of `span` across y (symmetric about y = 0), its line at x_line."""
    a, b = (x_feature, -span / 2), (x_feature, span / 2)
    return linear_dim(a, b, x_feature - x_line, label, direction=(0, 1))


def rear_views(frame: Frame, *, rear_old: float, dropout_thickness: float,
               bb_shell_od: float, bb_shell_width: float) -> list[View]:
    """[plan, chainstay_true, seat_stay_true] for `frame` (FR-19).

    The Frame carries no O.L.D., dropout or BB shell sizes; make_pdf passes them from
    the design's values.
    """
    return [_plan(frame, rear_old, dropout_thickness, bb_shell_od, bb_shell_width),
            _true_view(frame, "chainstay_l", "Chainstay"),
            _true_view(frame, "seat_stay_l", "SeatStay")]


def _plan(frame: Frame, rear_old: float, thickness: float, shell_od: float,
          shell_width: float) -> View:
    n = frame.nodes
    tubes = {t.name: t for t in frame.tubes}
    bb = _xy(n["bb"])
    # The shell as a "tube" along y: its two edges are the rectangle's rear and front faces.
    shell = _Body((bb[0], bb[1] - shell_width / 2), (bb[0], bb[1] + shell_width / 2),
                  shell_od / 2)

    items: list = []
    for name, tag in (("chainstay", "Chainstay"), ("seat_stay", "SeatStay")):
        for side in "lr":
            t = tubes[f"{name}_{side}"]
            body = _Body(_xy(n[t.start]), _xy(n[t.end]), t.od / 2)
            suffix = side.upper()
            items.append(Marked(f"Centre{tag}{suffix}", [Line(body.a, body.b, "centre")]))
            start = shell if name == "chainstay" else None
            items.append(Marked(f"Outline{tag}{suffix}", _outline(body, start=start)))
    items.append(Marked("OutlineBbShell", [_rect(bb[0], bb[1], shell_od, shell_width)]))
    axle = _xy(n["rear_axle"])
    plate_y = plate_mid(rear_old, thickness)
    for side, sign in (("L", 1), ("R", -1)):
        items.append(Marked(f"OutlineDropout{side}",
                            [_rect(axle[0], sign * plate_y, PLATE_LENGTH, thickness)]))
    items.append(Marked("AxleRear", axle_mark(axle)))

    # Behind the dropouts, stacked outwards from the smallest span.
    spans = sorted([(rear_old, "Old", "O.L.D. "),
                    (n["cs_dropout_l"][1] - n["cs_dropout_r"][1], "CsDropout", ""),
                    (n["ss_dropout_l"][1] - n["ss_dropout_r"][1], "SsDropout", "")])
    x_feature = axle[0] - PLATE_LENGTH / 2
    x_line = x_feature - DIM_GAP
    for span, tag, prefix in spans:
        items.append(Marked("Dim" + tag,
                            _across(x_feature, x_line, span, prefix + mm_label(span))))
        x_line -= STACK_STEP

    # In front of the shell.
    front = bb[0] + shell_od / 2
    cs_bb = n["cs_bb_l"][1] - n["cs_bb_r"][1]
    dim_cs_bb = Marked("DimCsBb", _across(front, front + DIM_GAP, cs_bb, mm_label(cs_bb)))
    items.append(dim_cs_bb)
    items.append(Marked("DimSsTop", _ss_top(n, (bb[0] - shell_od / 2, bbox([dim_cs_bb])[2]))))
    return View("plan", break_dim_lines(items))


def _ss_top(n: dict, zone: tuple[float, float]) -> list:
    """The seat stay spacing at the top, next to the seat stay junction: in front of it if
    the whole dimension stays clear of the BB shell zone (shell rear face to the far end of
    the dimension in front of the shell), else behind it, else in front of the zone."""
    x_top = n["ss_top_l"][0]
    span = n["ss_top_l"][1] - n["ss_top_r"][1]
    label = mm_label(span)
    for x_line in (x_top + DIM_GAP, x_top - DIM_GAP):
        dim = _across(x_top, x_line, span, label)
        lo, _, hi, _ = bbox(dim)
        if hi + CLEAR <= zone[0] or lo - CLEAR >= zone[1]:
            return dim
    return _across(x_top, zone[1] + DIM_GAP, span, label)


def _true_view(frame: Frame, tube: str, tag: str) -> View:
    n = frame.nodes
    t = next(t for t in frame.tubes if t.name == tube)
    other3, rear3 = n[t.start], n[t.end]  # stays run from the front end to the dropout
    horizontal = math.hypot(other3[0] - rear3[0], other3[1] - rear3[1])
    rear, other = (0.0, rear3[2]), (horizontal, other3[2])
    body = _Body(rear, other, t.od / 2)
    length = body.length

    # The angle to horizontal is drawn at the dropout end: a horizontal ray forward and an
    # arc to the stay. The length dimension goes on the stay's other side, and the angle
    # label on the ray's side away from the stay (above it for a falling or flat stay).
    rises = other[1] > rear[1]
    angle = math.degrees(math.atan2(abs(other[1] - rear[1]), horizontal))
    side = 1.0 if rises else -1.0  # length dimension: left of rear->other if rising
    items: list = [Marked(f"Centre{tag}True", [Line(rear, other, "centre")]),
                   Marked(f"Outline{tag}True", _outline(body)),
                   Marked(f"Axle{tag}True", axle_mark(rear)),
                   Marked(f"Dim{tag}True",
                          linear_dim(rear, other, side * (t.od / 2 + TRUE_OFFSET),
                                     mm_label(length)))]

    angle_items: list = []
    if angle > 1e-6:
        start, end = (0.0, angle) if rises else (-angle, 0.0)
        angle_items += [Line(rear, (rear[0] + ANGLE_RADIUS + 5, rear[1]), "dim"),
                        Arc(rear, ANGLE_RADIUS, start, end, "dim")]
    if rises:
        at, away = (ANGLE_RADIUS, rear[1]), (0, -1)
    else:  # clear of the stay's upper edge, which is on the ray when the stay is flat
        at, away = (ANGLE_RADIUS, rear[1] + t.od / 2), (0, 1)
    angle_items.append(label_at(at, away, deg_label(angle)))
    items.append(Marked(f"Dim{tag}Angle", angle_items))
    return View(f"{tube.removesuffix('_l')}_true", break_dim_lines(items))

