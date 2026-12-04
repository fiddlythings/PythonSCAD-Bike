# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Generic 2D convex geometry, pure Python (PRD FR-11: shapes are convex hulls of circles)."""

import math

Point = tuple[float, float]
Segment = tuple[Point, Point]

EPS = 1e-9  # mm: a point this close to an edge is on it; a piece this short is dropped


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def hull(points: list[Point]) -> list[Point]:
    """The convex hull, counter-clockwise (Andrew's monotone chain), starting at the lowest
    x (then lowest y) point. Collinear points are dropped. Duplicates collapse; no points
    give [], one point (or only duplicates of it) gives [point], two distinct points give
    both, sorted, and all-collinear points give the two ends, sorted."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts
    lower: list[Point] = []
    for p in pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[Point] = []
    for p in reversed(pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def edges(polygon: list[Point]):
    n = len(polygon)
    return [(polygon[i], polygon[(i + 1) % n]) for i in range(n)]


def _side(p: Point, e0: Point, e1: Point) -> float:
    """Signed distance of `p` from the edge e0 -> e1 of a counter-clockwise polygon,
    positive on the inside."""
    return _cross(e0, e1, p) / math.dist(e0, e1)


def inside(p: Point, polygon: list[Point]) -> bool:
    """Strictly inside a convex counter-clockwise polygon: a point within EPS of the
    boundary counts as outside."""
    return len(polygon) >= 3 and all(_side(p, e0, e1) > EPS for e0, e1 in edges(polygon))


def clip_interval(a: Point, b: Point, polygon: list[Point]) -> tuple[float, float] | None:
    """The parameter interval (t0, t1) of a -> b strictly inside a convex counter-clockwise
    polygon (Cyrus-Beck), or None when it is empty. A segment lying along an edge, both
    ends within EPS of it, is on the boundary, so not inside."""
    if len(polygon) < 3:
        return None
    t0, t1 = 0.0, 1.0
    for e0, e1 in edges(polygon):
        s0, s1 = _side(a, e0, e1), _side(b, e0, e1)
        if s0 > EPS and s1 > EPS:
            continue
        if abs(s0) <= EPS and abs(s1) <= EPS:
            return None  # along the edge
        if s0 <= 0 and s1 <= 0:
            return None  # wholly outside this edge
        t = s0 / (s0 - s1)  # where the segment crosses the edge's line
        if s1 > s0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t1 <= t0:
            return None
    return t0, t1


def point_at(a: Point, b: Point, t: float) -> Point:
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def _long(segments: list[Segment]) -> list[Segment]:
    return [(p, q) for p, q in segments if math.dist(p, q) >= EPS]


def clip_inside(a: Point, b: Point, polygon: list[Point]) -> list[Segment]:
    """The part of a -> b strictly inside the polygon (none, or one segment)."""
    span = clip_interval(a, b, polygon)
    return [] if span is None else _long([(point_at(a, b, span[0]), point_at(a, b, span[1]))])


def clip_outside(a: Point, b: Point, polygon: list[Point]) -> list[Segment]:
    """The parts of a -> b not strictly inside the polygon (none, one or two segments);
    along the boundary counts as outside."""
    span = clip_interval(a, b, polygon)
    if span is None:
        return _long([(a, b)])
    return _long([(a, point_at(a, b, span[0])), (point_at(a, b, span[1]), b)])


def point_segment_distance(p: Point, a: Point, b: Point) -> float:
    """The distance from `p` to the segment a -> b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _turn(o: Point, a: Point, b: Point) -> int:
    c = _cross(o, a, b)
    return (c > 0) - (c < 0)


def _meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    """The segments a-b and c-d share a point (touching counts)."""
    if _turn(a, b, c) * _turn(a, b, d) < 0 and _turn(c, d, a) * _turn(c, d, b) < 0:
        return True
    return (_turn(a, b, c) == 0 and point_segment_distance(c, a, b) == 0
            or _turn(a, b, d) == 0 and point_segment_distance(d, a, b) == 0
            or _turn(c, d, a) == 0 and point_segment_distance(a, c, d) == 0
            or _turn(c, d, b) == 0 and point_segment_distance(b, c, d) == 0)


def segment_polygon_distance(a: Point, b: Point, polygon: list[Point]) -> float:
    """The distance from the segment a -> b to a convex counter-clockwise polygon, 0 when
    they meet (a crossing, a touch, or the segment inside)."""
    if len(polygon) >= 3 and all(_cross(e0, e1, a) >= 0 for e0, e1 in edges(polygon)):
        return 0.0
    rim = edges(polygon) if len(polygon) > 1 else [(polygon[0], polygon[0])]
    if any(_meet(a, b, e0, e1) for e0, e1 in rim):
        return 0.0
    return min([point_segment_distance(a, e0, e1) for e0, e1 in rim]
               + [point_segment_distance(b, e0, e1) for e0, e1 in rim]
               + [point_segment_distance(v, a, b) for v in polygon])
