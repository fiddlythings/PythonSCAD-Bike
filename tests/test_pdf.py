# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""PDF writer and page layout tests (FR-17, FR-20, FR-21, FR-22, FR-23).

Sizes, text and rendering are checked with Poppler (tests/pdf_tools.py), not our code.
"""

import math
import re
from dataclasses import replace
from pathlib import Path

import pdf_tools
import pytest

from data.reference_frames import HW1, HW2
from scadbike.drawing.primitives import Arc, Circle, Line, Polyline, Text, View, text_width
from scadbike.drawing.sheet import make_pdf
from scadbike.params import by_name, defaults
from scadbike.pdf.page import (
    MARGIN,
    TITLE_HEIGHT,
    PageTooLarge,
    TitleBlock,
    layout_page,
    title_block_items,
    title_min_width,
)
from scadbike.pdf.writer import render_pdf
from scadbike.validate import check

PT = 72 / 25.4
OUT = Path(__file__).resolve().parent.parent / "tmp" / "test-output"


def _title(name="Test frame"):
    return TitleBlock(
        design_name=name,
        date="2026-12-01",
        layout="diamond",
        version="0.1.0",
        numbers={"stack": 551.24, "reach": 383.05, "wheelbase": 1001.96},
    )


def _box_view(width, height, name="side"):
    pts = [(0, 0), (width, 0), (width, height), (0, height)]
    return View(name, [Polyline(pts, "outline", closed=True)])


def _write(tmp_path, pages, name="out.pdf"):
    path = tmp_path / name
    path.write_bytes(render_pdf(pages))
    return path


def _streams(pdf_bytes):
    return re.findall(rb"stream\n(.*?)endstream", pdf_bytes, re.S)


def _segments(stream):
    """(x1, y1, x2, y2) of every `m` followed directly by `l` in a content stream."""
    num = rb"(-?[\d.]+)"
    pattern = num + rb" " + num + rb" m\s+" + num + rb" " + num + rb" l"
    return [tuple(float(v) for v in m) for m in re.findall(pattern, stream)]


def test_page_size_rule(tmp_path):
    """FR-21: page = content + 2 x 15 mm margins + 50 mm title block, whole mm."""
    page = layout_page([_box_view(1000, 600)], _title())
    assert (page.width_mm, page.height_mm) == (1030, 680)
    [(w, h)] = pdf_tools.page_sizes_pt(_write(tmp_path, [page]))
    # 1030 mm = 2919.685 pt, 680 mm = 1927.559 pt; pdfinfo prints 2 decimals
    # (2919.68, 1927.56), so compare with the exact value at the print precision.
    assert w == pytest.approx(1030 * PT, abs=0.01)
    assert h == pytest.approx(680 * PT, abs=0.01)


def test_page_size_rounds_up_and_gaps(tmp_path):
    """FR-21: views left to right with 15 mm gaps; each side rounded up to whole mm."""
    views = [_box_view(400.2, 300), _box_view(300, 500.01)]
    page = layout_page(views, _title())
    assert page.width_mm == math.ceil(400.2 + 15 + 300 + 2 * MARGIN)  # 746
    assert page.height_mm == math.ceil(500.01 + 2 * MARGIN + TITLE_HEIGHT)  # 581


def test_small_view_page_fits_title_block():
    """FR-20/FR-21: a tiny view still gets a page wide enough for its title block."""
    page = layout_page([_box_view(10, 10)], _title())
    assert page.width_mm > 10 + 2 * MARGIN
    assert page.width_mm == int(page.width_mm)
    for item in _flatten(page.items):
        xmin, _, xmax, _ = View("x", [item]).bbox()
        assert MARGIN - 1e-9 <= xmin and xmax <= page.width_mm - MARGIN + 1e-9


def test_content_clear_of_title_frame():
    """FR-20/FR-21: a view's lowest item does not touch the title block frame."""
    view = View("v", [Line((0, -10), (600, -10), "dim"), _box_view(600, 400).items[0]])
    page = layout_page([view], _title())
    frame = page.items[0]
    frame_top = max(y for _, y in frame.points)
    [dim] = [i for i in page.items if isinstance(i, Line) and i.style == "dim"]
    assert dim.a[1] == pytest.approx(MARGIN + TITLE_HEIGHT)  # bottom of the content
    assert frame_top <= dim.a[1] - 3


def test_title_block_text_inside_frame_without_overlap():
    """FR-20: with many numbers and a long name, title text stays in the frame and
    no two texts overlap."""
    numbers = {f"number_{i:02d}_label": 1000 * i + 0.04 for i in range(14)}
    title = TitleBlock("A rather long design name Ünïcode-ish", "2026-12-01",
                       "diamond", "0.1.0", numbers)
    page = layout_page([_box_view(10, 10)], title)
    frame = page.items[0]
    fx0, fy0, fx1, fy1 = View("f", [frame]).bbox()
    texts = [View("t", [i]).bbox() for i in _flatten(page.items) if isinstance(i, Text)
             and i.at[1] < MARGIN + TITLE_HEIGHT]
    assert len(texts) == 4 + 2 + 1 + 2 * 14  # info, ruler labels, note, numbers
    for x0, y0, x1, y1 in texts:
        assert fx0 < x0 and x1 < fx1 and fy0 < y0 and y1 < fy1
    for i, a in enumerate(texts):
        for b in texts[i + 1 :]:
            apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
            assert apart, (a, b)


def _texts_inside_frame_apart(items):
    """FR-20: every text of a title block lies inside its frame (its first item) and no
    two texts overlap."""
    fx0, fy0, fx1, fy1 = View("f", [items[0]]).bbox()
    texts = [View("t", [i]).bbox() for i in _flatten(items) if isinstance(i, Text)]
    for x0, y0, x1, y1 in texts:
        assert fx0 < x0 and x1 < fx1 and fy0 < y0 and y1 < fy1
    for i, a in enumerate(texts):
        for b in texts[i + 1 :]:
            apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
            assert apart, (a, b)


def test_title_block_warning_line():
    """FR-5, FR-20, FR-21: a design warning is one "Warning: <message>" line in the title
    block, inside its frame and clear of every other text, at 1:1 (3.5 mm text, ruler) and
    on the overview (FR-17: 3 mm text, scale bar). A line wider than the block's info and
    scale sections widens the block (FR-21: the page widens, the band stays 50 mm)."""
    numbers = {f"number_{i:02d}_label": 1000 * i + 0.04 for i in range(14)}
    message = ("A design warning long enough to be wider than the title block's info and "
               "scale sections together, at either text size (cs_inset_bb).")
    title = TitleBlock("Test frame", "2026-12-01", "diamond", "0.1.0", numbers,
                       warnings=(message,))
    plain = replace(title, warnings=())
    for bar, size in ((None, 3.5), (5, 3.0)):
        width = title_min_width(title, bar, size)
        assert width > title_min_width(plain, bar, size)
        items = title_block_items(title, MARGIN, MARGIN, width, bar, size)
        assert [i.text for i in _flatten(items) if isinstance(i, Text)
                and i.text.startswith("Warning")] == ["Warning: " + message]
        _texts_inside_frame_apart(items)
        assert View("f", [items[0]]).bbox()[3] == pytest.approx(MARGIN + TITLE_HEIGHT - 5)


def test_title_block_without_warnings_unchanged():
    """FR-20, FR-21: a title block without warnings is the same as before warnings
    existed: no warning line, and its width set by its info, scale and numbers alone."""
    title = _title()
    assert title.warnings == ()
    items = title_block_items(title, MARGIN, MARGIN, title_min_width(title))
    assert not [i for i in _flatten(items) if isinstance(i, Text) and "Warning" in i.text]


def test_title_block_has_one_warning_row():
    """FR-21: the title block's frame is 45 mm high and has one free row for a warning,
    under its info and scale sections. More warnings than that is an error, never a
    line drawn over another."""
    title = replace(_title(), warnings=("first (a).", "second (b)."))
    with pytest.raises(ValueError, match="one warning"):
        title_min_width(title)
    with pytest.raises(ValueError, match="one warning"):
        title_block_items(title, MARGIN, MARGIN, 400)


HW_WARNING = "Warning: Chainstays overhang the BB shell faces by 2.98 mm (cs_inset_bb)."
A4_PT = (297 * PT, 210 * PT)


def _sheet(tmp_path, values, name):
    frame, problems = check(dict(values))
    assert not problems
    path = tmp_path / f"{name}.pdf"
    path.write_bytes(make_pdf(frame, values, "2026-12-02"))
    return path


def test_pdf_warning_on_every_page(tmp_path):
    """FR-5, FR-17, FR-20: the chainstay overhang warning is in the title block of every
    page of HW-1's sheet (Poppler reads it), and page 1 stays landscape A4. A design
    without warnings (the defaults) has no warning line."""
    path = _sheet(tmp_path, HW1["values"], "hw1")
    for page in (1, 2, 3):
        assert HW_WARNING in pdf_tools.text(path, page), page
    assert pdf_tools.page_sizes_pt(path)[0] == pytest.approx(A4_PT, abs=0.01)
    assert "Warning:" not in pdf_tools.text(_sheet(tmp_path, defaults(), "defaults"))


def _assert_warning_line_clear(path, line):
    """FR-5, FR-18 legibility, FR-21: on every page of the PDF the one warning run is
    `line`, lies inside the title block's frame (within the 15 mm margins, below the band's
    empty top 5 mm), and overlaps no other text and no drawn line. Boxes from the content
    stream, as the label clearance tests make them (shrunk 0.2 mm)."""
    sizes = pdf_tools.page_sizes_pt(path)
    for stream, (w_pt, _) in zip(pdf_tools.content_streams(path.read_bytes()), sizes):
        runs = [(text, pdf_tools.run_quad(origin, angle, text_width(text, size), size, 0.2))
                for _, text, size, origin, angle in pdf_tools.text_runs(stream)]
        [(text, quad)] = [r for r in runs if r[0].startswith("Warning")]
        assert text == line
        for x, y in quad:
            assert MARGIN <= x <= w_pt / PT - MARGIN
            assert MARGIN <= y <= MARGIN + TITLE_HEIGHT - 5
        for other, box in runs:
            assert other == text or not pdf_tools.overlap(quad, box), other
        for tags, _, closed, pts in pdf_tools.stroked_paths(stream):
            for seg in zip(pts, pts[1:] + (pts[:1] if closed else [])):
                assert not pdf_tools.overlap(quad, list(seg)), tags


@pytest.mark.parametrize("ref", [HW1, HW2], ids=["HW-1", "HW-2"])
def test_pdf_warning_line_clear(tmp_path, ref):
    """FR-5, FR-18 legibility, FR-21: on every page of HW-1's and HW-2's sheets the warning
    line lies inside the title block's frame, clear of other text and drawn lines."""
    _assert_warning_line_clear(_sheet(tmp_path, ref["values"], "sheet"), HW_WARNING)


def test_longest_warning_fits_page_1(tmp_path):
    """FR-5, FR-17-FR-21: the longest warning the inputs allow still fits. That is
    cs_inset_bb -20.00, its range's lower end, which is valid with HW-1's other values
    and gives "... by 20.00 mm ..." (Helvetica's digits are all one width, so no overhang
    gives a wider line). Built through check(): page 1 is exactly 297 x 210 mm, and on
    all three pages the line lies inside the title block's frame, clear of other text and
    drawn lines."""
    assert by_name("cs_inset_bb").minimum == -20
    path = _sheet(tmp_path, dict(HW1["values"], cs_inset_bb=-20.0), "longest")
    assert pdf_tools.page_sizes_pt(path)[0] == pytest.approx(A4_PT, abs=0.01)
    _assert_warning_line_clear(
        path, "Warning: Chainstays overhang the BB shell faces by 20.00 mm (cs_inset_bb).")


def _flatten(items):
    for item in items:
        if hasattr(item, "items"):
            yield from _flatten(item.items)
        else:
            yield item


def test_ruler_is_100mm(tmp_path):
    """FR-20, FR-22: the scale ruler's line is 100 mm = 283.46 pt in PDF coordinates."""
    page = layout_page([_box_view(1000, 600)], _title())
    data = _write(tmp_path, [page]).read_bytes()
    [stream] = _streams(data)
    ruler = stream.split(b"/ScaleRuler BMC", 1)[1].split(b"EMC", 1)[0]
    x1, y1, x2, y2 = _segments(ruler)[0]
    assert math.hypot(x2 - x1, y2 - y1) == pytest.approx(283.46, abs=0.03)


def test_ruler_zero_label_at_ruler_start(tmp_path):
    """FR-20: the ruler's "0" label is centred under the ruler's start, as a reader
    (pdftotext -bbox) places it."""
    page = layout_page([_box_view(1000, 600)], _title())
    path = _write(tmp_path, [page])
    [stream] = _streams(path.read_bytes())
    ruler = stream.split(b"/ScaleRuler BMC", 1)[1].split(b"EMC", 1)[0]
    x1, y1, _, _ = _segments(ruler)[0]
    [zero] = [b for b in pdf_tools.word_boxes(path) if b[0] == "0"]
    _, xmin, ymin, xmax, _ = zero
    assert (xmin + xmax) / 2 == pytest.approx(x1, abs=0.2 * PT)  # within 0.2 mm
    assert ymin > page.height_mm * PT - y1  # below the ruler line (top-down y)


def test_stream_length_excludes_eol(tmp_path):
    """FR-23: each stream is `stream EOL <Length bytes> EOL endstream`; readers open it."""
    page = layout_page([_box_view(100, 60)], _title())
    data = render_pdf([page, page])
    for m in re.finditer(rb"/Length (\d+) >>\nstream\n", data):
        end = m.end() + int(m[1])
        assert data[end : end + len(b"\nendstream")] == b"\nendstream"
    path = tmp_path / "eol.pdf"
    path.write_bytes(data)
    assert len(pdf_tools.page_sizes_pt(path)) == 2


def test_drawn_lengths_exact(tmp_path):
    """FR-22: a drawn line keeps its model length within 0.01 mm."""
    a, b = (12.3456, 7.891), (512.3456, 307.891)
    length_mm = math.dist(a, b)
    page = layout_page([View("v", [Line(a, b, "centre")])], _title())
    [stream] = _streams(_write(tmp_path, [page]).read_bytes())
    lengths = [math.hypot(x2 - x1, y2 - y1) / PT for x1, y1, x2, y2 in _segments(stream)]
    assert any(abs(n - length_mm) <= 0.01 for n in lengths)


def test_line_weights_and_dash(tmp_path):
    """FR-21: outline 0.35, centre 0.25 dash-dot, dim 0.18 mm, all in pt."""
    items = [
        Line((0, 0), (100, 0), "outline"),
        Line((0, 10), (100, 10), "centre"),
        Line((0, 20), (100, 20), "dim"),
    ]
    page = layout_page([View("v", items)], _title())
    [stream] = _streams(_write(tmp_path, [page]).read_bytes())
    widths = {round(float(w) / PT, 4) for w in re.findall(rb"(-?[\d.]+) w\b", stream)}
    assert {0.35, 0.25, 0.18} <= widths
    [dash] = re.findall(rb"\[([\d. ]+)\] 0 d", stream)
    assert [round(float(v) / PT, 4) for v in dash.split()] == [6, 1.5, 0.5, 1.5]


def test_note_and_title_present(tmp_path):
    """FR-20: note, design name, date, layout, version and numbers are on the page."""
    page = layout_page([_box_view(1000, 600)], _title())
    text = pdf_tools.text(_write(tmp_path, [page]))
    for wanted in [
        "Print at 100 % / actual size",
        "Test frame",
        "2026-12-01",
        "diamond",
        "0.1.0",
        "stack",
        "551.2",
        "383.1",
        "1002.0",
        "100 mm",
    ]:
        assert wanted in text, wanted


def test_page_too_large():
    """FR-21: a side over 5000 mm is an error."""
    with pytest.raises(PageTooLarge):
        layout_page([_box_view(5100, 100)], _title())
    with pytest.raises(PageTooLarge):
        layout_page([_box_view(100, 5000)], _title())


def test_non_latin1_name(tmp_path):
    """FR-20: characters outside Latin-1 become '?' and the PDF is valid."""
    page = layout_page([_box_view(1000, 600)], _title("Sample → 2"))
    path = _write(tmp_path, [page])
    assert pdf_tools.page_sizes_pt(path)
    assert "Sample ? 2" in pdf_tools.text(path)


def test_latin1_and_escapes(tmp_path):
    """FR-20: Latin-1 text and PDF string specials ( ) \\ survive to the reader."""
    page = layout_page([_box_view(1000, 600)], _title("Vélo (Ø) a\\b"))
    assert "Vélo (Ø) a\\b" in pdf_tools.text(_write(tmp_path, [page]))


def test_text_anchor_matches_reader(tmp_path):
    """FR-20 (legibility, no overlap): our Helvetica widths agree with Poppler's."""
    word = "".join(chr(c) for c in range(33, 127))
    items = [
        Text((500, 100), word, anchor="middle"),
        Text((500, 50), "Wheelbase", anchor="end"),
    ]
    page = layout_page([View("v", items)], _title())
    boxes = {w: (x0, x1) for w, x0, _, x1, _ in pdf_tools.word_boxes(_write(tmp_path, [page]))}
    mid = sum(boxes[word]) / 2 / PT
    end = boxes["Wheelbase"][1] / PT
    # Both anchors were at the same model x, so the reader's centre and end agree.
    assert mid == pytest.approx(end, abs=0.05)


def test_latin1_anchor_matches_reader(tmp_path):
    """FR-20, FR-21: centred labels centre correctly with Latin-1
    glyphs too: our widths for U+00A1..U+00FF (soft hyphen aside) agree with Poppler's,
    and the degree sign is 400/1000 em as in the Helvetica AFM."""
    from scadbike.drawing.primitives import text_width
    assert text_width("°", size=10) == pytest.approx(4.0)
    word = "".join(chr(c) for c in range(0xA1, 0x100) if c != 0xAD)
    items = [Text((500, 100), word, anchor="middle"),
             Text((500, 50), "Wheelbase", anchor="end")]
    page = layout_page([View("v", items)], _title())
    boxes = {w: (x0, x1) for w, x0, _, x1, _ in pdf_tools.word_boxes(_write(tmp_path, [page]))}
    mid = sum(boxes[word]) / 2 / PT
    end = boxes["Wheelbase"][1] / PT
    assert mid == pytest.approx(end, abs=0.05)


def test_winansi_glyphs_survive_and_match_reader(tmp_path):
    """FR-20, FR-17: WinAnsi's glyphs beyond Latin-1 (the euro, typographic quotes and
    dashes, and "…", which marks a shortened design name) reach the reader as written, and
    our widths for them agree with Poppler's: a centred run of them centres correctly."""
    from scadbike.drawing.primitives import text_width
    assert text_width("…", size=10) == pytest.approx(10.0)  # 1000/1000 em in the AFM
    word = "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ"
    items = [Text((500, 100), word, anchor="middle"),
             Text((500, 50), "Wheelbase", anchor="end")]
    page = layout_page([View("v", items)], _title("Name…"))
    path = _write(tmp_path, [page])
    assert "Name…" in pdf_tools.text(path)
    boxes = {w: (x0, x1) for w, x0, _, x1, _ in pdf_tools.word_boxes(path)}
    assert word in boxes
    mid = sum(boxes[word]) / 2 / PT
    end = boxes["Wheelbase"][1] / PT
    assert mid == pytest.approx(end, abs=0.05)


def test_arc_and_circle_segments(tmp_path):
    """FR-22: arcs/circles are polylines of <= 1 degree segments on the true radius,
    whose chords stray less than 0.01 mm from the curve."""
    r = 300.0
    items = [Circle((0, 0), r, "outline"), Arc((700, 0), r, 0, 90, "dim")]
    page = layout_page([View("v", items)], _title())
    [stream] = _streams(_write(tmp_path, [page]).read_bytes())
    point = rb"(-?[\d.]+) (-?[\d.]+) [ml]\n"
    paths = [
        [(float(x) / PT, float(y) / PT) for x, y in re.findall(point, p)]
        for p in re.findall(rb"((?:-?[\d.]+ -?[\d.]+ [ml]\n)+)[sS]\n", stream)
    ]
    curves = [p for p in paths if len(p) > 50]  # the frame and ruler are short paths
    assert len(curves) == 2
    # FR-21 layout puts the view's bbox corner (-r, -r) at (MARGIN, MARGIN + TITLE_HEIGHT).
    origin = (MARGIN + r, MARGIN + TITLE_HEIGHT + r)
    centres = [origin, (origin[0] + 700, origin[1])]
    max_chord = 2 * r * math.sin(math.radians(0.5))
    for pts, centre in zip(curves, centres):
        assert all(abs(math.dist(p, centre) - r) <= 0.001 for p in pts)
        steps = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
        assert max(steps) <= max_chord + 1e-3
        assert r - math.sqrt(r * r - (max(steps) / 2) ** 2) <= 0.01  # sagitta
    assert len(curves[1]) - 1 >= 90


def test_turned_text_in_the_stream():
    """FR-18, FR-21: turned text is written as an upright rotation (text matrix Tm) from the
    start of its baseline, which the test reader reads back: at 90 degrees and anchored at
    its middle, it starts half its width below its anchor, at the view's bottom."""
    page = layout_page([View("v", [Text((0, 0), "540.0mm", anchor="middle", angle_deg=90)])],
                       _title())
    stream = pdf_tools.content_streams(render_pdf([page]))[0]
    [run] = [r for r in pdf_tools.text_runs(stream) if r[1] == "540.0mm"]
    _, _, size, (x, y), angle = run
    assert (size, angle) == (pytest.approx(3.5, abs=1e-4), pytest.approx(90, abs=1e-6))
    # The view's box is 3.5 mm left (the glyphs' top) and 0.875 mm right of the baseline.
    assert x == pytest.approx(MARGIN + 3.5, abs=1e-4)
    assert y == pytest.approx(MARGIN + TITLE_HEIGHT, abs=1e-4)  # the run starts at the bottom


@pytest.mark.parametrize("matrix, ok", [
    ("0.866 0.5 -0.5 0.866", True),  # 30 degrees
    ("1 0 0 -1", False),  # mirrored: upside-down glyphs
    ("1 0 0.5 1", False),  # sheared
    ("2 0 0 2", False),  # scaled
], ids=["rotation", "mirror", "shear", "scale"])
def test_text_reader_accepts_only_rotations(matrix, ok):
    """FR-18: the test reader takes a text matrix only if it is a pure rotation (c = -b,
    d = a, a^2 + b^2 = 1), so a mirrored, sheared or scaled label fails the tests."""
    stream = f"BT /F1 9.9213 Tf {matrix} 10 20 Tm (A) Tj ET"
    if ok:
        [(_, text, _, _, angle)] = pdf_tools.text_runs(stream)
        assert (text, angle) == ("A", pytest.approx(30, abs=0.01))
    else:
        with pytest.raises(AssertionError, match="not a rotation"):
            pdf_tools.text_runs(stream)


def test_text_reader_takes_whole_strings():
    """FR-18: a label whose text holds " ET" or escaped parentheses is read whole, and the
    marked-content tags around it are kept."""
    stream = r"/DimX BMC BT /F1 9.9213 Tf 1 2 Td (A ET \(B\) Tj ET) Tj ET EMC"
    [(tags, text, _, (x, y), angle)] = pdf_tools.text_runs(stream)
    assert (tags, text, angle) == (("DimX",), "A ET (B) Tj ET", 0)
    assert (x, y) == pytest.approx((1 / PT, 2 / PT))


def test_deterministic():
    """FR-21: the same input gives byte-identical output."""
    page = layout_page([_box_view(300, 200), _box_view(100, 100)], _title())
    assert render_pdf([page]) == render_pdf([page])


def test_renders():
    """FR-20, FR-23: a PDF of several pages from our writer (two 1:1 layout pages here)
    renders with pdftoppm; PNGs kept for visual inspection."""
    OUT.mkdir(parents=True, exist_ok=True)
    side = View(
        "side",
        [
            Polyline([(0, 0), (600, 0), (600, 400), (0, 400)], "outline", closed=True),
            Line((0, 200), (600, 200), "centre"),
            Line((0, -10), (600, -10), "dim"),
            Circle((150, 150), 40, "outline"),
            Arc((450, 150), 60, 30, 150, "dim"),
            Text((300, 410), "Side elevation", anchor="middle"),
        ],
    )
    plan = View("plan", [Circle((0, 0), 20, "outline"), Text((0, -25), "plan", anchor="middle")])
    pages = [
        layout_page([side], _title("Sample → 2")),
        layout_page([plan], _title("Sample → 2")),
    ]
    pdf = OUT / "test_renders.pdf"
    pdf.write_bytes(render_pdf(pages))
    for old in OUT.glob("test_renders-*.png"):
        old.unlink()
    pngs = pdf_tools.render_png(pdf, OUT / "test_renders")
    assert len(pngs) == 2
    assert len(pdf_tools.page_sizes_pt(pdf)) == 2
