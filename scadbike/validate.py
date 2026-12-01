"""Validation and error reporting (PRD FR-5, FR-15c): one safe entry point, `check()`."""

import math
import re
from dataclasses import dataclass

from scadbike.dropouts import plate_faces
from scadbike.model import Frame, SolveError
from scadbike.params import PARAMS, by_name
from scadbike.solve import solve

_EPS = 1e-9  # mm: float slack on the plate faces (inputs carry two decimals)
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
    if not bad.intersection(("cs_spacing_bb", "bb_shell_width")) and \
            values["cs_spacing_bb"] > values["bb_shell_width"]:
        problems.append(Problem(
            ("cs_spacing_bb", "bb_shell_width"),
            "Chainstay spacing at the BB must not exceed the BB shell width "
            "(cs_spacing_bb, bb_shell_width)."))
    problems += _head_tube_joints(values, bad)
    problems += _stay_ends(values, bad)
    return problems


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
        need = values["seat_tube_od"] + values["seat_stay_od"]
        if values["ss_spacing_top"] < need:
            problems.append(Problem(
                ("ss_spacing_top", "seat_tube_od", "seat_stay_od"),
                f"Seat stay spacing at the top must be at least the seat tube plus seat "
                f"stay outside diameters, {_fmt(need)} mm, so the stays clear the seat "
                "tube (ss_spacing_top, seat_tube_od, seat_stay_od)."))
    return problems


def check(values: dict) -> tuple[Frame | None, list[Problem]]:
    """Validate, solve and run post-solve checks; Frame is None if any problem exists."""
    problems = validate(values)
    if problems:
        return None, problems
    try:
        frame = solve(values)
    except SolveError as err:
        return None, [Problem(tuple(err.params), str(err))]
    problems = _post_solve(values, frame)
    return (None if problems else frame), problems
