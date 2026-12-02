# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""PDF page 3, rear triangle: FR-17, FR-19, FR-20, FR-21, FR-22.

Page 3 holds a top-down plan (model x -> x, y -> y) and true-length views of the left
chainstay and left seat stay, each drawn in the vertical plane through the stay. Lengths
and angles are read back from page 3's own content stream (pt -> mm with 72/25.4) and text
with Poppler (tests/pdf_tools.py). Expected values come from the hand-worked examples in
tests/data/reference_frames.py and the design inputs, not from the drawing code.
"""

import math
import re
from pathlib import Path

import pdf_tools
import pytest

from data.reference_frames import HW1, HW2
from scadbike import __version__
from scadbike.drawing.sheet import make_pdf
from scadbike.outputs import check_pdf
from scadbike.solve import solve
from scadbike.validate import check
from test_side_page import CASES as SIDE_CASES
from test_side_page import check_breaks, check_dimension_text, dim_labels, label_quads

PT = 72 / 25.4
TODAY = "2026-12-01"
OUT = Path(__file__).resolve().parent.parent / "tmp" / "test-output"
WIDTH_PT = {"outline": 0.35 * PT, "centre": 0.25 * PT, "dim": 0.18 * PT}  # FR-21

# Page-1 cases plus range ends (PRD 5.2) that change the rear page's shape: narrow and
# wide spacings, the narrowest and widest O.L.D., the thickest dropout, the widest shell, a seat stay
# junction close to the BB (diamond) and at both ends of the top tube (Hellenic).
CASES = dict(SIDE_CASES)
for _name, _base, _changes in (
        ("ss_spacing_top=10", "HW-1", {"ss_spacing_top": 10.0}),
        # FR-5: the widest spacing whose stays still overlap the seat tube by 1 mm, with
        # both ODs at their range end (60 + 60 - 2).
        ("ss_spacing_top=118", "HW-1", {"ss_spacing_top": 118.0, "seat_tube_od": 60.0,
                                        "seat_stay_od": 60.0}),
        # PRD 5.4: the largest reachable inset (9.29 with HW-1's stays, which touch at
        # 9.295), so the narrowest chainstay spacing at the BB, about 22.2.
        ("cs_inset_bb=9.29", "HW-1", {"cs_inset_bb": 9.29}),
        # FR-5/FR-11: the narrowest O.L.D. with the stay ends on the plates' inner faces,
        # and the widest O.L.D. with the stay spacings at their range end.
        ("rear_old=90", "HW-1", {"cs_spacing_dropout": 90.0, "ss_spacing_dropout": 90.0,
                                 "rear_old": 90.0}),
        ("rear_old=200", "HW-1", {"rear_old": 200.0, "cs_spacing_dropout": 200.0,
                                  "ss_spacing_dropout": 200.0}),
        ("dropout_thickness=20", "HW-1", {"dropout_thickness": 20.0}),
        # The widest, largest shell with the largest overhang (range ends): the derived
        # spacing at the BB, about 138.5, is wider than the shell and than the stays'
        # spacing at the dropout.
        ("bb_shell_width=120", "HW-1", {"bb_shell_width": 120.0, "cs_inset_bb": -20.0,
                                        "bb_shell_od": 60.0}),
        ("seat_stay_offset=300", "HW-1", {"seat_stay_offset": 300.0}),
        # FR-5: offset 0 puts the stay tops on the seat tube axis, so they clear it only
        # when spacing / 2 >= (28.6 + 16) / 2, and still overlap the top tube: 45 with a
        # 31.8 top tube (limit 31.8 + 16 - 2 = 45.8).
        ("hellenic_offset=0", "HW-2", {"hellenic_offset": 0.0, "ss_spacing_top": 45.0,
                                       "top_tube_od": 31.8}),
        ("hellenic_offset=300", "HW-2", {"hellenic_offset": 300.0})):
    CASES[f"{_base} {_name}"] = dict(SIDE_CASES[_base], **_changes)


def _render(values, name):
    """Solve, write the sheet to tmp/test-output/<name>.pdf; return (frame, path,
    page 3's content stream)."""
    frame = solve(values)
    data = make_pdf(frame, values, TODAY)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / (re.sub(r"[^A-Za-z0-9_-]", "_", name) + ".pdf")
    path.write_bytes(data)
    return frame, path, pdf_tools.content_streams(data)[2]


@pytest.fixture(scope="module")
def hw1():
    return _render(CASES["HW-1"], "rear-HW-1")


@pytest.fixture(scope="module")
def hw2():
    return _render(CASES["HW-2"], "rear-HW-2")


def _tagged(stream, tag):
    """Paths in the marked-content group named exactly `tag`."""
    return [p for p in pdf_tools.stroked_paths(stream) if tag in p[0]]


def _centre(stream, tag):
    [(_, width, _, pts)] = _tagged(stream, tag)
    assert width == pytest.approx(WIDTH_PT["centre"], abs=1e-3), tag
    return pts[0], pts[-1]


def _length(ends):
    return math.dist(ends[0], ends[-1])


def _rise_deg(ends):
    """Angle of a drawn line to the page horizontal, 0..90 degrees."""
    (x0, y0), (x1, y1) = ends
    return math.degrees(math.atan2(abs(y1 - y0), abs(x1 - x0)))


def _hand_stays(hw):
    """Left chainstay and seat stay ends (x, y, z) from the hand-worked nodes and the
    design's spacings, the hand-worked one at the BB (PRD 5.4: mid-plane point with
    y = spacing / 2)."""
    v = hw["values"]
    rx, rz = hw["nodes"]["rear_axle"]
    jx, jz = hw["seat_stay_junction"]
    cs = ((0.0, hw["cs_spacing_bb"] / 2, 0.0), (rx, v["cs_spacing_dropout"] / 2, rz))
    ss = ((jx, v["ss_spacing_top"] / 2, jz), (rx, v["ss_spacing_dropout"] / 2, rz))
    return cs, ss


def _hand_angle(stay):
    (x0, y0, z0), (x1, y1, z1) = stay
    return math.degrees(math.atan2(abs(z1 - z0), math.hypot(x1 - x0, y1 - y0)))


# --- FR-17 -------------------------------------------------------------------------------


def test_three_pages(hw1):
    """FR-17: the sheet is one PDF of three pages (pdfinfo and the structural check)."""
    _, path, _ = hw1
    check_pdf(path, 3)
    assert len(pdf_tools.page_sizes_pt(path)) == 3


# --- FR-19 true-length views ---------------------------------------------------------------


@pytest.mark.parametrize("hw, fixture", [(HW1, "hw1"), (HW2, "hw2")], ids=["HW-1", "HW-2"])
def test_true_lengths(hw, fixture, request):
    """FR-19, FR-22: each true-length view draws its stay at the hand-worked 3D length
    (0.01 mm, measured in pt), and rising by the stay's full height difference, so the
    view lies in the stay's own vertical plane (not foreshortened)."""
    _, _, stream = request.getfixturevalue(fixture)
    for tag, length, rise in (
            ("CentreChainstayTrue", hw["chainstay_length_3d"], hw["nodes"]["rear_axle"][1]),
            ("CentreSeatStayTrue", hw["seat_stay_length_3d"],
             hw["seat_stay_junction"][1] - hw["nodes"]["rear_axle"][1])):
        ends = _centre(stream, tag)
        assert _length(ends) == pytest.approx(length, abs=0.01), tag
        assert abs(ends[1][1] - ends[0][1]) == pytest.approx(rise, abs=0.01), tag


@pytest.mark.parametrize("hw, fixture", [(HW1, "hw1"), (HW2, "hw2")], ids=["HW-1", "HW-2"])
def test_true_length_angles(hw, fixture, request):
    """FR-19, FR-18 label text: each true-length view's labels are the stay's true length
    ("<value>mm") and its angle to horizontal ("<value>°"), equal to the hand values from
    its nodes (0.1); the drawn stay makes that angle with the page horizontal (0.01°)."""
    _, path, stream = request.getfixturevalue(fixture)
    text = pdf_tools.text(path, page=3)
    labels = dim_labels(stream)
    cs, ss = _hand_stays(hw)
    for name, tag, stay, length in (("Chainstay", "CentreChainstayTrue", cs,
                                     hw["chainstay_length_3d"]),
                                    ("SeatStay", "CentreSeatStayTrue", ss,
                                     hw["seat_stay_length_3d"])):
        angle = _hand_angle(stay)
        assert labels[f"Dim{name}True"] == f"{length:.1f}mm", name
        assert labels[f"Dim{name}Angle"] == f"{angle:.1f}°", name
        assert f"{angle:.1f}°" in text, name  # horizontal: a reader reads it whole
        assert _rise_deg(_centre(stream, tag)) == pytest.approx(angle, abs=0.01), tag
    assert labels["DimChainstayAngle"] == "9.5°"  # HW-1/2: atan(70 / hypot(414.126, 40.5))


# --- FR-19 plan --------------------------------------------------------------------------


PLAN_LABELS_HW1 = {"DimOld": "O.L.D. 123.0mm", "DimCsBb": "48.0mm",
                   "DimCsDropout": "129.0mm", "DimSsDropout": "129.0mm", "DimSsTop": "28.6mm"}


def test_plan_labels(hw1):
    """FR-19, FR-18 label text: the plan dimensions O.L.D. and the four stay centre
    spacings, labelled "O.L.D. <value>mm" and "<value>mm", with HW-1's values (rear_old 123,
    the HW note in specs/reference-frames.md); all vertical, so a reader reads them whole."""
    _, path, stream = hw1
    labels = dim_labels(stream)
    assert {k: v for k, v in labels.items() if k in PLAN_LABELS_HW1} == PLAN_LABELS_HW1
    assert len(labels) == len(PLAN_LABELS_HW1) + 4  # and the true views' four
    text = pdf_tools.text(path, page=3)
    for label in PLAN_LABELS_HW1.values():
        assert label in text, label


def _bb_in_plan(stream):
    """The BB centre in the plan: the centre of the drawn BB shell rectangle."""
    [(_, width, closed, pts)] = _tagged(stream, "OutlineBbShell")
    assert closed and len(pts) == 4 and width == pytest.approx(WIDTH_PT["outline"], abs=1e-3)
    xs, ys = zip(*pts)
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)


def _dim_line(stream, tag, length):
    """The one line of a Dim group that has the given length (the dimension line)."""
    lines = [pts for _, _, _, pts in _tagged(stream, tag)
             if len(pts) == 2 and _length(pts) == pytest.approx(length, abs=0.01)]
    assert len(lines) == 1, (tag, length)
    return lines[0]


@pytest.mark.parametrize("hw, fixture", [(HW1, "hw1"), (HW2, "hw2")], ids=["HW-1", "HW-2"])
def test_plan_geometry(hw, fixture, request):
    """FR-19, FR-22: in the plan (x -> x, y -> y, rider's left up), both stays of each
    pair run between the hand-worked ends at their centre spacings; the BB shell is a
    width x OD rectangle; each dropout plate is dropout_thickness thick and 40 mm long in x
    (FR-11), centred on the axle in x, its inner face at y = +-rear_old/2 and its outer face
    dropout_thickness further out; O.L.D. and the spacings are dimensioned across y at
    their true sizes, the O.L.D. dimension ending on the plates' inner faces."""
    _, _, stream = request.getfixturevalue(fixture)
    v = hw["values"]
    bx, by, sx, sy = _bb_in_plan(stream)
    assert (sx, sy) == pytest.approx((v["bb_shell_od"], v["bb_shell_width"]), abs=0.01)
    cs, ss = _hand_stays(hw)
    for tag, stay in (("Chainstay", cs), ("SeatStay", ss)):
        for side, sign in (("L", 1), ("R", -1)):
            ends = sorted((x - bx, y - by) for x, y in _centre(stream, f"Centre{tag}{side}"))
            want = sorted((p[0], sign * p[1]) for p in stay)
            for got, exp in zip(ends, want):
                assert got == pytest.approx(exp, abs=0.01), (tag, side)
    rx = hw["nodes"]["rear_axle"][0]
    for side, sign in (("L", 1), ("R", -1)):
        [(_, _, closed, pts)] = _tagged(stream, f"OutlineDropout{side}")
        xs, ys = zip(*pts)
        assert closed
        assert max(ys) - min(ys) == pytest.approx(v["dropout_thickness"], abs=0.01)
        assert max(xs) - min(xs) == pytest.approx(40.0, abs=0.01)
        assert (max(xs) + min(xs)) / 2 - bx == pytest.approx(rx, abs=0.01)
        inner, outer = sorted(abs(y - by) for y in (min(ys), max(ys)))
        assert (inner, outer) == pytest.approx(
            (v["rear_old"] / 2, v["rear_old"] / 2 + v["dropout_thickness"]), abs=0.01)
        assert (max(ys) + min(ys)) / 2 - by == pytest.approx(
            sign * (inner + outer) / 2, abs=0.01)  # left plate up, right plate down
    (_, y0), (_, y1) = _dim_line(stream, "DimOld", v["rear_old"])
    assert sorted(abs(y - by) for y in (y0, y1)) == pytest.approx(
        [v["rear_old"] / 2] * 2, abs=0.01)  # O.L.D. ends on the inner faces
    for tag, size in (("DimOld", v["rear_old"]), ("DimCsBb", hw["cs_spacing_bb"]),
                      ("DimCsDropout", v["cs_spacing_dropout"]),
                      ("DimSsDropout", v["ss_spacing_dropout"]),
                      ("DimSsTop", v["ss_spacing_top"])):
        (x0, y0), (x1, y1) = _dim_line(stream, tag, size)
        assert x0 == pytest.approx(x1, abs=1e-6), tag  # measured across y
        assert (y0 + y1) / 2 == pytest.approx(by, abs=0.01), tag  # symmetric about y = 0


def test_plates_follow_old_not_stays():
    """FR-11, FR-19: the plates are placed by rear_old and dropout_thickness alone. With
    rear_old 130, thickness 10 and the stay ends at different points within the plate
    (CS 132, SS 146), the plates' inner faces are at y = +-65 and outer faces at +-75 (by
    hand), and the O.L.D. dimension reads 130.0."""
    v = dict(CASES["HW-1"], rear_old=130.0, dropout_thickness=10.0,
             cs_spacing_dropout=132.0, ss_spacing_dropout=146.0)
    _, path, stream = _render(v, "rear-plates-off-mid-plane")
    _, by, _, _ = _bb_in_plan(stream)
    for side in "LR":
        [(_, _, _, pts)] = _tagged(stream, f"OutlineDropout{side}")
        ys = sorted(abs(y - by) for _, y in pts)
        assert (ys[0], ys[-1]) == pytest.approx((65.0, 75.0), abs=0.01), side
    assert "O.L.D. 130.0mm" in pdf_tools.text(path, page=3)


# --- FR-22 scale over every case ---------------------------------------------------------


@pytest.mark.parametrize("name", list(CASES))
def test_rear_scale(name):
    """FR-22: every stay centre line on page 3 is drawn at its model length within
    0.01 mm: the plan at its top-down (x, y) projection, the true-length views at the
    3D length (tube_length:chainstay_l, tube_length:seat_stay_l)."""
    frame, _, stream = _render(CASES[name], "rear-" + name)
    n = frame.nodes
    for tag, a, b in (("Chainstay", "cs_bb", "cs_dropout"), ("SeatStay", "ss_top", "ss_dropout")):
        for side in "lr":
            pa, pb = n[f"{a}_{side}"], n[f"{b}_{side}"]
            plan = _centre(stream, f"Centre{tag}{side.upper()}")
            assert _length(plan) == pytest.approx(
                math.hypot(pa[0] - pb[0], pa[1] - pb[1]), abs=0.01), (tag, side)
    for tag, key in (("CentreChainstayTrue", "tube_length:chainstay_l"),
                     ("CentreSeatStayTrue", "tube_length:seat_stay_l")):
        assert _length(_centre(stream, tag)) == pytest.approx(frame.numbers[key], abs=0.01), tag


def test_cases_valid():
    """FR-5 / PRD 5.2: every range-end case used for page 3 is a valid design."""
    for name, values in CASES.items():
        frame, problems = check(values)
        assert frame is not None and not problems, (name, problems)


# --- FR-20 every page ------------------------------------------------------------------------


def test_ruler_and_title_every_page(hw1):
    """FR-20: both 1:1 pages (2 and 3) carry the 100 mm (283.46 pt) ruler, the note "Print
    at 100 % / actual size" and the title block (name, date, layout, version, derived
    numbers). The overview (page 1, FR-17) has neither the ruler nor the note."""
    _, path, _ = hw1
    streams = pdf_tools.content_streams(path.read_bytes())
    assert len(streams) == 3
    assert "ScaleRuler" not in streams[0]
    assert "Print at 100 %" not in pdf_tools.text(path, page=1)
    for page, stream in enumerate(streams[1:], start=2):
        ruler = [pts for tags, _, _, pts in pdf_tools.stroked_paths(stream) if "ScaleRuler" in tags]
        assert _length(ruler[0]) * PT == pytest.approx(283.46, abs=0.03), page
        text = pdf_tools.text(path, page=page)
        for s in ("Print at 100 % / actual size", "HW-1", f"Date: {TODAY}",
                  "Layout: diamond", f"Version: {__version__}", "Wheelbase", "1008.1",
                  "Chainstay tube, true 3D", "421.9"):
            assert s in text, (page, s)


# --- FR-21 line weights ------------------------------------------------------------------


def test_rear_line_weights(hw1):
    """FR-21: on page 3, outlines 0.35 mm, centre lines 0.25 mm, dimensions 0.18 mm."""
    _, _, stream = hw1
    groups = {"Dim": "dim", "Axle": "dim", "Centre": "centre", "Outline": "outline"}
    seen = set()
    for tags, width, _, _ in pdf_tools.stroked_paths(stream):
        for prefix, style in groups.items():
            if any(t.startswith(prefix) for t in tags):
                assert width == pytest.approx(WIDTH_PT[style], abs=1e-3), tags
                seen.add(prefix)
    assert seen == set(groups)


# --- legibility (FR-19) -------------------------------------------------------------------


def _bodies(stream, values):
    """Page-2 tube bodies (drawn centre line +- OD/2), BB shell and dropout plates."""
    od = {"Chainstay": values["chainstay_od"], "SeatStay": values["seat_stay_od"]}
    quads = []
    for tags, _, _, pts in pdf_tools.stroked_paths(stream):
        tag = next((t for t in tags if t.startswith("Centre")), None)
        if tag:
            (ax, ay), (bx, by) = pts[0], pts[-1]
            d = math.dist(pts[0], pts[-1])
            r = next(r for k, r in od.items() if tag.startswith("Centre" + k)) / 2
            nx, ny = -(by - ay) / d * r, (bx - ax) / d * r
            quads.append([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny),
                          (ax - nx, ay - ny)])
        elif any(t in ("OutlineBbShell", "OutlineDropoutL", "OutlineDropoutR") for t in tags):
            quads.append(list(pts))
    return quads


@pytest.mark.parametrize("name", list(CASES))
def test_rear_text_clear(name):
    """FR-19 legibility: no label or other text on page 3 overlaps another, a stay body, the
    BB shell, a dropout plate or any drawn line (the texts' rotated boxes, shrunk 0.2 mm,
    vs page 3's content stream). This is the 3.5 mm collision guard for the rear plan's
    stacked labels."""
    values = CASES[name]
    _, _, stream = _render(values, "rear-" + name)
    words = label_quads(stream)
    assert any(w.startswith("O.L.D.") for w, _ in words)  # not vacuous: the rear page
    for i, (wa, a) in enumerate(words):
        for wb, b in words[i + 1:]:
            assert not pdf_tools.overlap(a, b), (wa, wb)
    bodies = _bodies(stream, values)
    for word, box in words:
        for quad in bodies:
            assert not pdf_tools.overlap(box, quad), (word, "body")
        for tags, _, closed, pts in pdf_tools.stroked_paths(stream):
            for seg in zip(pts, pts[1:] + (pts[:1] if closed else [])):
                assert not pdf_tools.overlap(box, list(seg)), (word, tags)


# --- FR-18 dimension text and stacking on page 3 ----------------------------------------


@pytest.mark.parametrize("name", list(CASES))
def test_rear_dimension_text_along_line(name):
    """FR-18 dimension text and placement on page 3, for every case
    (test_side_page.check_dimension_text): the plan's five dimensions and the two
    true-length dimensions are checked."""
    _, _, stream = _render(CASES[name], "rear-" + name)
    assert check_dimension_text(stream) == 7


@pytest.mark.parametrize("name", list(CASES))
def test_stacked_dimensions_apart(name):
    """FR-18 placement: the stacked parallel dimensions behind the dropouts (O.L.D. and the
    two dropout spacings) have their dimension lines at least 20 mm apart."""
    _, _, stream = _render(CASES[name], "rear-" + name)
    v = CASES[name]
    xs = sorted(_dim_line(stream, tag, size)[0][0] for tag, size in (
        ("DimOld", v["rear_old"]), ("DimCsDropout", v["cs_spacing_dropout"]),
        ("DimSsDropout", v["ss_spacing_dropout"])))
    assert all(b - a >= 20.0 - 1e-3 for a, b in zip(xs, xs[1:])), xs  # PDF: 0.0001 pt


@pytest.mark.parametrize("name", list(CASES))
def test_text_inside_page(name):
    """FR-21: on every page every text's rotated box lies inside the page, within the
    15 mm margin (the page size counts rotated text)."""
    _, path, _ = _render(CASES[name], "rear-" + name)
    streams = pdf_tools.content_streams(path.read_bytes())
    for page, (stream, (w_pt, h_pt)) in enumerate(zip(streams, pdf_tools.page_sizes_pt(path)), 1):
        w, h = w_pt / PT, h_pt / PT
        quads = label_quads(stream, shrink=0)
        assert quads, page  # not vacuous: every page has its labels and title block
        for text, quad in quads:
            for x, y in quad:
                assert 15.0 - 1e-3 <= x <= w - 15.0 + 1e-3, (page, text)  # 0.0001 pt
                assert 15.0 - 1e-3 <= y <= h - 15.0 + 1e-3, (page, text)


@pytest.mark.parametrize("name", list(CASES))
def test_rear_lines_break_behind_labels(name):
    """FR-18: on page 3 no dimension or extension line passes behind another dimension's
    label (such as a stacked spacing's extension line past an inner label): each is broken
    there, leaving at least 1 mm clear around the label's box."""
    _, _, stream = _render(CASES[name], "rear-" + name)
    assert check_breaks(stream) > 20
