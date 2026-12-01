"""PDF page 1, side elevation: FR-17, FR-18, FR-20, FR-21, FR-22.

Lengths are read back from the PDF's own content stream (pt -> mm with 72/25.4) and text
with Poppler (tests/pdf_tools.py). Expected values come from the hand-worked examples and
the published frames' inputs in tests/data/reference_frames.py, not from the drawing code.
"""

import math
import re
from pathlib import Path

import pdf_tools
import pytest

from data.reference_frames import HW1, HW2, PUBLISHED_FRAMES, actual_top_tube
from scadbike import __version__
from scadbike.drawing.dims import angle_dim, axle_mark, linear_dim
from scadbike.drawing.primitives import Arc, Circle, Line, Text, View
from scadbike.drawing.sheet import make_pdf
from scadbike.outputs import check_pdf
from scadbike.solve import solve

PT = 72 / 25.4
TODAY = "2026-12-01"
OUT = Path(__file__).resolve().parent.parent / "tmp" / "test-output"

WIDTH_PT = {"outline": 0.35 * PT, "centre": 0.25 * PT, "dim": 0.18 * PT}  # FR-21


def _published_values(ref):
    values = dict(ref["values"], design_name=ref["name"])
    values["top_tube_length"] = actual_top_tube(values, ref["reach"], ref["stack"])
    return values


CASES = {"HW-1": dict(HW1["values"], design_name="HW-1"),
         "HW-2": dict(HW2["values"], design_name="HW-2")}
CASES.update({ref["name"]: _published_values(ref) for ref in PUBLISHED_FRAMES})
# Range ends (PRD 5.2) that change the drawing's shape: zero rake (rake dimension of zero
# length), no steerer above the head tube, no lower stack, zero BB drop, longest steerer.
for _key, _value in (("fork_rake", 0.0), ("steerer_length_above", 0.0),
                     ("lower_stack", 0.0), ("bb_drop", 0.0), ("steerer_length_above", 300.0)):
    CASES[f"HW-1 {_key}={_value:g}"] = dict(CASES["HW-1"], **{_key: _value})


def _render(values, name):
    """Solve, write the sheet to tmp/test-output/<name>.pdf; return (frame, path,
    page 1's content stream)."""
    frame = solve(values)
    data = make_pdf(frame, values, TODAY)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / (re.sub(r"[^A-Za-z0-9_-]", "_", name) + ".pdf")
    path.write_bytes(data)
    return frame, path, pdf_tools.content_streams(data)[0]


@pytest.fixture(scope="module")
def hw1():
    return _render(CASES["HW-1"], "side-HW-1")


@pytest.fixture(scope="module")
def hw2():
    return _render(CASES["HW-2"], "side-HW-2")


# --- content-stream reader (tests/pdf_tools.py) ------------------------------------

_paths = pdf_tools.stroked_paths


def _tagged(stream, tag):
    return [p for p in _paths(stream) if tag in p[0]]


def _bb_on_page(stream):
    """The BB centre on the page: the lower end of the seat tube centre line."""
    [(_, _, _, pts)] = _tagged(stream, "CentreSeatTube")
    return min(pts, key=lambda p: p[1])


def _length(pts):
    return math.dist(pts[0], pts[-1])


def _circles(stream):
    """(centre, radius) of every closed path whose points are all equidistant."""
    found = []
    for _, _, closed, pts in _paths(stream):
        if not closed or len(pts) < 12:
            continue
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        radii = [math.dist((cx, cy), p) for p in pts]
        if max(radii) - min(radii) < 0.01 * max(radii):
            found.append(((cx, cy), max(radii)))
    return found


def _side(node):
    return (node[0], node[2])


# --- dimension helpers (FR-18, FR-21) -------------------------------------------------


def _lines(items, style):
    return [i for i in items if isinstance(i, Line) and i.style == style]


def test_linear_dim_aligned():
    """FR-18: an aligned dimension: its dimension line is parallel to a-b, as long as a-b,
    `offset` away on the left of a->b; the label sits beyond it on the same side."""
    a, b = (0.0, 0.0), (300.0, 400.0)  # length 500, left normal (-0.8, 0.6)
    items = linear_dim(a, b, 20.0, "X 500.0")
    longest = max(_lines(items, "dim"), key=lambda ln: math.dist(ln.a, ln.b))
    assert math.dist(longest.a, longest.b) == pytest.approx(500.0, abs=1e-9)
    assert longest.a == pytest.approx((-16.0, 12.0))
    [label] = [i for i in items if isinstance(i, Text)]
    assert label.text == "X 500.0"
    xmin, ymin, xmax, ymax = View("t", [label]).bbox()
    # Label box entirely beyond the dimension line (left side), not crossing it.
    assert all((-0.8 * x + 0.6 * y) > 20.0 for x in (xmin, xmax) for y in (ymin, ymax))


def test_linear_dim_direction():
    """FR-18: a horizontal/vertical dimension (stack, reach, WB, BB drop) measures the
    projection on `direction`, with the dimension line along it."""
    items = linear_dim((0.0, 0.0), (390.0, 550.0), 600.0, "Reach 390.0", direction=(1, 0))
    dim_lines = [ln for ln in _lines(items, "dim")
                 if ln.a == pytest.approx((0.0, 600.0)) and ln.b == pytest.approx((390.0, 600.0))]
    assert len(dim_lines) == 1


def test_angle_dim_and_axle_mark():
    """FR-18: an angle arc at the vertex with its label outside; axle mark = r 3 mm
    circle and a 10 mm cross."""
    items = angle_dim((10.0, 20.0), 108.0, 180.0, 50.0, "HTA 72.0°")
    [arc] = [i for i in items if isinstance(i, Arc)]
    assert (arc.centre, arc.r, arc.start_deg, arc.end_deg) == ((10.0, 20.0), 50.0, 108.0, 180.0)
    [label] = [i for i in items if isinstance(i, Text)]
    xmin, ymin, xmax, ymax = View("t", [label]).bbox()
    corners = [(x, y) for x in (xmin, xmax) for y in (ymin, ymax)]
    assert min(math.dist(c, (10.0, 20.0)) for c in corners) > 50.0
    mark = axle_mark((5.0, 7.0))
    [circle] = [i for i in mark if isinstance(i, Circle)]
    assert (circle.centre, circle.r) == ((5.0, 7.0), 3.0)
    cross = [i for i in mark if isinstance(i, Line)]
    assert sorted(math.dist(ln.a, ln.b) for ln in cross) == pytest.approx([10.0, 10.0])
    assert all(((ln.a[0] + ln.b[0]) / 2, (ln.a[1] + ln.b[1]) / 2) == pytest.approx((5.0, 7.0))
               for ln in cross)


# --- FR-18 labels -----------------------------------------------------------------------


def test_side_labels(hw1):
    """FR-18: page 1 carries every required dimension and angle with HW-1's values."""
    _, path, _ = hw1
    text = pdf_tools.text(path, page=1)
    for label in ("STA 73.0°", "HTA 72.0°", "ST 540.0", "TT 550.0", "HT 140.0",
                  "CS 420.0", "BB drop 70.0", "Fork 370.0", "Rake 45.0", "Stack 549.9",
                  "Reach 390.8", "WB 1008.1"):
        assert label in text, label


@pytest.mark.parametrize("ref", PUBLISHED_FRAMES, ids=lambda r: r["name"])
def test_side_labels_published(ref):
    """FR-18: every required label of a published frame. Input-valued labels show its
    chart inputs (TT: the actual top tube that reproduces the chart's reach and stack);
    stack and reach the chart values; WB the solved wheelbase, and the published one
    within 1 mm where the chart gives it."""
    values = CASES[ref["name"]]
    frame, path, _ = _render(values, "side-" + ref["name"])
    text = pdf_tools.text(path, page=1)
    v = ref["values"]
    for label in (f"STA {v['seat_angle']:.1f}°", f"HTA {v['head_angle']:.1f}°",
                  f"ST {v['seat_tube_length']:.1f}", f"TT {values['top_tube_length']:.1f}",
                  f"HT {v['head_tube_length']:.1f}",
                  f"CS {v['chainstay_length']:.1f}", f"BB drop {v['bb_drop']:.1f}",
                  f"Fork {v['fork_length']:.1f}", f"Rake {v['fork_rake']:.1f}",
                  f"Stack {ref['stack']:.1f}", f"Reach {ref['reach']:.1f}",
                  f"WB {frame.numbers['wheelbase']:.1f}"):
        assert label in text, label
    if "wheelbase" in ref["published"]:
        wb = float(re.search(r"WB (\d+\.\d)", text)[1])
        assert wb == pytest.approx(ref["published"]["wheelbase"], abs=1.0)


def test_title_block(hw1):
    """FR-20: page 1 has the title block (name, date, layout, version, derived numbers),
    the ruler note, and the sheet is a valid two-page PDF (FR-17)."""
    _, path, _ = hw1
    check_pdf(path, 2)
    text = pdf_tools.text(path, page=1)
    for s in ("HW-1", f"Date: {TODAY}", "Layout: diamond", f"Version: {__version__}",
              "Print at 100 % / actual size", "Trail", "63.2", "Front centre", "598.1"):
        assert s in text, s


def test_title_block_3d_stay_lengths(hw1):
    """FR-20, PRD 5.3 tube_length: the title block's stay and blade lengths are the true 3D
    tube lengths and say so, so they cannot be confused with the mid-plane CS and Fork
    dimensions on the drawing (HW-1: CS 420.0 vs chainstay tube 421.9)."""
    _, path, _ = hw1
    text = pdf_tools.text(path, page=1)
    for label, value in (("Chainstay tube, true 3D", "421.9"),
                         ("Seat stay tube, true 3D", f"{HW1['seat_stay_length_3d']:.1f}"),
                         ("Fork blade tube, true 3D", "370.3")):
        assert re.search(re.escape(label) + r"\s+" + re.escape(value), text), label
    for ambiguous in ("Chainstay length", "Seat stay length", "Fork blade length"):
        assert ambiguous not in text, ambiguous


def test_title_block_one_down_tube_row(hw1):
    """FR-20, PRD 5.3: the down tube appears once, as "Down tube length"
    with down_tube_length (HW-1 hand value 615.402), not again as "Down tube c-c"."""
    _, path, _ = hw1
    text = pdf_tools.text(path, page=1)
    assert len(re.findall(r"Down tube length\s+615\.4", text)) == 1
    assert text.count("Down tube") == 1


# --- FR-22 scale ------------------------------------------------------------------------


def test_side_scale(hw1):
    """FR-22: the top tube centre line, in PDF units, equals tube_length:top_tube."""
    frame, _, stream = hw1
    [(_, _, _, pts)] = _tagged(stream, "CentreTopTube")
    assert _length(pts) == pytest.approx(frame.numbers["tube_length:top_tube"], abs=0.01)
    assert _length(pts) == pytest.approx(550.0, abs=0.01)  # HW-1 input


@pytest.mark.parametrize("name", list(CASES))
def test_every_centre_line_scale(name):
    """FR-22: every mid-plane tube and both fork blades and stays (projected to the side
    view) are drawn at their model length within 0.01 mm."""
    frame, _, stream = _render(CASES[name], "side-" + name)
    n = frame.nodes
    expected = {
        "CentreTopTube": [frame.numbers["tube_length:top_tube"]],
        "CentreDownTube": [frame.numbers["tube_length:down_tube"]],
        "CentreSeatTube": [frame.numbers["tube_length:seat_tube"]],
        "CentreHeadTube": [frame.numbers["tube_length:head_tube"]],
    }
    for tag, a, b in (("CentreChainstay", "cs_bb", "cs_dropout"),
                      ("CentreSeatStay", "ss_top", "ss_dropout"),
                      ("CentreForkBlade", "fork_crown", "fork_dropout")):
        expected[tag] = [math.dist(_side(n[f"{a}_{s}"]), _side(n[f"{b}_{s}"])) for s in "lr"]
    for tag, lengths in expected.items():
        [(_, width, _, pts)] = _tagged(stream, tag)
        assert width == pytest.approx(WIDTH_PT["centre"], abs=1e-3), tag
        for length in lengths:
            assert _length(pts) == pytest.approx(length, abs=0.01), tag

    # Steering axis beyond the head tube: crown race -> head tube bottom (lower_stack)
    # ends at the head tube centre line's bottom; head tube top -> steerer top
    # (steerer_length_above) starts at its top. Skipped when the input is zero.
    [(_, _, _, ht)] = _tagged(stream, "CentreHeadTube")
    ht_bottom, ht_top = sorted((ht[0], ht[-1]), key=lambda p: p[1])
    axis = _tagged(stream, "SteeringAxis")
    for _, width, _, _ in axis:
        assert width == pytest.approx(WIDTH_PT["centre"], abs=1e-3)
    segments = [(a, b) for _, _, _, pts in axis for a, b in zip(pts, pts[1:])]
    for end, key in ((ht_bottom, "lower_stack"), (ht_top, "steerer_length_above")):
        expected_length = CASES[name][key]
        if expected_length == 0:
            continue
        touching = [s for s in segments
                    if min(math.dist(end, p) for p in s) < 0.01 and math.dist(*s) > 1e-6]
        assert len(touching) == 1, key
        assert math.dist(*touching[0]) == pytest.approx(expected_length, abs=0.01), key


def test_hellenic_side(hw2):
    """FR-18, PRD 5.4: HW-2 renders and its seat stay centre line ends at the hand-worked
    Hellenic junction (on the top tube), not on the seat tube."""
    _, path, stream = hw2
    check_pdf(path, 2)
    assert "Layout: hellenic" in pdf_tools.text(path, page=1)
    bx, by = _bb_on_page(stream)
    jx, jz = HW2["seat_stay_junction"]
    [(_, _, _, pts)] = _tagged(stream, "CentreSeatStay")
    ends = [(x - bx, y - by) for x, y in (pts[0], pts[-1])]
    assert min(math.dist(e, (jx, jz)) for e in ends) < 0.01
    rx, rz = HW2["nodes"]["rear_axle"]
    assert min(math.dist(e, (rx, rz)) for e in ends) < 0.01


# --- FR-18 content ---------------------------------------------------------------------


@pytest.mark.parametrize("name", ["HW-1", "HW-2"])
def test_outlines_at_od(name):
    """FR-18: each drawn tube has two outline lines parallel to its centre line at
    +-OD/2 (0.01 mm); the fork blade and stays are drawn in projection at their OD."""
    values = CASES[name]
    frame, _, stream = _render(values, "side-" + name)
    od = {"TopTube": values["top_tube_od"], "DownTube": values["down_tube_od"],
          "SeatTube": values["seat_tube_od"], "HeadTube": values["head_tube_od"],
          "Chainstay": values["chainstay_od"], "SeatStay": values["seat_stay_od"],
          "ForkBlade": values["fork_blade_od"]}
    for tube, d in od.items():
        [(_, _, _, centre)] = _tagged(stream, "Centre" + tube)
        (x0, y0), (x1, y1) = centre[0], centre[-1]
        length = math.dist(centre[0], centre[-1])
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        offsets = []
        for _, width, _, pts in _tagged(stream, "Outline" + tube):
            assert width == pytest.approx(WIDTH_PT["outline"], abs=1e-3), tube
            (ax, ay), (bx, by) = pts[0], pts[-1]
            seg = math.dist(pts[0], pts[-1])
            if len(pts) != 2 or abs((bx - ax) * uy - (by - ay) * ux) > 1e-6 * seg:
                continue  # not parallel: an end cap
            da = (ax - x0) * -uy + (ay - y0) * ux
            db = (bx - x0) * -uy + (by - y0) * ux
            assert da == pytest.approx(db, abs=0.01), tube
            offsets.append(da)
        assert sorted(offsets) == pytest.approx([-d / 2, d / 2], abs=0.01), tube


def test_axle_marks(hw1):
    """FR-18: an axle mark (r = 3 mm circle and a 10 mm cross) at each axle, at the
    hand-worked axle positions."""
    _, _, stream = hw1
    bx, by = _bb_on_page(stream)
    marks = [(c, r) for c, r in _circles(stream) if r == pytest.approx(3.0, abs=0.01)]
    assert len(marks) == 2
    lines = [pts for _, _, closed, pts in _paths(stream) if not closed and len(pts) == 2]
    for axle in ("rear_axle", "front_axle"):
        ax, az = HW1["nodes"][axle]
        centre = (bx + ax, by + az)
        assert any(math.dist(c, centre) < 0.01 for c, _ in marks), axle
        cross = [p for p in lines if _length(p) == pytest.approx(10.0, abs=0.01)
                 and math.dist(((p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2),
                               centre) < 0.01]
        assert len(cross) == 2, axle


def test_no_wheels(hw1):
    """FR-18, FR-4: no wheels drawn: no circle on page 1 has a radius over 50 mm."""
    _, _, stream = hw1
    circles = _circles(stream)
    assert circles  # the check is not vacuous: axle marks and BB shell are circles
    assert max(r for _, r in circles) <= 50.0


def test_line_weights(hw1):
    """FR-21: outlines 0.35 mm, centre lines 0.25 mm dash-dot, dimensions 0.18 mm."""
    _, _, stream = hw1
    widths = {float(w) for w in re.findall(r"([\d.]+) w\b", stream)}
    for style in ("outline", "centre", "dim"):
        assert any(w == pytest.approx(WIDTH_PT[style], abs=1e-3) for w in widths), style
    for tags, width, _, _ in _paths(stream):
        if any(t.startswith("Dim") for t in tags):
            assert width == pytest.approx(WIDTH_PT["dim"], abs=1e-3), tags
        elif any(t.startswith("Centre") for t in tags):
            assert width == pytest.approx(WIDTH_PT["centre"], abs=1e-3), tags
        elif any(t.startswith("Outline") for t in tags):
            assert width == pytest.approx(WIDTH_PT["outline"], abs=1e-3), tags
    assert re.search(r"0\.7087 w \[[\d. ]+\] 0 d", stream)  # centre lines are dashed


# --- legibility (FR-18) -----------------------------------------------------------------


_overlap = pdf_tools.overlap


def _tube_quads(frame, values, origin):
    """Side-view body of every tube (centre line +- OD/2) on the page, mm."""
    n = frame.nodes
    bodies = [("st_tt", "tt_ht", "top_tube_od"), ("bb", "dt_ht", "down_tube_od"),
              ("bb", "seat_tube_top", "seat_tube_od"),
              ("head_tube_bottom", "head_tube_top", "head_tube_od"),
              ("bb", "rear_axle", "chainstay_od"), ("ss_top", "rear_axle", "seat_stay_od"),
              ("crown_race", "front_axle", "fork_blade_od"),
              ("head_tube_top", "steerer_top", "steerer_od")]
    quads = []
    for a, b, od in bodies:
        (ax, az), (bx, bz) = _side(n[a]), _side(n[b])
        length = math.dist((ax, az), (bx, bz))
        if length == 0:  # e.g. no steerer above the head tube
            continue
        nx, nz = -(bz - az) / length * values[od] / 2, (bx - ax) / length * values[od] / 2
        quads.append([(origin[0] + x, origin[1] + z) for x, z in (
            (ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz))])
    r = values["bb_shell_od"] / 2  # BB shell as its bounding square
    quads.append([(origin[0] + x, origin[1] + z) for x, z in ((-r, -r), (r, -r), (r, r), (-r, r))])
    return quads


@pytest.mark.parametrize("name", list(CASES))
def test_text_clear(name):
    """FR-18 legibility: no word on page 1 overlaps another word, a tube
    body, or any drawn line (Poppler's word boxes, shrunk 0.2 mm, vs the content stream)."""
    values = CASES[name]
    frame, path, stream = _render(values, "side-" + name)
    words = pdf_tools.word_quads(path, page=1)
    for i, (wa, a) in enumerate(words):
        for wb, b in words[i + 1:]:
            assert not _overlap(a, b), (wa, wb)
    for word, box in words:
        for quad in _tube_quads(frame, values, _bb_on_page(stream)):
            assert not _overlap(box, quad), (word, "tube")
        for tags, _, closed, pts in _paths(stream):
            segs = list(zip(pts, pts[1:] + (pts[:1] if closed else [])))
            for seg in segs:
                assert not _overlap(box, list(seg)), (word, tags)
