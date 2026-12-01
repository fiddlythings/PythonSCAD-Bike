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
from scadbike.solve import solve
from scadbike_3d import solids
from scadbike_3d.solids import export_stl, frame_solid, part_solids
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


def test_tubes_on_centre_lines(hw1):
    """FR-8: every tube lies on its solved centre line: its bounding-box centre is the
    midpoint of its start and end nodes, and the left chainstay is on the rider's left
    (y > 0), which a mirrored heading would swap."""
    frame, parts = hw1
    for tube in frame.tubes:
        low, size = _box(parts[tube.name])
        centre = [lo + s / 2 for lo, s in zip(low, size)]
        mid = [(a + b) / 2 for a, b in zip(frame.nodes[tube.start], frame.nodes[tube.end])]
        assert centre == pytest.approx(mid, abs=0.01), tube.name
    low, size = _box(parts["chainstay_l"])
    assert low[1] + size[1] / 2 > 0


# --- FR-8: round tubes, hollow when a wall is given ---------------------------------------


@pytest.mark.parametrize("walls", ["default", "zero"])
def test_tube_volumes(walls):
    """FR-8: every tube is round at its OD along its solved centre line: its volume is
    pi/4 OD^2 L when the wall is 0 and pi/4 (OD^2 - (OD - 2 wall)^2) L otherwise (to the
    faceting tolerance)."""
    values = VALUES if walls == "default" else _no_walls(VALUES)
    frame = solve(values)
    parts = part_solids(frame, values)
    for tube in frame.tubes:
        length = math.dist(frame.nodes[tube.start], frame.nodes[tube.end])
        inner = tube.od - 2 * tube.wall if tube.wall > 0 else 0.0
        want = math.pi / 4 * (tube.od ** 2 - inner ** 2) * length
        assert _volume(parts[tube.name]) == pytest.approx(want, rel=ROUND), tube.name


def test_hollow():
    """FR-8: with the default walls the whole frame has less volume than with every
    wall 0 (solid tubes)."""
    hollow = _volume(frame_solid(solve(VALUES), VALUES))
    solid = _volume(frame_solid(solve(_no_walls(VALUES)), _no_walls(VALUES)))
    assert hollow < solid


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
