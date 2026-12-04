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
- seat stay tops (STAY_TOPS, FR-5a), by ss_top_style:
  - capped: the stay is cut by the cap plane through its top node, square to the stay
    turned by ss_cap_angle toward level (tube_solid). Its bore stops one wall thickness
    short of that plane, so the part of the end not mitred into the receiver is a flat
    closed cap;
  - butted: the stay ends square at its top node, its bore open;
  either way the dropout end keeps its open bore;
- bb_shell: solid cylinder of bb_shell_od, bb_shell_width long along y, centred on bb;
- crown: a box with its top face at the crown race, CROWN_HEIGHT down the steering axis,
  CROWN_DEPTH across it in the side plane, and across y the blade spacing plus a blade OD;
- dropout_rear_l/r, dropout_front_l/r: with the style "plate", axis-aligned plates
  PLATE_LENGTH (x) by dropout_thickness (y) by PLATE_HEIGHT (z), centred on the axle in x
  and z. With any other style, the plate of sabcad.dropouts' convex pieces minus its slot
  (and hanger eye), extruded dropout_thickness along y (dropout_solid), and each rear stay
  or fork blade ends square at its tang (tube_end), bore open, instead of at its node. Either
  way the inner faces are at y = +-O.L.D./2 (rear_old, front_old).
"""

import functools
import math
import operator
import tempfile
from pathlib import Path

from pythonscad import cube, cylinder, export, polygon

from sabcad.dropouts import (PLATE, PLATE_HEIGHT, PLATE_LENGTH, TANG_TUBES, Shape,
                               dropout_shape, plate_mid, shape_polygons, tube_end)
from sabcad.layouts import LAYOUTS
from sabcad.model import Frame, Vec3
from sabcad.outputs import write_checked
from sabcad.stay_tops import built_cap_angle, cap_offset
from sabcad_3d.stl import check_stl

FN = 48  # facets per round section (divisible by 4: extents along the axes are exact)
CROWN_HEIGHT = 20.0  # mm along the steering axis
CROWN_DEPTH = 30.0  # mm across the steering axis, in the side (x, z) plane
BORE_OVERRUN = 1.0  # mm the bore runs past each tube end, for a clean open end
CUT_OVERRUN = 1.0  # mm a dropout cut-out runs past each face of the plate, for a clean cut
CAP_OVERRUN = 1.0  # mm a capped tube runs past its cap plane before the plane cuts it

# Mitred tube -> ((node at the joint, receiver), ...) (PRD 6.3, 3D conventions). The
# "stay receiver" is the layout's receiving tube (Layout.receiving_tube): the seat tube on
# a diamond, the top tube on a Hellenic.
MITRES = {
    "seat_tube": (("bb", "bb_shell"),),
    "down_tube": (("bb", "bb_shell"), ("dt_ht", "head_tube")),
    "top_tube": (("st_tt", "seat_tube"), ("tt_ht", "head_tube")),
    "chainstay_l": (("cs_bb_l", "bb_shell"),),
    "chainstay_r": (("cs_bb_r", "bb_shell"),),
    "seat_stay_l": (("ss_top_l", "stay receiver"),),
    "seat_stay_r": (("ss_top_r", "stay receiver"),),
}
# Tubes whose start (their top node) is a seat stay top, capped or butted (FR-5a).
STAY_TOPS = ("seat_stay_l", "seat_stay_r")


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


def cap_reach(od: float, cap_angle: float) -> float:
    """How far (mm, along the tube) a capped end reaches past its node: where the cap plane,
    turned by `cap_angle` degrees, meets the rim farthest out, (OD/2) tan|cap_angle|
    (sabcad.stay_tops.cap_offset). Raises ValueError for an angle of 90 degrees or more
    either way, which closes nothing."""
    return abs(cap_offset(od, cap_angle))


def _beyond_cap_plane(cap_angle: float, depth: float, size: float):
    """In a tube's own frame (built along +z from its start, before _aim): the half-space
    beyond the cap plane through the start, moved `depth` into the tube, within a cube of
    side `size` (enough to hold the tube). Square to the tube the plane is z = depth; it
    turns by `cap_angle` degrees about y."""
    cut = cube([size, size, size]).translate([-size / 2, -size / 2, depth - size])
    return cut.rotate([0, cap_angle, 0])


def tube_solid(start: Vec3, end: Vec3, od: float, wall: float,
               cap_angle: float | None = None):
    """Round tube of OD `od` along start -> end, hollow at OD - 2 wall when wall > 0, its
    bore running BORE_OVERRUN past each open end.

    With a `cap_angle` (degrees), the start is capped instead (FR-5a). The cap plane passes
    through `start`. Its normal is the tube's axis (end -> start), turned by the angle
    toward the vertical in the tube's vertical plane. So for a tube that rises to its
    start, as a seat stay does, a positive angle tilts the cap toward level.
    - The body runs past `start` by cap_reach plus CAP_OVERRUN, and is cut by the
      half-space beyond the plane.
    - The bore stops one wall thickness short of the plane, measured normal to it, so a
      flat cap closes the end.

    In the frame _aim turns, +x is square to the tube in its vertical plane, pointing down
    for a tube rising to its start, so the plane turns about y by +cap_angle. Each cutting
    cube is moved along the axis first and then turned about the tube's end (`start`, the
    frame's origin), so the bore stop's offset of one wall is a distance normal to the
    plane. The cube's side, 2 (length + run past start + OD), holds every point of the
    tube."""
    length = math.dist(start, end)
    past = 0.0 if cap_angle is None else cap_reach(od, cap_angle) + CAP_OVERRUN
    body = cylinder(d=od, h=length + past, fn=FN).translate([0, 0, -past])
    size = 2 * (length + past + od)
    if wall > 0:
        bottom = -BORE_OVERRUN if cap_angle is None else -past
        bore = cylinder(d=od - 2 * wall, h=length + BORE_OVERRUN - bottom, fn=FN)
        bore = bore.translate([0, 0, bottom])
        if cap_angle is not None:
            bore -= _beyond_cap_plane(cap_angle, wall, size)
        body -= bore
    if cap_angle is not None:
        body -= _beyond_cap_plane(cap_angle, 0.0, size)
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
    receivers["stay receiver"] = receivers[LAYOUTS[frame.layout].receiving_tube]
    return receivers


def _mitre_cut(near: Vec3, far: Vec3, od: float, receiver: tuple[Vec3, Vec3, float],
               reach: float = 0.0):
    """What to remove at the `near` end of the tube near -> far: the receiver's outer
    cylinder, lengthened by the tube's length at both ends, within the tube's near half
    (padded past the end and toward the middle by one OD plus `reach`, how far a cap at
    the near end reaches past it)."""
    mid = tuple((a + b) / 2 for a, b in zip(near, far))
    near_half = _rod(mid, near, od + 2, beyond=od + reach)
    start, end, receiver_od = receiver
    return _rod(start, end, receiver_od, beyond=math.dist(near, far)) & near_half


def _stay_cap_angle(values: dict) -> float | None:
    """The seat stay tops' cap angle (degrees) when capped, None when butted (FR-5a,
    sabcad.stay_tops.built_cap_angle). Raises ValueError for any other ss_top_style."""
    return built_cap_angle(values["ss_top_style"], values["ss_cap_angle"])


def _prism(points, height: float):
    """The convex polygon `points` (x, y) extruded `height` along +z."""
    return polygon([[x, y] for x, y in points]).linear_extrude(height=height)


def dropout_solid(shape: Shape, *, inner_y: float, thickness: float, sign: int):
    """A dropout plate: the union of the shape's pieces minus its cut-outs (the eye hole
    last), each extruded `thickness`; the cut-outs run CUT_OVERRUN past each face. A shape
    point (px, pz) lands at model (px, y, pz), y from sign * inner_y outward to
    sign * (inner_y + thickness); `sign` is +1 on the left."""
    pieces, cutouts = shape_polygons(shape, FN)
    plate = functools.reduce(operator.or_, (_prism(p, thickness) for p in pieces))
    for hole in cutouts:
        plate -= _prism(hole, thickness + 2 * CUT_OVERRUN).translate([0, 0, -CUT_OVERRUN])
    # Turned about x, the polygon's y becomes z and the extrusion runs toward -y.
    return plate.rotate([90, 0, 0]).translate([0, inner_y + thickness if sign > 0
                                               else -inner_y, 0])


def _tang_ends(frame: Frame, values: dict) -> dict[str, Vec3]:
    """Stay or blade name -> where it stops (tube_end), for each end whose style is not
    the plate."""
    ends = {}
    for end, style in (("rear", values["rear_dropout"]), ("front", values["front_dropout"])):
        if style != PLATE:
            for tube in TANG_TUBES[end]:
                for side in ("l", "r"):
                    ends[f"{tube}_{side}"] = tube_end(frame, f"{tube}_{side}")
    return ends


def part_solids(frame: Frame, values: dict) -> dict[str, object]:
    """One PythonSCAD solid per tube name plus bb_shell, crown and the four dropouts. Tube
    ends are mitred to their receivers (MITRES), the fork blades to the crown; seat stay
    tops are capped or butted (STAY_TOPS)."""
    n = frame.nodes
    receivers = _receivers(frame, values)
    crown = _crown(frame, values)
    stay_cap_angle = _stay_cap_angle(values)
    tang_ends = _tang_ends(frame, values)
    parts = {}
    for t in frame.tubes:
        cap_angle = stay_cap_angle if t.name in STAY_TOPS else None
        built_end = tang_ends.get(t.name, n[t.end])
        solid = tube_solid(n[t.start], built_end, t.od, t.wall, cap_angle)
        for node, receiver in MITRES.get(t.name, ()):
            far = built_end if node == t.start else n[t.start]
            reach = cap_reach(t.od, cap_angle) if node == t.start and cap_angle is not None \
                else 0.0
            solid -= _mitre_cut(n[node], far, t.od, receivers[receiver], reach)
        if t.name.startswith("fork_blade"):
            solid -= crown
        parts[t.name] = solid
    parts["bb_shell"] = _rod(*receivers["bb_shell"])
    parts["crown"] = crown
    thickness = values["dropout_thickness"]
    plate = [PLATE_LENGTH, thickness, PLATE_HEIGHT]
    for axle, style in (("rear", values["rear_dropout"]), ("front", values["front_dropout"])):
        old = values[f"{axle}_old"]
        x, _, z = n[f"{axle}_axle"]
        y = plate_mid(old, thickness)
        for side, sign in (("l", 1), ("r", -1)):
            if style == PLATE:
                solid = cube(plate, center=True).translate([x, sign * y, z])
            else:
                shape = dropout_shape(axle, style, side, frame, old=old, thickness=thickness)
                solid = dropout_solid(shape, inner_y=old / 2, thickness=thickness, sign=sign)
            parts[f"dropout_{axle}_{side}"] = solid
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
    with tempfile.TemporaryDirectory(dir=folder, prefix=".sabcad-stl-") as tmp:
        rendered = Path(tmp) / "render.stl"
        export(solid, str(rendered))
        check_stl(rendered)
        return rendered.read_bytes()


def export_stl(frame: Frame, values: dict, path: Path) -> None:
    """Render the frame and write it to `path` through write_checked: the old file is
    replaced only after the new one passes `check_stl`, and is untouched on any failure."""
    path = Path(path)
    write_checked(path, stl_bytes(frame, values, path.parent), check_stl)
