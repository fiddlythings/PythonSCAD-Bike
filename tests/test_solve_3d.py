# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""3D solver tests: layouts, rear triangle and fork (PRD 5.4)."""

import math

import pytest

from data.reference_frames import HW1, HW2
from scadbike import dropouts
from scadbike.bb_joint import INSET_PARAMS, chainstay_inset
from scadbike.layouts import along
from scadbike.model import Vec3
from scadbike.params import defaults
from scadbike.solve import SolveError, solve

PAIRED = ("cs_bb", "cs_dropout", "ss_top", "ss_dropout", "fork_crown", "fork_dropout")


def test_hw1_diamond_stays():
    """PRD 5.4: HW-1 diamond seat stay junction, chainstay spacing at the BB, chainstay and
    seat stay lengths."""
    f = solve(HW1["values"])
    x, z = HW1["seat_stay_junction"]
    assert f.nodes["ss_top"] == pytest.approx((x, 0.0, z), abs=0.01)
    assert f.numbers["cs_spacing_bb"] == pytest.approx(HW1["cs_spacing_bb"], abs=0.01)
    assert f.numbers["tube_length:chainstay_l"] == pytest.approx(HW1["chainstay_length_3d"],
                                                                 abs=0.01)
    assert f.numbers["tube_length:seat_stay_l"] == pytest.approx(HW1["seat_stay_length_3d"], abs=0.01)


def test_hw2_hellenic_stays():
    """FR-2, PRD 5.4: HW-2 Hellenic seat stay junction and seat stay length."""
    f = solve(HW2["values"])
    x, z = HW2["seat_stay_junction"]
    assert f.layout == "hellenic"
    assert f.nodes["ss_top"] == pytest.approx((x, 0.0, z), abs=0.01)
    assert f.numbers["tube_length:seat_stay_l"] == pytest.approx(HW2["seat_stay_length_3d"], abs=0.01)
    assert f.numbers["cs_spacing_bb"] == pytest.approx(HW2["cs_spacing_bb"], abs=0.01)
    assert f.numbers["tube_length:chainstay_l"] == pytest.approx(HW2["chainstay_length_3d"],
                                                                 abs=0.01)


def test_layout_independence():
    """Reference-frames Hellenic coverage: same inputs, only layout changed, differ only
    in the seat stays."""
    d = solve(HW1["values"])
    h = solve(dict(HW1["values"], layout="hellenic"))
    assert d.layout != h.layout
    assert d.nodes.keys() == h.nodes.keys()
    for name in d.nodes:
        if not name.startswith("ss_top"):
            assert d.nodes[name] == pytest.approx(h.nodes[name]), name
    assert d.numbers.keys() == h.numbers.keys()
    for key in d.numbers:
        if not key.startswith("tube_length:seat_stay"):
            assert d.numbers[key] == pytest.approx(h.numbers[key]), key
    assert d.numbers["tube_length:seat_stay_l"] != pytest.approx(
        h.numbers["tube_length:seat_stay_l"])


@pytest.mark.parametrize("values", [HW1["values"], HW2["values"]])
def test_mirrored(values):
    """PRD 5.4: left (+y) nodes mirror right nodes; tube lengths agree."""
    f = solve(values)
    for base in PAIRED:
        lx, ly, lz = f.nodes[f"{base}_l"]
        assert f.nodes[f"{base}_r"] == (lx, -ly, lz)
        assert ly > 0
    for tube in ("chainstay", "seat_stay", "fork_blade"):
        assert f.numbers[f"tube_length:{tube}_l"] == f.numbers[f"tube_length:{tube}_r"]


def test_fork_blades_raked_at_crown():
    """FR-11, PRD 5.4: fork blades run from the crown spacing to the front plate
    mid-plane, y = +-(front_old / 2 + dropout_thickness / 2): HW-1 (front_old 94,
    thickness 6) gives y = 50.0 (specs/reference-frames.md, HW note)."""
    f = solve(HW1["values"])
    assert f.nodes["fork_crown_l"] == pytest.approx((437.728, 35.0, 405.373), abs=0.01)
    assert f.nodes["fork_dropout_l"] == pytest.approx((594.013, 50.0, 70.0), abs=0.01)
    assert f.nodes["fork_dropout_r"] == pytest.approx((594.013, -50.0, 70.0), abs=0.01)


def test_fork_dropout_on_plate_mid_plane():
    """FR-11: with front_old 100 and dropout_thickness 10 the blade ends are at
    y = +-(100 / 2 + 10 / 2) = +-55, by hand."""
    f = solve(dict(HW1["values"], front_old=100.0, dropout_thickness=10.0))
    assert f.nodes["fork_dropout_l"][1] == pytest.approx(55.0, abs=1e-9)
    assert f.nodes["fork_dropout_r"][1] == pytest.approx(-55.0, abs=1e-9)


def test_plate_faces():
    """FR-11: the left plate's inner face is at y = O.L.D./2 and its outer face
    dropout_thickness further out; its mid-plane halfway (135, 6 -> 67.5, 73.5, 70.5)."""
    assert dropouts.plate_faces(135.0, 6.0) == (67.5, 73.5)
    assert dropouts.plate_mid(135.0, 6.0) == 70.5


def test_spacings():
    """PRD 5.4: stay end nodes sit at y = +/- spacing / 2; at the BB the spacing is the
    derived number cs_spacing_bb (PRD 5.3)."""
    values = HW1["values"]
    f = solve(values)
    spacings = {"cs_bb": f.numbers["cs_spacing_bb"]}
    for base, param in (("cs_dropout", "cs_spacing_dropout"), ("ss_top", "ss_spacing_top"),
                        ("ss_dropout", "ss_spacing_dropout")):
        spacings[base] = values[param]
    for base, spacing in spacings.items():
        assert f.nodes[f"{base}_l"][1] == spacing / 2, base
        assert f.nodes[f"{base}_r"][1] == -spacing / 2, base


def test_default_chainstay_spacing_at_bb():
    """FR-5, PRD 5.3/5.4: with the defaults (cs_inset_bb 0.5, cs_spacing_dropout 141) the
    derived spacing at the BB is about 40 mm (independent measurement: 40.0747), and the
    chainstay BB ends sit at y = +-spacing / 2."""
    f = solve(defaults())
    spacing = f.numbers["cs_spacing_bb"]
    assert spacing == pytest.approx(40.0747, abs=0.01)
    assert f.nodes["cs_bb_l"] == (0.0, spacing / 2, 0.0)
    assert f.nodes["cs_bb_r"] == (0.0, -spacing / 2, 0.0)


@pytest.mark.parametrize("values", [HW1["values"], defaults()], ids=["HW-1", "defaults"])
def test_derived_spacing_gives_the_inset(values):
    """PRD 5.4: the derived spacing is the one at which the chainstay's joint lies
    cs_inset_bb inside the shell face, to 1e-4 mm (bb_joint.chainstay_inset, checked
    against independent measurements in test_bb_joint)."""
    f = solve(values)
    inset = chainstay_inset(
        f.numbers["cs_spacing_bb"], bb=f.nodes["bb"], rear_axle=f.nodes["rear_axle"],
        cs_spacing_dropout=values["cs_spacing_dropout"], chainstay_od=values["chainstay_od"],
        bb_shell_od=values["bb_shell_od"], bb_shell_width=values["bb_shell_width"])
    assert inset == pytest.approx(values["cs_inset_bb"], abs=1e-4)


def test_unreachable_inset_is_a_solve_error():
    """PRD 5.4, FR-5: an inset no spacing reaches is a SolveError naming the inset inputs
    and the inputs that set the chainstays' splay, not a crash (validate.check turns it into
    a Problem)."""
    with pytest.raises(SolveError) as e:
        solve(dict(defaults(), cs_inset_bb=30.0))
    assert e.value.params == INSET_PARAMS + ("chainstay_length", "bb_drop")


def test_tubes_and_steerer():
    """PRD 5.4: tubes added, node references, sizes, steerer from crown race upward."""
    values = HW1["values"]
    f = solve(values)
    tubes = {t.name: t for t in f.tubes}
    assert set(tubes) - {"top_tube", "down_tube", "seat_tube", "head_tube"} == {
        "chainstay_l", "chainstay_r", "seat_stay_l", "seat_stay_r",
        "fork_blade_l", "fork_blade_r", "steerer"}
    for t in f.tubes:
        assert t.start in f.nodes and t.end in f.nodes
        assert f.numbers[f"tube_length:{t.name}"] > 0
    st = tubes["steerer"]
    assert (st.start, st.end) == ("crown_race", "steerer_top")
    assert (st.od, st.wall) == (values["steerer_od"], values["steerer_wall"])
    cr, ht, top = (f.nodes[n] for n in ("crown_race", "head_tube_top", "steerer_top"))
    assert top[1] == 0.0
    expected = math.dist(cr, ht) + values["steerer_length_above"]
    assert f.numbers["tube_length:steerer"] == pytest.approx(expected, abs=0.01)
    assert math.dist(cr, top) == pytest.approx(expected, abs=0.01)
    assert top[2] > ht[2] and top[0] < ht[0]


def test_unknown_layout():
    """PRD 5.3/5.4: an unknown layout is a SolveError naming `layout`."""
    with pytest.raises(SolveError) as e:
        solve(dict(HW1["values"], layout="recumbent"))
    assert e.value.params == ("layout",)


@pytest.mark.parametrize("layout", ["diamond", "hellenic"])
def test_seat_tube_extension_equals_length(layout):
    """PRD 5.3: st_tt on the BB (zero centre-to-centre) is a SolveError, not a crash."""
    values = dict(HW1["values"], layout=layout, seat_tube_extension=540.0)
    with pytest.raises(SolveError) as e:
        solve(values)
    assert e.value.params == ("seat_tube_length", "seat_tube_extension")


def test_along_zero_length_segment():
    """PRD 5.4: a zero-length reference segment raises SolveError naming the inputs."""
    p: Vec3 = (1.0, 0.0, 2.0)
    with pytest.raises(SolveError) as e:
        along(p, p, 5.0, ("head_tube_length", "lower_stack"))
    assert e.value.params == ("head_tube_length", "lower_stack")
