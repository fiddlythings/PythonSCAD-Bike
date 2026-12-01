"""Validation and error reporting (PRD FR-5, FR-15c)."""

import pytest

from scadbike.model import Frame
from scadbike.params import PARAMS, defaults
from scadbike.validate import Problem, check, safe_name, validate


def _problems(**overrides):
    values = defaults()
    values.update(overrides)
    frame, problems = check(values)
    assert frame is None
    return problems


def _assert_names(problems, *names):
    assert any(set(p.params) == set(names) and len(p.params) == len(names)
               for p in problems), problems
    assert all(isinstance(p, Problem) and p.message for p in problems)


def test_valid_defaults():
    """FR-5: valid input gives a Frame and no problems (both layouts)."""
    for layout in ("diamond", "hellenic"):
        frame, problems = check(dict(defaults(), layout=layout))
        assert problems == []
        assert isinstance(frame, Frame)


def test_non_positive_length():
    """FR-5: non-positive lengths are invalid."""
    _assert_names(_problems(chainstay_length=0), "chainstay_length")


def test_non_positive_diameter():
    """FR-5: non-positive diameters are invalid."""
    _assert_names(_problems(seat_tube_od=0), "seat_tube_od")


def test_wall_too_thick():
    """FR-5: wall >= OD/2 is invalid."""
    _assert_names(_problems(top_tube_od=10, top_tube_wall=5), "top_tube_wall", "top_tube_od")


@pytest.mark.parametrize("angle", [44, 90])
def test_angle_out_of_range(angle):
    """FR-5: angles outside 45-89 degrees are invalid."""
    _assert_names(_problems(head_angle=angle), "head_angle")


def test_no_front_end_solution():
    """FR-5: no real solution in 5.3 step 5 is invalid."""
    _assert_names(_problems(top_tube_length=30), "top_tube_length", "head_tube_length",
                  "seat_tube_length")


def test_bb_drop_not_less_than_chainstay():
    """FR-5: bb_drop >= chainstay_length is invalid."""
    _assert_names(_problems(chainstay_length=150, bb_drop=150), "bb_drop", "chainstay_length")


def test_top_tube_head_offset_outside_tube():
    """FR-5: an offset that places an intersection outside its tube is invalid."""
    _assert_names(_problems(top_tube_head_offset=141), "top_tube_head_offset",
                  "head_tube_length")


def test_seat_stay_offset_below_bb():
    """FR-5: a diamond seat stay offset past the BB is outside the seat tube."""
    _assert_names(_problems(seat_tube_length=300, seat_stay_offset=290), "seat_stay_offset", "seat_tube_length",
                  "seat_tube_extension")


def test_hellenic_offset_outside_top_tube():
    """FR-5: a Hellenic offset longer than the top tube is invalid."""
    _assert_names(_problems(layout="hellenic", top_tube_length=250, hellenic_offset=280),
                  "hellenic_offset",
                  "top_tube_length")


def test_hellenic_cannot_clear_seat_tube():
    """FR-5: Hellenic spacing at the junction < seat tube OD + seat stay OD."""
    _assert_names(_problems(layout="hellenic", ss_spacing_top=40), "ss_spacing_top",
                  "seat_tube_od", "seat_stay_od")


def test_diamond_ignores_hellenic_only_checks():
    """FR-5: Hellenic-only rules do not apply to a diamond frame."""
    values = dict(defaults(), ss_spacing_top=40, top_tube_length=250, hellenic_offset=280)
    _, problems = check(values)
    assert not any("hellenic_offset" in p.params or "ss_spacing_top" in p.params
                   for p in problems)
    frame, problems = check(dict(defaults(), ss_spacing_top=40, hellenic_offset=280))
    assert problems == [] and frame is not None


def test_chainstay_spacing_exceeds_bb_shell():
    """FR-5: chainstay spacing at the BB exceeding the shell width is invalid."""
    _assert_names(_problems(cs_spacing_bb=70), "cs_spacing_bb", "bb_shell_width")


def test_front_axle_too_close_to_bb():
    """FR-5: front axle not ahead of BB by > front wheel radius."""
    problems = _problems(top_tube_length=40)
    _assert_names(problems, "top_tube_length", "head_tube_length", "head_angle", "fork_length",
                  "fork_rake", "front_wheel_radius")
    assert len(problems) == 1


@pytest.mark.parametrize("name", ["", "_", "///", "  ", "ééé"])
def test_design_name_unusable(name):
    """FR-15c: a name empty or only '_' after sanitising is invalid; the message states
    the rule: only ASCII letters or digits (and '-', '_') survive in file names ("ééé"
    has letters, but not ASCII ones)."""
    problems = _problems(design_name=name)
    assert [p.params for p in problems] == [("design_name",)]
    assert "ASCII letters or digits" in problems[0].message


def test_design_name_dash_is_usable():
    """FR-15c: "-" survives sanitising, so a name of only '-' is usable."""
    frame, problems = check(dict(defaults(), design_name="-"))
    assert problems == [] and frame is not None


def test_safe_name():
    """FR-15c: every character but letters, digits, '-' and '_' becomes '_'."""
    assert safe_name("My bike/v2.1-a_b") == "My_bike_v2_1-a_b"
    assert safe_name("///") == "___"


def test_all_problems_collected():
    """FR-5: every problem is reported in one pass."""
    values = dict(defaults(), chainstay_length=0, seat_tube_od=0, head_angle=90)
    frame, problems = check(values)
    assert frame is None and len(problems) == 3
    assert len(validate(values)) == 3


@pytest.mark.parametrize("name,bad", [
    ("seat_angle", float("nan")), ("seat_angle", float("inf")),
    ("seat_angle", True), ("seat_angle", "73"), ("layout", "tandem"), ("layout", 3),
    ("design_name", 5), ("top_tube_length", 5000), ("seat_angle", 10**400),
])
def test_every_parameter_checked_against_its_param(name, bad):
    """FR-5: type, finiteness, range and choices are enforced for every input."""
    problems = _problems(**{name: bad})
    assert [p.params for p in problems] == [(name,)]


def test_missing_parameter():
    """FR-5: a missing input is reported by name, not raised."""
    values = defaults()
    del values["bb_drop"]
    frame, problems = check(values)
    assert frame is None and [p.params for p in problems] == [("bb_drop",)]


def test_defaults_valid():
    """FR-5: the defaults pass validation."""
    assert validate(defaults()) == []


@pytest.mark.parametrize("param", [p for p in PARAMS if isinstance(p.default, float)],
                         ids=lambda p: p.name)
def test_every_numeric_param_range_enforced(param):
    """FR-5: just below the minimum and just above the maximum name exactly that param."""
    for bad in (param.minimum - 0.01, param.maximum + 0.01):
        problems = validate(dict(defaults(), **{param.name: bad}))
        assert [p.params for p in problems] == [(param.name,)]


def test_down_tube_head_offset_outside_head_tube():
    """FR-5: a down tube offset beyond the head tube is outside its tube."""
    _assert_names(_problems(down_tube_head_offset=141), "down_tube_head_offset",
                  "head_tube_length")


@pytest.mark.parametrize("name,bad", [("top_tube_wall", 14.3), ("bb_drop", 420),
                                      ("hellenic_offset", 560)])
def test_out_of_range_values_named(name, bad):
    """FR-5: out-of-range values are each reported by parameter name."""
    assert [p.params for p in _problems(**{name: bad})] == [(name,)]


def test_seat_stay_offset_out_of_range_named():
    """FR-5: 600 is out of range and reported by name."""
    assert [p.params for p in _problems(seat_stay_offset=600)] == [("seat_stay_offset",)]


def _only(problems, *names):
    """Exactly one problem, naming exactly `names`."""
    assert [set(p.params) for p in problems] == [set(names)], problems
    assert len(problems[0].params) == len(names)


def test_head_tube_joints_crossed():
    """FR-5: top_tube_head_offset + down_tube_head_offset >=
    head_tube_length is invalid (the top tube would join at or below the down tube),
    reported against all three. 50 + 50 on a 100 mm head tube is the boundary."""
    _only(_problems(head_tube_length=100, top_tube_head_offset=50, down_tube_head_offset=50),
          "top_tube_head_offset", "down_tube_head_offset", "head_tube_length")
    _only(_problems(head_tube_length=100, top_tube_head_offset=70, down_tube_head_offset=60),
          "top_tube_head_offset", "down_tube_head_offset", "head_tube_length")


def test_head_tube_joints_just_apart():
    """FR-5: 50 + 49.99 on a 100 mm head tube leaves the joints apart: valid."""
    frame, problems = check(dict(defaults(), head_tube_length=100, top_tube_head_offset=50,
                                 down_tube_head_offset=49.99))
    assert problems == [] and frame is not None


@pytest.mark.parametrize("stay", ["cs_spacing_dropout", "ss_spacing_dropout"])
@pytest.mark.parametrize("spacing", [134.99, 147.01, 60, 200])
def test_stay_end_off_plate(stay, spacing):
    """FR-5, FR-11: a rear stay dropout end (spacing / 2) outside
    its plate, [rear_old / 2, rear_old / 2 + dropout_thickness], is invalid, reported
    against that spacing, rear_old and dropout_thickness. Defaults 135 and 6 give the
    plate 67.5 to 73.5, so the spacing must be 135 to 147."""
    _only(_problems(**{stay: spacing}), stay, "rear_old", "dropout_thickness")


@pytest.mark.parametrize("cs, ss", [(135, 147), (147, 135), (141, 141)])
def test_stay_ends_on_plate(cs, ss):
    """FR-5, FR-11: stay ends on the inner face, the outer face or the mid-plane are
    valid (rear_old 135, dropout_thickness 6)."""
    frame, problems = check(dict(defaults(), cs_spacing_dropout=cs, ss_spacing_dropout=ss))
    assert problems == [] and frame is not None


def test_stay_end_rule_follows_old_and_thickness():
    """FR-5: the plate moves with rear_old and dropout_thickness: rear_old 120 and
    thickness 10 put the plate at 60 to 70, so the default spacing 141 (70.5) is off it
    for both stays, and 140 (70) is on it."""
    problems = _problems(rear_old=120, dropout_thickness=10)
    assert sorted(p.params[0] for p in problems) == ["cs_spacing_dropout",
                                                     "ss_spacing_dropout"]
    frame, problems = check(dict(defaults(), rear_old=120, dropout_thickness=10,
                                 cs_spacing_dropout=140, ss_spacing_dropout=120))
    assert problems == [] and frame is not None
