# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""3D model and STL export: FR-8, FR-9, FR-10, FR-11, FR-12, FR-16.

Sizes are read back from the PythonSCAD objects (bounding boxes, and volumes from their
meshes) and from the written STL. Expected values come from the hand-worked example HW-1
(tests/data/reference_frames.py) and the design inputs, not from the model code.
"""

import math
import os
import re
from pathlib import Path

import pytest

from data.reference_frames import HW1
from scadbike.dropouts import PLATE_HEIGHT, PLATE_LENGTH
from scadbike.outputs import OutputError
from scadbike.params import defaults
from scadbike.solve import solve
from scadbike_3d import solids
from scadbike_3d.solids import export_stl, frame_solid, part_solids, tube_solid
from scadbike_3d.stl import check_stl

pytestmark = pytest.mark.pythonscad

VALUES = HW1["values"]
ROUND = 0.005  # a faceted round section is within 0.5 % of the true circle's area
# Plate -> (axle node, O.L.D. input, side sign) (FR-11).
DROPOUTS = {"dropout_rear_l": ("rear_axle", "rear_old", 1),
            "dropout_rear_r": ("rear_axle", "rear_old", -1),
            "dropout_front_l": ("front_axle", "front_old", 1),
            "dropout_front_r": ("front_axle", "front_old", -1)}


def _no_walls(values):
    return {k: (0.0 if k.endswith("_wall") else v) for k, v in values.items()}


@pytest.fixture(scope="module")
def hw1():
    frame = solve(VALUES)
    return frame, part_solids(frame, VALUES)


def _box(solid):
    """(min corner, size) of a solid's bounding box, as tuples of floats."""
    return tuple(solid.position), tuple(solid.size)


def _volume(solid) -> float:
    """Enclosed volume from the solid's mesh (divergence theorem, fan per face)."""
    vertices, faces = solid.mesh()
    total = 0.0
    for face in faces:
        a = vertices[face[0]]
        for i in range(1, len(face) - 1):
            b, c = vertices[face[i]], vertices[face[i + 1]]
            total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                      + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return abs(total) / 6.0


def _stl_vertices(path: Path) -> list[tuple[float, float, float]]:
    text = path.read_text()
    assert text.startswith("solid"), "PythonSCAD writes ASCII STL"
    return [tuple(map(float, m.groups()))
            for m in re.finditer(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text)]


# --- FR-9 to FR-11: parts ------------------------------------------------------------------


def test_parts(hw1):
    """FR-9, FR-10, FR-11: one solid per tube plus the BB shell, crown and four dropout
    plates; the BB shell is bb_shell_width along y and bb_shell_od across, at the BB."""
    frame, parts = hw1
    want = {t.name for t in frame.tubes} | {"bb_shell", "crown"} | set(DROPOUTS)
    assert set(parts) == want
    assert {"steerer", "head_tube", "fork_blade_l", "fork_blade_r"} <= set(parts)
    low, size = _box(parts["bb_shell"])
    assert size == pytest.approx((VALUES["bb_shell_od"], VALUES["bb_shell_width"],
                                  VALUES["bb_shell_od"]), abs=0.1)
    assert [lo + s / 2 for lo, s in zip(low, size)] == pytest.approx([0, 0, 0], abs=0.1)


def test_head_tube_length(hw1):
    """FR-9: the head tube is head_tube_length long at its OD: its bounding box height
    is L sin(HTA) + OD cos(HTA), so L read back from the box is 140 mm (HW-1)."""
    _, parts = hw1
    hta = math.radians(VALUES["head_angle"])
    od = VALUES["head_tube_od"]
    _, (_, _, height) = _box(parts["head_tube"])
    assert (height - od * math.cos(hta)) / math.sin(hta) == pytest.approx(140.0, abs=0.1)
    assert VALUES["head_tube_length"] == 140.0


@pytest.mark.parametrize("name", DROPOUTS)
def test_dropout_plates(name):
    """FR-11: one plate per side per axle, dropout_thickness along y, 40 mm along x and
    30 mm along z, centred on the axle in x and z; its inner face at y = +-O.L.D./2 and
    its outer face dropout_thickness further out. The chainstay spacing is set off the
    plate mid-plane (but within the plate) to show the rear plates follow rear_old, not
    the stays."""
    values = dict(VALUES, cs_spacing_dropout=125.0, dropout_thickness=8.0)
    frame = solve(values)
    low, size = _box(part_solids(frame, values)[name])
    assert size == pytest.approx((40.0, 8.0, 30.0), abs=0.1)
    assert (PLATE_LENGTH, PLATE_HEIGHT) == (40.0, 30.0)  # PRD FR-11 plate definition
    axle, old, sign = DROPOUTS[name]
    hand = HW1["nodes"][axle]
    assert (low[0] + size[0] / 2, low[2] + size[2] / 2) == pytest.approx(hand, abs=0.1)
    inner, outer = sorted((abs(low[1]), abs(low[1] + size[1])))
    assert (inner, outer) == pytest.approx((values[old] / 2, values[old] / 2 + 8.0), abs=0.01)
    assert (low[1] + size[1] / 2) * sign > 0  # left plate at +y, right at -y


def test_crown(hw1):
    """FR-10: a simple crown at the crown race joins both blade tops: a box 20 mm along
    the steering axis (top face at crown_race), 30 mm deep across it in the side plane,
    and fork_blade_spacing_crown + fork_blade_od wide in y. Expected bounding box by hand:
    tilted at the head angle, it is 30 sin(HTA) + 20 cos(HTA) in x, 30 cos(HTA) +
    20 sin(HTA) in z, centred 10 mm down the steering axis from crown_race."""
    frame, parts = hw1
    hta = math.radians(VALUES["head_angle"])
    width = VALUES["fork_blade_spacing_crown"] + VALUES["fork_blade_od"]
    low, size = _box(parts["crown"])
    assert size == pytest.approx((30 * math.sin(hta) + 20 * math.cos(hta), width,
                                  30 * math.cos(hta) + 20 * math.sin(hta)), abs=0.01)
    rx, ry, rz = frame.nodes["crown_race"]
    # The steering axis points up and back: (-cos HTA, 0, sin HTA); 10 mm down it.
    want = (rx + 10 * math.cos(hta), ry, rz - 10 * math.sin(hta))
    centre = tuple(lo + s / 2 for lo, s in zip(low, size))
    assert centre == pytest.approx(want, abs=0.01)


def _tube_solids(frame):
    """Every Frame tube before mitring (FR-8: a cylinder on its centre line)."""
    n = frame.nodes
    return {t.name: tube_solid(n[t.start], n[t.end], t.od, t.wall) for t in frame.tubes}


def test_tubes_on_centre_lines(hw1):
    """FR-8: every tube lies on its solved centre line: before mitring, its bounding-box
    centre is the midpoint of its start and end nodes; the uncut parts (head tube,
    steerer: PRD 6.3, 3D conventions) are those solids; and the left chainstay is on the
    rider's left (y > 0), which a mirrored heading would swap."""
    frame, parts = hw1
    tubes = _tube_solids(frame)
    for tube in frame.tubes:
        low, size = _box(tubes[tube.name])
        centre = [lo + s / 2 for lo, s in zip(low, size)]
        mid = [(a + b) / 2 for a, b in zip(frame.nodes[tube.start], frame.nodes[tube.end])]
        assert centre == pytest.approx(mid, abs=0.01), tube.name
    for name in ("head_tube", "steerer"):
        assert sum(_box(parts[name]), ()) == pytest.approx(sum(_box(tubes[name]), ()),
                                                           abs=1e-6), name
    low, size = _box(parts["chainstay_l"])
    assert low[1] + size[1] / 2 > 0


# --- FR-8: round tubes, hollow when a wall is given ---------------------------------------


@pytest.mark.parametrize("walls", ["default", "zero"])
def test_tube_volumes(walls):
    """FR-8: every tube is round at its OD along its solved centre line: before mitring
    its volume is pi/4 OD^2 L when the wall is 0 and pi/4 (OD^2 - (OD - 2 wall)^2) L
    otherwise (to the faceting tolerance). Uncut parts keep that volume; mitred ones lose
    some (PRD 6.3, 3D conventions)."""
    values = VALUES if walls == "default" else _no_walls(VALUES)
    frame = solve(values)
    tubes = _tube_solids(frame)
    parts = part_solids(frame, values)
    for tube in frame.tubes:
        length = math.dist(frame.nodes[tube.start], frame.nodes[tube.end])
        inner = tube.od - 2 * tube.wall if tube.wall > 0 else 0.0
        want = math.pi / 4 * (tube.od ** 2 - inner ** 2) * length
        uncut = _volume(tubes[tube.name])
        assert uncut == pytest.approx(want, rel=ROUND), tube.name
        if tube.name in ("head_tube", "steerer"):
            assert _volume(parts[tube.name]) == pytest.approx(uncut, rel=1e-9), tube.name
        else:
            assert _volume(parts[tube.name]) < uncut - 1, tube.name  # mm^3


def test_hollow():
    """FR-8: with the default walls the whole frame has less volume than with every
    wall 0 (solid tubes)."""
    hollow = _volume(frame_solid(solve(VALUES), VALUES))
    solid = _volume(frame_solid(solve(_no_walls(VALUES)), _no_walls(VALUES)))
    assert hollow < solid


# --- PRD 6.3, 3D conventions: mitres --------------------------------------------------------
#
# Probes: PythonSCAD's inside(point) on one part. Probe points sit in the middle of the
# tube wall (so neither the faceted outer surface nor the bore is near) and MARGIN from the
# receiver's true outer surface, well past the 48-facet sag (under 0.05 mm here).

MARGIN = 0.3  # mm
STEP = 0.25  # mm between samples along a tube
ANGLES = 12  # probe angles around a tube


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _unit(a):
    length = math.sqrt(_dot(a, a))
    return tuple(x / length for x in a)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _outside_cylinder(a, b, od):
    """Signed distance of a point outside the endless cylinder of diameter od on line a-b
    (negative inside): the receiver's outer solid, lengthened to clear the joint."""
    u = _unit(_sub(b, a))

    def clearance(p):
        d = _sub(p, a)
        along = _dot(d, u)
        return math.sqrt(max(_dot(d, d) - along * along, 0.0)) - od / 2
    return clearance


def _outside_crown(frame, values):
    """Signed distance (Chebyshev, enough for the sign) outside the crown box (FR-10):
    top face at the crown race, 20 mm down the steering axis, 30 mm deep in the side plane,
    fork_blade_spacing_crown + fork_blade_od wide."""
    n = frame.nodes
    up = _unit(_sub(n["head_tube_top"], n["head_tube_bottom"]))
    across = _cross((0.0, 1.0, 0.0), up)
    centre = tuple(c - 10 * u for c, u in zip(n["crown_race"], up))
    width = values["fork_blade_spacing_crown"] + values["fork_blade_od"]

    def clearance(p):
        d = _sub(p, centre)
        return max(abs(_dot(d, up)) - 10, abs(_dot(d, across)) - 15, abs(d[1]) - width / 2)
    return clearance


def _receivers(frame, values):
    """Receiver name -> clearance function (PRD 6.3: the BB shell is a cylinder of
    bb_shell_od along y through bb)."""
    n = frame.nodes
    bb = n["bb"]
    found = {"bb_shell": _outside_cylinder(bb, (bb[0], bb[1] + 1, bb[2]),
                                           values["bb_shell_od"]),
             "crown": _outside_crown(frame, values)}
    for tube in ("seat_tube", "top_tube", "head_tube"):
        t = next(t for t in frame.tubes if t.name == tube)
        found[tube] = _outside_cylinder(n[t.start], n[t.end], t.od)
    return found


def _joints(layout):
    """(tube, node at the joint, receiver) for every mitred joint (PRD 6.3)."""
    stays = "seat_tube" if layout == "diamond" else "top_tube"
    return [("seat_tube", "bb", "bb_shell"), ("down_tube", "bb", "bb_shell"),
            ("chainstay_l", "cs_bb_l", "bb_shell"), ("chainstay_r", "cs_bb_r", "bb_shell"),
            ("down_tube", "dt_ht", "head_tube"), ("top_tube", "tt_ht", "head_tube"),
            ("top_tube", "st_tt", "seat_tube"),
            ("seat_stay_l", "ss_top_l", stays), ("seat_stay_r", "ss_top_r", stays),
            ("fork_blade_l", "fork_crown_l", "crown"),
            ("fork_blade_r", "fork_crown_r", "crown")]


def _wall_point(frame, tube, near, s, angle, r=None):
    """The point mid-wall (or `r` from the axis), `s` mm from the `near` end along the
    tube, at `angle` around its axis."""
    n = frame.nodes
    far = n[tube.end] if near == tube.start else n[tube.start]
    axis = _unit(_sub(far, n[near]))
    side = _unit(_cross(axis, (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0)))
    other = _cross(axis, side)
    if r is None:
        r = tube.od / 2 - tube.wall / 2 if tube.wall > 0 else tube.od / 4
    return tuple(c + s * a + r * (math.cos(angle) * e1 + math.sin(angle) * e2)
                 for c, a, e1, e2 in zip(n[near], axis, side, other))


_MODELS = {}


def _model(layout, **changes):
    """(frame, values, parts) for the PRD 5.2 defaults with `layout` (cached)."""
    key = (layout, tuple(sorted(changes.items())))
    if key not in _MODELS:

        values = dict(defaults(), layout=layout, **changes)
        frame = solve(values)
        _MODELS[key] = frame, values, part_solids(frame, values)
    return _MODELS[key]


@pytest.mark.parametrize("layout", ["diamond", "hellenic"])
@pytest.mark.parametrize("joint", range(11), ids=lambda i: _joints("diamond")[i][0] + "@"
                         + _joints("diamond")[i][1])
def test_mitre(layout, joint):
    """PRD 6.3, 3D conventions: each listed tube end is cut by its receiver's outer solid
    (the BB shell, head tube, seat tube, the top tube for Hellenic seat stays, the crown box
    for the fork blades). Around the tube, the last mid-wall point inside the receiver
    (by MARGIN) has no material, and the first one past it outside the receiver keeps its
    material. At least one angle reaches into the receiver, so the check is not empty."""
    frame, values, parts = _model(layout)
    name, near, receiver = _joints(layout)[joint]
    tube = next(t for t in frame.tubes if t.name == name)
    clearance = _receivers(frame, values)[receiver]
    part = parts[name]
    half = math.dist(frame.nodes[tube.start], frame.nodes[tube.end]) / 2
    cut = 0
    for k in range(ANGLES):
        angle = 2 * math.pi * k / ANGLES
        points = [_wall_point(frame, tube, near, STEP * (i + 1), angle)
                  for i in range(int(half / STEP))]
        inside = [i for i, p in enumerate(points) if clearance(p) < -MARGIN]
        start = inside[-1] + 1 if inside else 0
        outside = next(p for p in points[start:] if clearance(p) > MARGIN)
        if inside:
            cut += 1
            assert not part.inside(list(points[inside[-1]])), (name, near, k)
        assert part.inside(list(outside)), (name, near, k)
    assert cut > 0, (name, near)


@pytest.mark.parametrize("layout", ["diamond", "hellenic"])
@pytest.mark.parametrize("stay", ["seat_stay_l", "seat_stay_r"])
def test_seat_stay_top_capped(layout, stay):
    """PRD 6.3, 3D conventions: seat stay tops are capped: the bore stops one wall
    thickness short of the top node. Half a wall in from the top end, halfway out from the
    centre on the side away from the receiver (outside it by MARGIN, so not mitred away),
    there is material where an open tube has its bore; one wall plus 1 mm in, the bore is
    there again."""
    frame, values, parts = _model(layout)
    tube = next(t for t in frame.tubes if t.name == stay)
    clearance = _receivers(frame, values)["seat_tube" if layout == "diamond" else "top_tube"]
    r = (tube.od / 2 - tube.wall) / 2
    angle = max((2 * math.pi * k / ANGLES for k in range(ANGLES)),
                key=lambda a: clearance(_wall_point(frame, tube, tube.start, 0, a, r)))
    cap = _wall_point(frame, tube, tube.start, tube.wall / 2, angle, r)
    bore = _wall_point(frame, tube, tube.start, tube.wall + 1, angle, r)
    assert tube.wall > 0 and min(clearance(cap), clearance(bore)) > MARGIN
    open_tube = _tube_solids(frame)[stay]
    assert not open_tube.inside(list(cap))
    assert parts[stay].inside(list(cap))
    assert not parts[stay].inside(list(bore))


@pytest.mark.parametrize("layout", ["diamond", "hellenic"])
@pytest.mark.parametrize("stay", ["seat_stay_l", "seat_stay_r"])
def test_seat_stay_dropout_end_open(layout, stay):
    """PRD 6.3, 3D conventions: the seat stay's dropout end keeps its open bore: 0.5 mm in
    from that end there is no material on the axis, and the wall is there."""
    frame, _, parts = _model(layout)
    tube = next(t for t in frame.tubes if t.name == stay)
    axis = _wall_point(frame, tube, tube.end, 0.5, 0, r=0)
    wall = _wall_point(frame, tube, tube.end, 0.5, 0)
    assert not parts[stay].inside(list(axis))
    assert parts[stay].inside(list(wall))


@pytest.mark.parametrize("inset, reaches", [(-3.27, True), (0.5, False), (5.0, False)],
                         ids=["overhang", "default", "inside"])
def test_chainstays_clear_of_bb_shell_ends(inset, reaches):
    """PRD 6.3, 3D conventions; FR-5: no chainstay material lies within the BB shell radius
    beyond the shell's end faces (the visible defect of unmitred chainstays). What keeps
    that region clear depends on the chainstay inset at the shell face (FR-5):
    - overhang, cs_inset_bb -3.27 (about the old 48 mm spacing at the BB): the uncut
      chainstay reaches into the region, so the probe grid hits it and the check is not
      empty; the mitre to the shell's lengthened cylinder clears it;
    - the default 0.5 (PRD 5.2) and 5.0: the joint sits inside the face plane, so not even
      the uncut chainstay reaches the region; it is clear by placement, with nothing to
      cut there."""
    frame, values, parts = _model("diamond", cs_inset_bb=inset)
    radius = values["bb_shell_od"] / 2 - MARGIN
    end = values["bb_shell_width"] / 2
    uncut = _tube_solids(frame)
    hits = 0
    for name, sign in (("chainstay_l", 1), ("chainstay_r", -1)):
        for i in range(24):
            y = sign * (end + 0.25 + 0.5 * i)
            for k in range(16):
                angle = 2 * math.pi * k / 16
                for r in (radius / 3, 2 * radius / 3, radius):
                    p = [r * math.cos(angle), y, r * math.sin(angle)]
                    hits += uncut[name].inside(p)
                    assert not parts[name].inside(p), (name, p)
    assert (hits > 0) == reaches, hits


def test_overhanging_chainstay_follows_the_shell():
    """FR-5 (3D bullet), PRD 6.3 3D conventions: an overhanging chainstay is shown as
    mitred, not trimmed: past the shell's face plane its end follows the shell's round, as
    brazed. At cs_inset_bb -3.27, mid-wall points of each chainstay near the BB that lie
    past the face plane (by MARGIN) have no material inside the shell's lengthened
    cylinder (by MARGIN) and keep their material just outside it (within 2 mm), so nothing
    is cut flush at the face. And the stay's volume equals that of its tube minus only the
    shell's cylinder, lengthened along y: no other cut is made."""
    frame, values, parts = _model("diamond", cs_inset_bb=-3.27)
    n = frame.nodes
    bb = n["bb"]
    end = values["bb_shell_width"] / 2
    uncut = _tube_solids(frame)
    for name, near, sign in (("chainstay_l", "cs_bb_l", 1), ("chainstay_r", "cs_bb_r", -1)):
        tube = next(t for t in frame.tubes if t.name == name)
        assert near == tube.start
        inside, outside = [], []
        for i in range(300):  # 0.1 mm steps over the first 30 mm, all in the near half
            for k in range(ANGLES * 4):
                p = _wall_point(frame, tube, near, 0.1 * i, 2 * math.pi * k / (ANGLES * 4))
                if sign * (p[1] - bb[1]) - end <= MARGIN:
                    continue  # not past the face plane
                # Outside the shell's cylinder (an axis along y through bb), by hand.
                c = math.hypot(p[0] - bb[0], p[2] - bb[2]) - values["bb_shell_od"] / 2
                if c < -MARGIN:
                    inside.append(p)
                elif MARGIN < c < 2.0:
                    outside.append(p)
        assert inside and outside, (name, len(inside), len(outside))
        assert not any(parts[name].inside(list(p)) for p in inside), name
        assert all(parts[name].inside(list(p)) for p in outside), name
        length = math.dist(n[tube.start], n[tube.end])
        half = values["bb_shell_width"] / 2
        shell = solids._rod((bb[0], bb[1] - half, bb[2]), (bb[0], bb[1] + half, bb[2]),
                            values["bb_shell_od"], beyond=length)
        mitred = uncut[name] - shell
        assert _volume(parts[name]) == pytest.approx(_volume(mitred), rel=1e-6), name
        assert _volume(mitred) < _volume(uncut[name]) - 1, name  # the mitre does cut


@pytest.mark.parametrize("layout, changes", [
    ("diamond", {}), ("hellenic", {}), ("diamond", {"seat_tube_extension": 200.0})])
def test_mitre_only_at_joint(layout, changes):
    """PRD 6.3, 3D conventions: a mitre removes only what lies inside its receiver: every
    mid-wall point of a mitred tube outside all its receivers (by MARGIN) keeps its
    material along the whole tube, e.g. the top tube past the seat tube and its extension
    (also with a 200 mm extension, so the seat tube runs far above the joint)."""
    frame, values, parts = _model(layout, **changes)
    receivers = _receivers(frame, values)
    joints = _joints(layout)
    for name in {j[0] for j in joints}:
        tube = next(t for t in frame.tubes if t.name == name)
        cuts = [receivers[r] for t, _, r in joints if t == name]
        length = math.dist(frame.nodes[tube.start], frame.nodes[tube.end])
        for i in range(1, int(length / 10)):
            for k in range(6):
                p = _wall_point(frame, tube, tube.start, 10 * i, 2 * math.pi * k / 6)
                if all(c(p) > MARGIN for c in cuts):
                    assert parts[name].inside(list(p)), (name, 10 * i, k)


@pytest.mark.parametrize("layout", ["diamond", "hellenic"])
def test_export_defaults(layout, tmp_path):
    """FR-12, PRD 6.3: the mitred default frame of each layout writes an STL that passes
    the STL check."""
    _, values, _ = _model(layout)
    path = tmp_path / f"{layout}.stl"
    export_stl(solve(values), values, path)
    check_stl(path)


# --- FR-12, FR-16: STL export -------------------------------------------------------------


def test_export_hw1(tmp_path):
    """FR-8 to FR-12: the HW-1 STL is written and passes the STL check; its x extent runs
    from the rear plate's rear edge to the front plate's front edge, from the hand-worked
    axle positions (within 1 mm)."""
    path = tmp_path / "HW-1.stl"
    export_stl(solve(VALUES), VALUES, path)
    check_stl(path)
    xs = [v[0] for v in _stl_vertices(path)]
    rear_x = HW1["nodes"]["rear_axle"][0] - PLATE_LENGTH / 2
    front_x = HW1["nodes"]["front_axle"][0] + PLATE_LENGTH / 2
    assert (min(xs), max(xs)) == pytest.approx((rear_x, front_x), abs=1.0)
    assert sorted(os.listdir(tmp_path)) == ["HW-1.stl"]  # no temp file left behind


def test_stl_bytes_built_in_memory(tmp_path):
    """FR-12, FR-16: the STL is rendered to checked bytes before any
    output is written; its scratch folder is removed and nothing is left behind."""
    data = solids.stl_bytes(solve(VALUES), VALUES, tmp_path)
    assert os.listdir(tmp_path) == []
    path = tmp_path / "copy.stl"
    path.write_bytes(data)
    check_stl(path)


def test_stl_bytes_silent_failure_is_error(tmp_path, monkeypatch):
    """FR-12: an export that writes nothing is an OutputError while building, and no
    scratch file is left behind."""
    monkeypatch.setattr(solids, "export", lambda *args, **kwargs: None)
    with pytest.raises(OutputError):
        solids.stl_bytes(solve(VALUES), VALUES, tmp_path)
    assert os.listdir(tmp_path) == []


def test_export_replaces_old(tmp_path):
    """FR-16: a good export replaces the previous file of the same name."""
    path = tmp_path / "HW-1.stl"
    path.write_bytes(b"old")
    export_stl(solve(VALUES), VALUES, path)
    check_stl(path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores a read-only folder's mode")
def test_export_failure_keeps_old(tmp_path):
    """FR-16: when the folder is read-only the export raises
    OSError and the old STL is left intact."""
    path = tmp_path / "HW-1.stl"
    path.write_bytes(b"old stl")
    tmp_path.chmod(0o555)
    try:
        with pytest.raises(OSError):
            export_stl(solve(VALUES), VALUES, path)
    finally:
        tmp_path.chmod(0o755)
    assert path.read_bytes() == b"old stl"
    assert sorted(os.listdir(tmp_path)) == ["HW-1.stl"]


def test_export_silent_failure_is_error(tmp_path, monkeypatch):
    """FR-12, FR-16: PythonSCAD's export() reports failure only on stderr; an export that
    writes nothing is an OutputError and the old STL is left intact."""
    path = tmp_path / "HW-1.stl"
    path.write_bytes(b"old stl")
    monkeypatch.setattr(solids, "export", lambda *args, **kwargs: None)
    with pytest.raises(OutputError):
        export_stl(solve(VALUES), VALUES, path)
    assert path.read_bytes() == b"old stl"
    assert sorted(os.listdir(tmp_path)) == ["HW-1.stl"]
