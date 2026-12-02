# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Frame input definitions: the single source for the panel, design files and CLI.

Names, defaults and ranges follow PRD 5.2. Labels carry no unit; the panel adds it.
Every number steps by 0.01: the app rounds the value a design receives to the decimals of
its step, so this is the stored precision (FR-15b).
"""

from dataclasses import dataclass

STEP = 0.01  # FR-15b

GROUPS = ("Layout", "Geometry", "Front end", "Rear triangle", "Tubes")


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    unit: str
    default: float | str
    minimum: float | None
    maximum: float | None
    step: float | None
    group: str
    choices: tuple[str, ...] | None = None
    hint: str | None = None  # shown after the label and unit, e.g. what a sign means


def _mm(name, label, default, lo, hi, group, hint=None):
    return Param(name, label, "mm", float(default), lo, hi, STEP, group, hint=hint)


def _deg(name, label, default, group):
    return Param(name, label, "deg", float(default), 45, 89, STEP, group)


def _tube(tube, label, od, wall):
    return (
        Param(f"{tube}_od", f"{label} outside diameter", "mm", od, 10, 60, STEP, "Tubes"),
        Param(f"{tube}_wall", f"{label} wall", "mm", wall, 0, 5, STEP, "Tubes"),
    )


_TUBES = (
    _tube("top_tube", "Top tube", 28.6, 0.8)
    + _tube("down_tube", "Down tube", 31.8, 0.9)
    + _tube("seat_tube", "Seat tube", 28.6, 0.9)
    + _tube("chainstay", "Chainstay", 22.2, 0.8)
    + _tube("seat_stay", "Seat stay", 16.0, 0.8)
    + _tube("fork_blade", "Fork blade", 25.4, 0.9)
    + _tube("steerer", "Steerer", 28.6, 2.0)
    + _tube("head_tube", "Head tube", 36.0, 1.0)
)

PARAMS: tuple[Param, ...] = (
    Param("design_name", "Design name", "", "Untitled", None, None, None, "Layout"),
    Param("layout", "Layout", "", "diamond", None, None, None, "Layout",
          choices=("diamond", "hellenic")),
    _mm("seat_tube_length", "Seat tube length", 540, 1, 2000, "Geometry"),
    _mm("seat_tube_extension", "Seat tube extension", 20, 0, 300, "Geometry"),
    _mm("top_tube_length", "Top tube length", 550, 1, 2000, "Geometry"),
    _deg("seat_angle", "Seat tube angle", 73.0, "Geometry"),
    _mm("bb_drop", "Bottom bracket drop", 70, 0, 200, "Geometry"),
    _mm("rear_wheel_radius", "Rear wheel radius", 340, 100, 500, "Geometry"),
    _mm("front_wheel_radius", "Front wheel radius", 340, 100, 500, "Geometry"),
    _deg("head_angle", "Head tube angle", 72.0, "Front end"),
    _mm("head_tube_length", "Head tube length", 140, 1, 2000, "Front end"),
    _mm("top_tube_head_offset", "Top tube head offset", 20, 0, 300, "Front end"),
    _mm("down_tube_head_offset", "Down tube head offset", 30, 0, 300, "Front end"),
    _mm("fork_length", "Fork length", 370, 1, 2000, "Front end"),
    _mm("fork_rake", "Fork rake", 45, 0, 300, "Front end"),
    _mm("lower_stack", "Lower stack", 12, 0, 300, "Front end"),
    _mm("front_old", "Front O.L.D.", 100, 90, 200, "Front end"),
    _mm("fork_blade_spacing_crown", "Fork blade spacing at crown", 70, 30, 150,
        "Front end"),
    _mm("steerer_length_above", "Steerer length above head tube", 30, 0, 300,
        "Front end"),
    _mm("chainstay_length", "Chainstay length", 420, 1, 2000, "Rear triangle"),
    _mm("seat_stay_offset", "Diamond seat stay offset", 25, 0, 300, "Rear triangle"),
    _mm("hellenic_offset", "Hellenic seat stay offset", 120, 0, 300, "Rear triangle"),
    _mm("rear_old", "Rear O.L.D.", 135, 90, 200, "Rear triangle"),
    # FR-5, PRD 5.4: the chainstay centre spacing at the BB is derived from this inset.
    _mm("cs_inset_bb", "Chainstay inset at BB shell face", 0.5, -20, 30, "Rear triangle",
        hint="positive: inside the shell face; negative: overhang"),
    _mm("cs_spacing_dropout", "Chainstay spacing at dropout", 141, 60, 200,
        "Rear triangle"),
    _mm("ss_spacing_dropout", "Seat stay spacing at dropout", 141, 60, 200,
        "Rear triangle"),
    _mm("ss_spacing_top", "Seat stay spacing at top", 28.6, 10, 150, "Rear triangle"),
    _mm("dropout_thickness", "Dropout thickness", 6, 2, 20, "Rear triangle"),
    *_TUBES,
    _mm("bb_shell_od", "BB shell outside diameter", 38, 20, 60, "Tubes"),
    _mm("bb_shell_width", "BB shell width", 68, 60, 120, "Tubes"),
)

_BY_NAME = {p.name: p for p in PARAMS}


def defaults() -> dict[str, float | str]:
    return {p.name: p.default for p in PARAMS}


def by_name(name: str) -> Param:
    try:
        return _BY_NAME[name]
    except KeyError:
        raise KeyError(f"unknown parameter: {name}") from None
