# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Validation and error reporting (PRD FR-5, FR-15c): one safe entry point, `check()`."""

import math
import re
from dataclasses import dataclass, replace

from scadbike.dropouts import plate_faces
from scadbike.model import DesignWarning, Frame, SolveError, Vec3
from scadbike.params import PARAMS, by_name
from scadbike.solve import solve

_EPS = 1e-9  # mm: float slack on limits (inputs carry two decimals)
STAY_OVERLAP = 1.0  # mm each seat stay top must overlap the tube it joins (FR-5)
_TUBES = tuple(p.name[:-5] for p in PARAMS if p.name.endswith("_wall"))


@dataclass(frozen=True)
class Problem:
    """One reason the input is invalid; `params` names the inputs involved."""

    params: tuple[str, ...]
    message: str


def safe_name(design_name: str) -> str:
    """The file-name form of a design name (FR-15c)."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", design_name)


def _fmt(x: float) -> str:
    return f"{x:g}"


def _not_finite(x) -> bool:
    try:
        return not math.isfinite(x)
    except OverflowError:  # an int too large for a float
        return True


def _check_param(param, values: dict) -> list[Problem]:
    name = param.name
    if name not in values:
        return [Problem((name,), f"{param.label} is missing ({name}).")]
    x = values[name]
    if param.choices is not None:
        if not isinstance(x, str) or x not in param.choices:
            options = ", ".join(param.choices)
            return [Problem((name,), f"{param.label} must be one of {options} ({name}).")]
        return []
    if isinstance(param.default, str):  # free text (design_name)
        if not isinstance(x, str):
            return [Problem((name,), f"{param.label} must be text ({name}).")]
        if not set(safe_name(x)) - {"_"}:
            return [Problem((name,), f"{param.label} must contain ASCII letters or digits "
                                     f"(or '-'); every other character becomes '_' in "
                                     f"file names ({name}).")]
        return []
    if isinstance(x, bool) or not isinstance(x, (int, float)) or _not_finite(x):
        return [Problem((name,), f"{param.label} must be a finite number ({name}).")]
    if x < param.minimum or x > param.maximum:
        return [Problem((name,), f"{param.label} must be between {_fmt(param.minimum)} "
                                 f"and {_fmt(param.maximum)} {param.unit} ({name}).")]
    return []


def validate(values: dict) -> list[Problem]:
    """Input-only checks (FR-5). Collects every problem; never raises on bad values."""
    problems: list[Problem] = []
    for param in PARAMS:
        problems += _check_param(param, values)
    bad = {n for p in problems for n in p.params}

    for tube in _TUBES:
        od, wall = f"{tube}_od", f"{tube}_wall"
        if not bad.intersection((od, wall)) and values[wall] >= values[od] / 2:
            problems.append(Problem(
                (wall, od), f"{by_name(wall).label} must be less than half the outside "
                            f"diameter ({wall}, {od})."))
    problems += _head_tube_joints(values, bad)
    problems += _stay_ends(values, bad)
    problems += _stay_tops(values, bad)
    return problems


def _stay_tops(values: dict, bad: set) -> list[Problem]:
    """Each seat stay top overlaps the tube it joins by at least 1 mm (FR-5): the seat
    tube on a diamond, the top tube on a Hellenic."""
    if "layout" in bad:
        return []
    tube = "seat_tube" if values["layout"] == "diamond" else "top_tube"
    names = ("ss_spacing_top", "seat_stay_od", f"{tube}_od")
    if bad.intersection(names):
        return []
    limit = values[f"{tube}_od"] + values["seat_stay_od"] - 2 * STAY_OVERLAP
    if values["ss_spacing_top"] <= limit + _EPS:
        return []
    return [Problem(names, f"Seat stay spacing at the top must be at most {_fmt(limit)} "
                           f"mm, so each seat stay overlaps the {tube.replace('_', ' ')} "
                           f"it joins by at least {_fmt(STAY_OVERLAP)} mm "
                           f"({', '.join(names)}).")]


def _head_tube_joints(values: dict, bad: set) -> list[Problem]:
    """Each joint on the head tube, and the top tube's above the down tube's (FR-5)."""
    problems: list[Problem] = []
    offsets = ("top_tube_head_offset", "down_tube_head_offset")
    if "head_tube_length" in bad:
        return problems
    for offset in offsets:
        if offset not in bad and values[offset] > values["head_tube_length"]:
            problems.append(Problem(
                (offset, "head_tube_length"),
                f"{by_name(offset).label} must not exceed the head tube length "
                f"({offset}, head_tube_length)."))
    if not bad.intersection(offsets) and \
            sum(values[o] for o in offsets) >= values["head_tube_length"]:
        problems.append(Problem(
            (*offsets, "head_tube_length"),
            "Top tube head offset plus down tube head offset must be less than the head "
            "tube length, so the top tube joins the head tube above the down tube "
            "(top_tube_head_offset, down_tube_head_offset, head_tube_length)."))
    return problems


def _stay_ends(values: dict, bad: set) -> list[Problem]:
    """Each rear stay's dropout end (spacing / 2) lands within its plate (FR-5, FR-11)."""
    plate = ("rear_old", "dropout_thickness")
    if bad.intersection(plate):
        return []
    old, thickness = (values[n] for n in plate)
    inner, outer = plate_faces(old, thickness)
    problems: list[Problem] = []
    for spacing in ("cs_spacing_dropout", "ss_spacing_dropout"):
        if spacing in bad:
            continue
        if not inner - _EPS <= values[spacing] / 2 <= outer + _EPS:
            problems.append(Problem(
                (spacing, *plate),
                f"{by_name(spacing).label} must be between {_fmt(2 * inner)} and "
                f"{_fmt(2 * outer)} mm, so the stay ends land on the dropout plates, whose "
                f"inner faces are rear_old apart and which are dropout_thickness thick "
                f"({spacing}, rear_old, dropout_thickness)."))
    return problems


def _post_solve(values: dict, frame: Frame) -> list[Problem]:
    problems: list[Problem] = []

    ahead = frame.nodes["front_axle"][0] - frame.nodes["bb"][0]
    if ahead <= values["front_wheel_radius"]:
        names = ("top_tube_length", "head_tube_length", "head_angle", "fork_length",
                 "fork_rake", "front_wheel_radius")
        problems.append(Problem(
            names,
            f"The front axle is only {ahead:.0f} mm ahead of the bottom bracket; it must "
            f"be more than the front wheel radius, {_fmt(values['front_wheel_radius'])} "
            f"mm ({', '.join(names)})."))

    if frame.layout == "diamond":
        if values["seat_stay_offset"] > frame.numbers["seat_tube_ctc"]:
            problems.append(Problem(
                ("seat_stay_offset", "seat_tube_length", "seat_tube_extension"),
                "Seat stay offset must not exceed the seat tube length from the BB to the "
                "top tube (seat_stay_offset, seat_tube_length, seat_tube_extension)."))
    else:
        if values["hellenic_offset"] > frame.numbers["tube_length:top_tube"]:
            problems.append(Problem(
                ("hellenic_offset", "top_tube_length"),
                "Hellenic seat stay offset must not exceed the top tube length "
                "(hellenic_offset, top_tube_length)."))
        problems += _stays_clear_seat_tube(values, frame)
    return problems


def _stays_clear_seat_tube(values: dict, frame: Frame) -> list[Problem]:
    """Hellenic seat stays pass the seat tube without touching it (FR-5): the shortest
    3D distance between each stay's centre line and the seat tube's centre line (segments,
    node to node) is at least (seat_tube_od + seat_stay_od) / 2."""
    n = frame.nodes
    need = (values["seat_tube_od"] + values["seat_stay_od"]) / 2
    gap = min(segment_distance(n[f"ss_top_{s}"], n[f"ss_dropout_{s}"],
                               n["bb"], n["seat_tube_top"]) for s in "lr")
    if gap >= need - _EPS:
        return []
    names = ("ss_spacing_top", "ss_spacing_dropout", "hellenic_offset", "seat_tube_od",
             "seat_stay_od")
    return [Problem(names, f"The seat stays pass {gap:.1f} mm from the seat tube's centre "
                           f"line; they need at least {_fmt(need)} mm (half the seat tube "
                           f"plus seat stay outside diameters) to clear it "
                           f"({', '.join(names)}).")]


def segment_distance(p0: Vec3, p1: Vec3, q0: Vec3, q1: Vec3) -> float:
    """Shortest distance between the segments p0-p1 and q0-q1 (closest points by
    clamping; Ericson, Real-Time Collision Detection, 5.1.9)."""
    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    def sub(a, b):
        return tuple(x - y for x, y in zip(a, b))

    def clamp(x):
        return min(1.0, max(0.0, x))

    d1, d2, r = sub(p1, p0), sub(q1, q0), sub(p0, q0)
    a, e, f = dot(d1, d1), dot(d2, d2), dot(d2, r)
    eps = 1e-12
    if a <= eps and e <= eps:  # both segments are points
        return math.dist(p0, q0)
    if a <= eps:  # p is a point: closest point on q
        s, t = 0.0, clamp(f / e)
    else:
        c = dot(d1, r)
        if e <= eps:  # q is a point: closest point on p
            s, t = clamp(-c / a), 0.0
        else:
            b = dot(d1, d2)
            denom = a * e - b * b
            s = clamp((b * f - c * e) / denom) if denom > 0 else 0.0  # parallel: any s
            t = (b * s + f) / e
            if t < 0 or t > 1:  # clamp t and recompute s for that end of q
                t = clamp(t)
                s = clamp((b * t - c) / a)
    return math.dist([x + s * y for x, y in zip(p0, d1)], [x + t * y for x, y in zip(q0, d2)])


# The PDF title block has one warning row (pdf/page.py; FR-21's frame is 45 mm), and more
# warnings than that is an error. Adding a second warning rule here means extending the
# title block in the same change (PRD FR-5: every warning shows in the title block).
def _design_warnings(values: dict) -> tuple[DesignWarning, ...]:
    """What is not invalid, but warned (FR-5), for valid values: chainstays that overhang
    the BB shell faces, by -cs_inset_bb (the solved spacing gives exactly that inset, PRD
    5.4). Exactly flush (inset 0) is no overhang."""
    inset = values["cs_inset_bb"]
    if inset >= 0:
        return ()
    return (DesignWarning(("cs_inset_bb",), f"Chainstays overhang the BB shell faces by "
                                            f"{-inset:.2f} mm (cs_inset_bb)."),)


def check(values: dict) -> tuple[Frame | None, list[Problem]]:
    """Validate, solve and run post-solve checks; Frame is None if any problem exists.
    A valid frame carries its design warnings (FR-5)."""
    problems = validate(values)
    if problems:
        return None, problems
    try:
        frame = solve(values)
    except SolveError as err:
        return None, [Problem(tuple(err.params), str(err))]
    problems = _post_solve(values, frame)
    if problems:
        return None, problems
    return replace(frame, warnings=_design_warnings(values)), []
