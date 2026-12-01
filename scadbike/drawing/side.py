"""Side elevation of a solved frame (FR-18, FR-22): page 1 of the layout sheet.

Model (x, z) maps to drawing (x, y); y (left/right) is dropped. Drawn, all at 1:1:
- centre lines (style centre) of the four main tubes, one chainstay, one seat stay and
  one fork blade in projection (left and right coincide), and the steering axis from the
  rake foot point up through the head tube to the steerer top;
- outlines (style outline): each tube's two edges at +-OD/2, trimmed where it meets the
  tube or BB shell it joins; head tube, seat tube top and steerer top capped; the BB shell
  as a circle of its OD; stays and blades run to the axle (dropouts are not drawn);
- axle marks at both axles; no wheels (FR-4);
- the FR-18 dimensions and angles, labelled with values measured from the solved frame.

Every group is a marked-content sequence: Centre<Tube>, Outline<Tube>, SteeringAxis,
Axle<Name>, Dim<Name>, so the PDF can be checked item by item.
"""

import math

from scadbike.drawing.dims import angle_dim, axle_mark, linear_dim
from scadbike.drawing.primitives import (
    Circle,
    Line,
    Marked,
    Point,
    Polyline,
    View,
    bbox,
    item_points,
)
from scadbike.model import Frame

# Dimension placement, mm from the feature (chosen by visual check of the drawn page).
TT_CLEAR = 15.0  # above the top tube, clear of the seat tube top and steerer top
ST_OFFSET = 45.0  # behind the seat tube
HT_OFFSET = 45.0  # in front of the head tube
FORK_OFFSET = 70.0  # in front of the fork blade (clear of the HT dimension's end)
RAKE_OFFSET = 20.0  # below the axle, along the steering axis
CS_OFFSET = 40.0  # below the chainstay
BB_DROP_BEHIND = 40.0  # behind the rear axle
STA_RADIUS = 120.0
HTA_RADIUS = 50.0
OUTER_GAP = 30.0  # stack, reach and wheelbase: this far outside everything else

# Which tube the seat stays end on, per layout (PRD 5.4).
STAY_TOP_ON = {"diamond": "seat_tube", "hellenic": "top_tube"}


def _xz(node) -> Point:
    return (node[0], node[2])


def _tag(name: str) -> str:
    """top_tube -> TopTube; chainstay_l -> Chainstay (side drawing shows one of a pair)."""
    base = name.removesuffix("_l")
    return "".join(w.capitalize() for w in base.split("_"))


class _Body:
    """A tube in the side view: centre line a->b and radius r."""

    def __init__(self, a: Point, b: Point, r: float):
        self.a, self.b, self.r = a, b, r
        self.length = math.dist(a, b)
        if self.length == 0:
            raise ValueError("a drawn tube needs non-zero length")
        self.u = ((b[0] - a[0]) / self.length, (b[1] - a[1]) / self.length)
        self.n = (-self.u[1], self.u[0])

    def edge(self, side: int) -> tuple[Point, Point]:
        off = side * self.r
        return ((self.a[0] + off * self.n[0], self.a[1] + off * self.n[1]),
                (self.b[0] + off * self.n[0], self.b[1] + off * self.n[1]))

    def side_of(self, p: Point) -> int:
        """+1 if p is left of the centre line, else -1."""
        return 1 if (p[0] - self.a[0]) * self.n[0] + (p[1] - self.a[1]) * self.n[1] > 0 else -1


def _t_on_body_edge(p0: Point, u: Point, receiver: _Body, toward: Point) -> float | None:
    """Parameter t on p0 + t u where it meets the receiver's edge facing `toward`."""
    side = receiver.side_of(toward)
    q, _ = receiver.edge(side)
    denom = u[0] * receiver.n[0] + u[1] * receiver.n[1]
    if abs(denom) < 1e-9:
        return None
    return ((q[0] - p0[0]) * receiver.n[0] + (q[1] - p0[1]) * receiver.n[1]) / denom


def _t_leaving_circle(p0: Point, u: Point, centre: Point, r: float) -> float | None:
    """Largest t where p0 + t u crosses the circle (leaving it)."""
    w = (centre[0] - p0[0], centre[1] - p0[1])
    along = w[0] * u[0] + w[1] * u[1]
    perp2 = w[0] ** 2 + w[1] ** 2 - along ** 2
    if perp2 >= r * r:
        return None
    return along + math.sqrt(r * r - perp2)


def _trim(body: _Body, side: int, start, end) -> tuple[Point, Point]:
    """One edge of `body`, trimmed at the start/end receivers (None, _Body or circle)."""
    p0, p1 = body.edge(side)
    u, length = body.u, body.length
    t0, t1 = 0.0, length

    def hit(receiver, toward):
        if receiver is None:
            return None
        if isinstance(receiver, _Body):
            return _t_on_body_edge(p0, u, receiver, toward)
        centre, r = receiver
        return _t_leaving_circle(p0, u, centre, r)

    t = hit(start, body.b)
    if t is not None and 0 <= t < length:
        t0 = t
    if isinstance(end, _Body):
        t = hit(end, body.a)
        if t is not None and t0 < t <= length:
            t1 = t
    return ((p0[0] + t0 * u[0], p0[1] + t0 * u[1]), (p0[0] + t1 * u[0], p0[1] + t1 * u[1]))


def _outline(body: _Body, start=None, end=None, caps: tuple[bool, bool] = (False, False)):
    """Both edges (trimmed) and the requested square end caps."""
    left = _trim(body, 1, start, end)
    right = _trim(body, -1, start, end)
    items = [Line(*left, "outline"), Line(*right, "outline")]
    if caps[0]:
        items.append(Line(left[0], right[0], "outline"))
    if caps[1]:
        items.append(Line(left[1], right[1], "outline"))
    return items


def _deg_from_back(p_from: Point, p_to: Point) -> float:
    """Angle above horizontal of the line p_from -> p_to that rises to the rear."""
    return math.degrees(math.atan2(p_to[1] - p_from[1], -(p_to[0] - p_from[0])))


def side_view(frame: Frame, bb_shell_od: float | None = None) -> View:
    """The side elevation of `frame`: geometry, axle marks and FR-18 dimensions.

    The Frame carries no BB shell; given `bb_shell_od`, the shell is drawn as a circle and
    the seat tube, down tube and chainstay outlines end on it, else they run to the BB.
    """
    n = {k: _xz(v) for k, v in frame.nodes.items()}
    tubes = {t.name: t for t in frame.tubes}
    num = frame.numbers

    def body(name: str) -> _Body:
        t = tubes[name]
        return _Body(n[t.start], n[t.end], t.od / 2)

    tt, dt, st, ht = (body(t) for t in ("top_tube", "down_tube", "seat_tube", "head_tube"))
    cs, ss, fb = (body(t) for t in ("chainstay_l", "seat_stay_l", "fork_blade_l"))
    if frame.layout not in STAY_TOP_ON:
        raise ValueError(f"no side drawing for layout {frame.layout!r}")
    stay_on = {"seat_tube": st, "top_tube": tt}[STAY_TOP_ON[frame.layout]]
    shell = (n["bb"], bb_shell_od / 2) if bb_shell_od else None

    items: list = []
    # Centre lines (FR-18, FR-22): full node-to-node lengths.
    for name, b in (("top_tube", tt), ("down_tube", dt), ("seat_tube", st), ("head_tube", ht),
                    ("chainstay_l", cs), ("seat_stay_l", ss), ("fork_blade_l", fb)):
        items.append(Marked("Centre" + _tag(name), [Line(b.a, b.b, "centre")]))

    # Steering axis: rake foot point -> crown race -> head tube bottom; head tube top ->
    # steerer top. The head tube's own centre line fills the gap (no overlapping dashes).
    axis_up = _unit_between(n["crown_race"], n["head_tube_top"])
    fwd = (axis_up[1], -axis_up[0])  # perpendicular, pointing forward
    fa = n["front_axle"]
    rake = (fa[0] - n["crown_race"][0]) * fwd[0] + (fa[1] - n["crown_race"][1]) * fwd[1]
    foot = (fa[0] - rake * fwd[0], fa[1] - rake * fwd[1])
    lower = [foot, n["crown_race"]] + ([n["head_tube_bottom"]]
                                       if n["head_tube_bottom"] != n["crown_race"] else [])
    axis = [Polyline(lower, "centre")]
    if n["steerer_top"] != n["head_tube_top"]:
        axis.append(Line(n["head_tube_top"], n["steerer_top"], "centre"))
    items.append(Marked("SteeringAxis", axis))

    # Outlines (FR-18): edges at +-OD/2, trimmed at the joint they butt against.
    items += [
        Marked("OutlineHeadTube", _outline(ht, caps=(True, True))),
        Marked("OutlineSeatTube", _outline(st, start=shell, caps=(False, True))),
        Marked("OutlineTopTube", _outline(tt, start=st, end=ht)),
        Marked("OutlineDownTube", _outline(dt, start=shell, end=ht)),
        Marked("OutlineChainstay", _outline(cs, start=shell)),
        Marked("OutlineSeatStay", _outline(ss, start=stay_on)),
        Marked("OutlineForkBlade", _outline(fb, caps=(True, False))),
    ]
    if shell:
        items.append(Marked("OutlineBbShell", [Circle(*shell, "outline")]))
    steerer = tubes["steerer"]
    if n["steerer_top"] != n["head_tube_top"]:
        visible = _Body(n["head_tube_top"], n["steerer_top"], steerer.od / 2)
        items.append(Marked("OutlineSteerer", _outline(visible, caps=(False, True))))

    items.append(Marked("AxleRear", axle_mark(n["rear_axle"])))
    items.append(Marked("AxleFront", axle_mark(fa)))

    items += _dimensions(items, n, num, foot, rake, fwd)
    return View("side", items)


def _unit_between(a: Point, b: Point) -> Point:
    d = math.dist(a, b)
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d)


def _dimensions(geometry: list, n: dict, num: dict, foot: Point, rake: float, fwd: Point) -> list:
    """FR-18 dimensions and angles. Local ones first; stack, reach and wheelbase then go
    outside the bounding box of everything drawn so far."""
    bb, ra, fa = n["bb"], n["rear_axle"], n["front_axle"]
    crown, top = n["crown_race"], n["head_tube_top"]
    sta = _deg_from_back(bb, n["seat_tube_top"])
    hta = _deg_from_back(crown, top)

    # The TT dimension goes above the top tube, clear of everything at its two ends.
    ends = [p for item in geometry if isinstance(item, Marked)
            and item.tag in ("OutlineSeatTube", "OutlineHeadTube", "OutlineSteerer")
            for p in item_points(item)]
    tt_dir = _unit_between(n["st_tt"], n["tt_ht"])
    tt_up = (-tt_dir[1], tt_dir[0])
    tt_offset = TT_CLEAR + max((p[0] - n["st_tt"][0]) * tt_up[0]
                               + (p[1] - n["st_tt"][1]) * tt_up[1] for p in ends)

    dims = {
        "TopTube": linear_dim(n["st_tt"], n["tt_ht"], tt_offset,
                              f"TT {num['tube_length:top_tube']:.1f}"),
        "SeatTube": linear_dim(bb, n["seat_tube_top"], ST_OFFSET,
                               f"ST {num['tube_length:seat_tube']:.1f}"),
        "HeadTube": linear_dim(n["head_tube_bottom"], top, -HT_OFFSET,
                               f"HT {num['tube_length:head_tube']:.1f}"),
        "Fork": linear_dim(fa, crown, -FORK_OFFSET, f"Fork {math.dist(fa, crown):.1f}"),
        "Rake": linear_dim(foot, fa, -RAKE_OFFSET, f"Rake {rake:.1f}", direction=fwd),
        "Chainstay": linear_dim(ra, bb, -CS_OFFSET, f"CS {math.dist(ra, bb):.1f}"),
        "BbDrop": linear_dim(bb, ra, bb[0] - ra[0] + BB_DROP_BEHIND,
                             f"BB drop {ra[1] - bb[1]:.1f}", direction=(0, 1)),
        "SeatAngle": [Line(bb, (bb[0] - STA_RADIUS - 5, bb[1]), "dim")]
        + angle_dim(bb, 180 - sta, 180, STA_RADIUS, f"STA {sta:.1f}°"),
        "HeadAngle": [Line(foot, (foot[0] - HTA_RADIUS - 5, foot[1]), "dim")]
        + angle_dim(foot, 180 - hta, 180, HTA_RADIUS, f"HTA {hta:.1f}°"),
    }
    items = [Marked("Dim" + k, v) for k, v in dims.items()]

    # Outer dimensions, placed against the bounding box of the geometry and local dims.
    xmin, ymin, xmax, ymax = bbox(geometry + items)
    items.append(Marked("DimStack", linear_dim(
        bb, top, -(xmax + OUTER_GAP - bb[0]), f"Stack {num['stack']:.1f}", direction=(0, 1))))
    items.append(Marked("DimReach", linear_dim(
        bb, top, ymax + OUTER_GAP - bb[1], f"Reach {num['reach']:.1f}", direction=(1, 0))))
    items.append(Marked("DimWheelbase", linear_dim(
        ra, fa, ymin - OUTER_GAP - ra[1], f"WB {num['wheelbase']:.1f}", direction=(1, 0))))
    return items
