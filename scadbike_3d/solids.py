# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""PythonSCAD solids of a solved frame and the checked STL export (FR-8 to FR-12, FR-16).

The only module that imports pythonscad. Axes as PRD 5.1: x forward, y the rider's left,
z up; mm. Sizes not on the Frame (BB shell, dropout thickness) come from the validated
design values, as for the drawings.

Parts (each a separate solid, unioned as they are):
- every Frame tube (incl. head tube, fork blades, steerer): a cylinder of its OD from its
  start node to its end node, bored at OD - 2 wall (bore 1 mm past each end) when the
  wall is > 0;
- mitres (PRD 6.3, 3D conventions): each tube end in MITRES is cut by its receiver's outer
  solid, a cylinder of the receiver's OD on the receiver's axis, lengthened by the cut
  tube's length at both ends so it clears the joint. The cut is kept to the tube's half at
  that end, so the lengthened receiver never removes material elsewhere on the tube. The
  BB shell is a receiver along y through bb; the fork blades are cut by the crown box.
  Bores stay open. Head tube, steerer and stay ends at the dropouts are not cut;
- seat stay tops are capped (CAPPED): the bore stops one wall thickness short of the top
  node, so the part of the end not mitred into the receiver is a flat closed cap; the
  dropout end keeps its open bore;
- bb_shell: solid cylinder of bb_shell_od, bb_shell_width long along y, centred on bb;
- crown: a box with its top face at the crown race, CROWN_HEIGHT down the steering axis,
  CROWN_DEPTH across it in the side plane, and across y the blade spacing plus a blade OD;
- dropout_rear_l/r, dropout_front_l/r: axis-aligned plates PLATE_LENGTH (x) by
  dropout_thickness (y) by PLATE_HEIGHT (z), centred on the axle in x and z, inner faces
  at y = +-O.L.D./2 (rear_old, front_old; scadbike.dropouts).
"""

import functools
import math
import operator
import tempfile
from pathlib import Path

from pythonscad import cube, cylinder, export

from scadbike.dropouts import PLATE_HEIGHT, PLATE_LENGTH, plate_mid
from scadbike.model import Frame, Vec3
from scadbike.outputs import write_checked
from scadbike_3d.stl import check_stl

FN = 48  # facets per round section (divisible by 4: extents along the axes are exact)
CROWN_HEIGHT = 20.0  # mm along the steering axis
CROWN_DEPTH = 30.0  # mm across the steering axis, in the side (x, z) plane
BORE_OVERRUN = 1.0  # mm the bore runs past each tube end, for a clean open end

# Mitred tube -> ((node at the joint, receiver), ...) (PRD 6.3, 3D conventions). The
# "stay receiver" is the seat tube on a diamond and the top tube on a Hellenic.
MITRES = {
    "seat_tube": (("bb", "bb_shell"),),
    "down_tube": (("bb", "bb_shell"), ("dt_ht", "head_tube")),
    "top_tube": (("st_tt", "seat_tube"), ("tt_ht", "head_tube")),
    "chainstay_l": (("cs_bb_l", "bb_shell"),),
    "chainstay_r": (("cs_bb_r", "bb_shell"),),
    "seat_stay_l": (("ss_top_l", "stay receiver"),),
    "seat_stay_r": (("ss_top_r", "stay receiver"),),
}
STAY_RECEIVER = {"diamond": "seat_tube", "hellenic": "top_tube"}
# Tubes whose start (their top node) is capped (PRD 6.3, 3D conventions).
CAPPED = ("seat_stay_l", "seat_stay_r")


def _aim(solid, start: Vec3, end: Vec3):
    """`solid`, built along +z from the origin, turned to point from start to end."""
    dx, dy, dz = (e - s for s, e in zip(start, end))
    tilt = math.degrees(math.atan2(math.hypot(dx, dy), dz))
    heading = math.degrees(math.atan2(dy, dx))
    return solid.rotate([0, tilt, heading]).translate(list(start))


def _rod(start: Vec3, end: Vec3, d: float, beyond: float = 0.0):
    """Solid cylinder of diameter `d` along start -> end, running `beyond` past each end."""
    rod = cylinder(d=d, h=math.dist(start, end) + 2 * beyond, fn=FN)
    return _aim(rod.translate([0, 0, -beyond]), start, end)


def tube_solid(start: Vec3, end: Vec3, od: float, wall: float, capped: bool = False):
    """Round tube of OD `od` along start -> end, hollow at OD - 2 wall when wall > 0. The
    bore runs BORE_OVERRUN past each end, or, when `capped`, stops one wall thickness short
    of `start`, closing that end with a flat cap."""
    length = math.dist(start, end)
    body = cylinder(d=od, h=length, fn=FN)
    if wall > 0:
        bottom = wall if capped else -BORE_OVERRUN
        bore = cylinder(d=od - 2 * wall, h=length + BORE_OVERRUN - bottom, fn=FN)
        body = body - bore.translate([0, 0, bottom])
    return _aim(body, start, end)


def _crown(frame: Frame, values: dict):
    n = frame.nodes
    bottom, top = n["head_tube_bottom"], n["head_tube_top"]
    span = math.dist(bottom, top)
    up = [(t - b) / span for b, t in zip(bottom, top)]
    width = n["fork_crown_l"][1] - n["fork_crown_r"][1] + values["fork_blade_od"]
    box = cube([CROWN_DEPTH, width, CROWN_HEIGHT], center=True)
    tilt = math.degrees(math.atan2(up[0], up[2]))  # turn +z onto the steering axis
    centre = [c - u * CROWN_HEIGHT / 2 for c, u in zip(n["crown_race"], up)]
    return box.rotate([0, tilt, 0]).translate(centre)


def _receivers(frame: Frame, values: dict) -> dict[str, tuple[Vec3, Vec3, float]]:
    """Receiver name -> (axis start, axis end, OD): the tubes that take a mitre, the BB
    shell (along y through bb, bb_shell_width long) and the layout's stay receiver."""
    n = frame.nodes
    tubes = {t.name: (n[t.start], n[t.end], t.od) for t in frame.tubes}
    receivers = {name: tubes[name] for name in ("seat_tube", "top_tube", "head_tube")}
    x, y, z = n["bb"]
    half = values["bb_shell_width"] / 2
    receivers["bb_shell"] = ((x, y - half, z), (x, y + half, z), values["bb_shell_od"])
    receivers["stay receiver"] = receivers[STAY_RECEIVER[frame.layout]]
    return receivers


def _mitre_cut(near: Vec3, far: Vec3, od: float, receiver: tuple[Vec3, Vec3, float]):
    """What to remove at the `near` end of the tube near -> far: the receiver's outer
    cylinder, lengthened by the tube's length at both ends, within the tube's near half
    (padded by one OD past the end and toward the middle)."""
    mid = tuple((a + b) / 2 for a, b in zip(near, far))
    near_half = _rod(mid, near, od + 2, beyond=od)
    start, end, receiver_od = receiver
    return _rod(start, end, receiver_od, beyond=math.dist(near, far)) & near_half


def part_solids(frame: Frame, values: dict) -> dict[str, object]:
    """One PythonSCAD solid per tube name plus bb_shell, crown and the four dropouts. Tube
    ends are mitred to their receivers (MITRES), the fork blades to the crown."""
    n = frame.nodes
    receivers = _receivers(frame, values)
    crown = _crown(frame, values)
    parts = {}
    for t in frame.tubes:
        solid = tube_solid(n[t.start], n[t.end], t.od, t.wall, capped=t.name in CAPPED)
        for node, receiver in MITRES.get(t.name, ()):
            far = n[t.end] if node == t.start else n[t.start]
            solid -= _mitre_cut(n[node], far, t.od, receivers[receiver])
        if t.name.startswith("fork_blade"):
            solid -= crown
        parts[t.name] = solid
    parts["bb_shell"] = _rod(*receivers["bb_shell"])
    parts["crown"] = crown
    thickness = values["dropout_thickness"]
    plate = [PLATE_LENGTH, thickness, PLATE_HEIGHT]
    for axle, old in (("rear", "rear_old"), ("front", "front_old")):
        x, _, z = n[f"{axle}_axle"]
        y = plate_mid(values[old], thickness)
        for side, sign in (("l", 1), ("r", -1)):
            parts[f"dropout_{axle}_{side}"] = (cube(plate, center=True)
                                               .translate([x, sign * y, z]))
    return parts


def frame_solid(frame: Frame, values: dict):
    """The whole frame: the union of all `part_solids`."""
    return functools.reduce(operator.or_, part_solids(frame, values).values())


def stl_bytes(frame: Frame, values: dict, folder: Path) -> bytes:
    """The frame rendered to STL bytes that pass `check_stl` (FR-12), so callers can
    build every output before writing any (FR-16).

    PythonSCAD's export() writes only to a file and reports failure only on stderr, so it
    renders into a fresh temporary folder inside `folder` (an unwritable folder raises
    OSError), and the file is checked there: an export that wrote nothing raises
    OutputError. The temporary folder is always removed.
    """
    solid = frame_solid(frame, values)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".scadbike-stl-") as tmp:
        rendered = Path(tmp) / "render.stl"
        export(solid, str(rendered))
        check_stl(rendered)
        return rendered.read_bytes()


def export_stl(frame: Frame, values: dict, path: Path) -> None:
    """Render the frame and write it to `path` through write_checked: the old file is
    replaced only after the new one passes `check_stl`, and is untouched on any failure."""
    path = Path(path)
    write_checked(path, stl_bytes(frame, values, path.parent), check_stl)
