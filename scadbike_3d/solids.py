"""PythonSCAD solids of a solved frame and the checked STL export (FR-8 to FR-12, FR-16).

The only module that imports pythonscad. Axes as PRD 5.1: x forward, y the rider's left,
z up; mm. Sizes not on the Frame (BB shell, dropout thickness) come from the validated
design values, as for the drawings.

Parts (each a separate solid, unioned as they are; tubes are not mitred):
- every Frame tube (incl. head tube, fork blades, steerer): a cylinder of its OD from its
  start node to its end node, bored at OD - 2 wall (bore 1 mm past each end) when the
  wall is > 0;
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


def _aim(solid, start: Vec3, end: Vec3):
    """`solid`, built along +z from the origin, turned to point from start to end."""
    dx, dy, dz = (e - s for s, e in zip(start, end))
    tilt = math.degrees(math.atan2(math.hypot(dx, dy), dz))
    heading = math.degrees(math.atan2(dy, dx))
    return solid.rotate([0, tilt, heading]).translate(list(start))


def tube_solid(start: Vec3, end: Vec3, od: float, wall: float):
    """Round tube of OD `od` along start -> end, hollow at OD - 2 wall when wall > 0."""
    length = math.dist(start, end)
    body = cylinder(d=od, h=length, fn=FN)
    if wall > 0:
        bore = cylinder(d=od - 2 * wall, h=length + 2 * BORE_OVERRUN, fn=FN)
        body = body - bore.translate([0, 0, -BORE_OVERRUN])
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


def part_solids(frame: Frame, values: dict) -> dict[str, object]:
    """One PythonSCAD solid per tube name plus bb_shell, crown and the four dropouts."""
    n = frame.nodes
    parts = {t.name: tube_solid(n[t.start], n[t.end], t.od, t.wall) for t in frame.tubes}
    parts["bb_shell"] = (cylinder(d=values["bb_shell_od"], h=values["bb_shell_width"],
                                  center=True, fn=FN)
                         .rotate([90, 0, 0]).translate(list(n["bb"])))
    parts["crown"] = _crown(frame, values)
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
