# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""App end to end (PRD 7 "App, end to end"): the real PythonSCAD AppImage on a
virtual display, driven by real key and mouse events (harness.py).

Expected values come from the core (`scadbike.validate.check`), the hand-worked HW-1/HW-2
frames and the PRD's file names and console lines, never from what the app showed.
Each test works in its own copy of the design under tmp/test-output/e2e/<test>/ and
saves its screenshots there.

Run: SCADBIKE_PYTHONSCAD_APPIMAGE=... uv run --extra dev pytest -m app tests/e2e_app -v
"""

import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/: data, pdf_tools

import pdf_tools
from data.reference_frames import HW1, HW2
from harness import (
    REPO,
    AppSession,
    copy_design,
    last_run_lines,
    parse_numbers,
    warning_lines,
)

from scadbike import design_io
from scadbike.outputs import check_pdf
from scadbike.params import PARAMS, defaults
from scadbike.validate import check, safe_name
from scadbike_3d.stl import check_stl
from scadbike_app.dock import INVALID_HEADING, numbers_text, warnings_text

pytestmark = pytest.mark.app

OUT = REPO / "tmp" / "test-output" / "e2e"
RUN_MARK = "Running Python"  # the app's first console line of every run
PREVIEW = "Preview: no files written"  # FR-15c
INVALID_RENDER = "Render: invalid input, no files written"  # FR-15c [P]
MODE_PREFIXES = ("Preview:", "Render:", "Render detection failed:")  # FR-15c mode lines
OUTPUT_SUFFIXES = (".scadbike.json", ".pdf", ".stl")  # FR-15c
SEAT_STAY = "Seat stay tube, true 3D (mm)"


# --- helpers ------------------------------------------------------------------------------

@pytest.fixture
def out(request) -> Path:
    path = OUT / request.node.name
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def session(out: Path, n: int = 1, folder: Path | None = None) -> AppSession:
    folder = folder if folder is not None else copy_design(out / "design")
    return AppSession(folder, out / f"shots-{n}", home=out / f"home-{n}")


def expected_numbers(values: dict) -> dict[str, float]:
    """The numbers dock for `values`, computed by the core."""
    frame, problems = check(values)
    assert not problems, problems  # the test's own data must be valid
    return parse_numbers(numbers_text(frame, []))


def expected_warnings(values: dict) -> list[str]:
    """The numbers dock's warning lines for `values`, computed by the core (FR-5)."""
    frame, problems = check(values)
    assert not problems, problems
    return warnings_text(frame).splitlines()


def assert_numbers(shown: dict[str, float], values: dict):
    """Same labels, and every value within 0.05 (display rounding to 0.1)."""
    expected = expected_numbers(values)
    assert list(shown) == list(expected)
    for key, value in expected.items():
        assert shown[key] == pytest.approx(value, abs=0.05), key


def shown(p, value) -> str:
    """How the Customizer shows a value: numbers with 2 decimals (step 0.01, FR-15b),
    choices by their label (FR-15b options), text as is."""
    if p.choices is not None:
        return value.capitalize()
    return value if isinstance(value, str) else f"{value:.2f}"


def options(p) -> list[str]:
    return [c.capitalize() for c in p.choices]


def set_value(app: AppSession, p, value) -> dict:
    if p.choices is not None:
        return app.choose(p.name, options(p), shown(p, value))
    if isinstance(value, str):
        return app.set_text(p.name, value)
    return app.set_number(p.name, value)


def same_design(a: dict, b: dict) -> bool:
    """FR-15c comparison: numbers equal after rounding to two decimals; text and choices
    as strings."""
    return set(a) == set(b) and all(
        a[k] == b[k] if isinstance(a[k], str) else round(a[k], 2) == round(b[k], 2)
        for k in a)


def outputs(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()
                  if p.is_file() and p.name.endswith(OUTPUT_SUFFIXES))


def output_paths(folder: Path, design_name: str) -> list[Path]:
    return [folder / f"{safe_name(design_name)}{s}" for s in OUTPUT_SUFFIXES]


def run_and_read_console(app: AppSession, key: str) -> list[str]:
    """Press `key` (F5 or F6); return the console lines of the run it started, once its
    mode line (a line starting "Preview" or "Render") is there."""
    runs = app.wait_console(lambda text: True).count(RUN_MARK)
    app.key(key)

    def done(text):
        return text.count(RUN_MARK) > runs and any(
            ln.startswith(MODE_PREFIXES) for ln in last_run_lines(text))
    return last_run_lines(app.wait_console(done))


def mode_lines(lines: list[str]) -> list[str]:
    return [ln for ln in lines if ln.startswith(MODE_PREFIXES)]


def write_lines(paths: list[Path]) -> str:
    return "Render: wrote " + ", ".join(map(str, paths))


# --- tests --------------------------------------------------------------------------------

def _new_value(p):
    """A valid non-default value for every input (the cumulative frame stays valid)."""
    if p.name == "design_name":
        return "E2E all_params 1"
    if p.choices is not None:
        return next(c for c in p.choices if c != p.default)
    if p.unit == "deg":
        step = 0.75
    elif p.name.endswith("_wall"):
        step = 0.15
    else:
        step = 1.25
    value = round(p.default + step, 2)
    assert p.minimum <= value <= p.maximum, p.name
    return value


def test_every_parameter_through_panel(out):
    """FR-1, FR-6 (PRD 7): every panel parameter is changed through the panel with real
    key and mouse events; after each change the panel shows the typed value and the
    numbers dock equals the core's numbers for the same values (within 0.05). A final F6
    writes a design JSON equal to every value typed, so each value reached the design
    (FR-15c)."""
    values = defaults()
    with session(out) as app:
        assert_numbers(app.numbers(), values)
        app.screenshot("start")
        for p in PARAMS:
            values[p.name] = _new_value(p)
            c = set_value(app, p, values[p.name])
            assert app.field(p.name, c)["text"] == shown(p, values[p.name])
            assert_numbers(parse_numbers(c["text"]), values)
            if p.name in ("layout", "fork_rake", "dropout_thickness", "bb_shell_width"):
                app.screenshot(f"after-{p.name}")
        for p in PARAMS:  # nothing else moved meanwhile
            assert app.field(p.name)["text"] == shown(p, values[p.name]), p.name
        lines = run_and_read_console(app, "F6")
        assert mode_lines(lines) == [write_lines(output_paths(app.folder,
                                                              values["design_name"]))]
        app.screenshot("f6")
    written = design_io.load(output_paths(app.folder, values["design_name"])[0])
    assert same_design(written, values)


def test_both_layouts(out):
    """FR-2, FR-6 (PRD 7 both layouts): the defaults' dock equals the core's numbers;
    with every input in which HW-1 differs from the defaults typed in (rear_old 123,
    front_old 94, stay dropout spacings 129: the note on O.L.D. in
    specs/reference-frames.md; and FR-5's chainstay inset, -2.98, a negative number) the
    dock shows HW-1's numbers and seat stay tube length, then FR-5's warning that the
    chainstays overhang the BB shell faces by 2.98 mm (the defaults have none); choosing
    Hellenic in the panel changes it to HW-2's hand-worked 580.7 mm, every number equals
    the core's for HW-2, and the warning stays the same."""
    typed = [p.name for p in PARAMS if HW1["values"][p.name] != defaults()[p.name]]
    assert typed == ["front_old", "rear_old", "cs_inset_bb", "cs_spacing_dropout",
                     "ss_spacing_dropout"]
    overhang = ["Warning: Chainstays overhang the BB shell faces by 2.98 mm (cs_inset_bb)."]
    with session(out) as app:
        assert_numbers(app.numbers(), defaults())
        assert warning_lines(app.census()["text"]) == expected_warnings(defaults()) == []
        for name in typed:
            app.set_number(name, HW1["values"][name])
        assert_numbers(app.numbers(), HW1["values"])
        assert app.numbers()[SEAT_STAY] == round(HW1["seat_stay_length_3d"], 1)
        assert warning_lines(app.census()["text"]) == expected_warnings(HW1["values"]) \
            == overhang
        layout = next(p for p in PARAMS if p.name == "layout")
        c = app.choose("layout", options(layout), "Hellenic")
        app.screenshot("hellenic")
        numbers = parse_numbers(c["text"])
        assert numbers[SEAT_STAY] == round(HW2["seat_stay_length_3d"], 1) == 580.7
        assert_numbers(numbers, HW2["values"])
        assert warning_lines(c["text"]) == expected_warnings(HW2["values"]) == overhang


def test_render_writes_outputs(out):
    """FR-12, FR-15c, FR-16, FR-17, FR-18, FR-20: F6 writes <name>.scadbike.json,
    <name>.pdf and <name>.stl in the design folder; the PDF passes check_pdf (3 pages),
    carries the required labels on the overview and the 1:1 side elevation, the overview's
    heading, the title block on every page and the print note on the 1:1 pages only; the
    STL passes check_stl; the JSON equals the panel values."""
    values = dict(defaults(), design_name="E2E render", top_tube_length=560.5)
    with session(out) as app:
        app.set_text("design_name", values["design_name"])
        app.set_number("top_tube_length", values["top_tube_length"])
        lines = run_and_read_console(app, "F6")
        app.screenshot("f6")
    json_path, pdf, stl = output_paths(app.folder, values["design_name"])
    assert mode_lines(lines) == [write_lines([json_path, pdf, stl])]
    assert outputs(app.folder) == sorted(p.name for p in (json_path, pdf, stl))
    check_pdf(pdf, 3)
    check_stl(stl)
    assert same_design(design_io.load(json_path), values)
    frame, _ = check(values)
    n, v = frame.numbers, values
    streams = pdf_tools.content_streams(pdf.read_bytes())
    for page in (1, 2):  # the overview and the 1:1 side elevation
        runs = [t for _, t, _, _, _ in pdf_tools.text_runs(streams[page - 1])]
        for text in (f"{v['seat_angle']:.1f}°", f"{v['head_angle']:.1f}°",
                     f"{v['seat_tube_length']:.1f}mm", "560.5mm",
                     f"{v['head_tube_length']:.1f}mm", f"{v['chainstay_length']:.1f}mm",
                     f"{v['bb_drop']:.1f}mm", f"{v['fork_length']:.1f}mm",
                     f"{v['fork_rake']:.1f}mm", f"Stack {n['stack']:.1f}mm",
                     f"Reach {n['reach']:.1f}mm", f"WB {n['wheelbase']:.1f}mm"):
            assert text in runs, (page, text)
    assert any(t.startswith("Overview - not to scale (1:")
               for _, t, _, _, _ in pdf_tools.text_runs(streams[0]))
    today = datetime.date.today().isoformat()
    for page in (1, 2, 3):
        text = pdf_tools.text(pdf, page=page)
        for s in ("E2E render", f"Date: {today}", "Layout: diamond", "Chainstay tube, true 3D"):
            assert s in text, (page, s)
        assert ("Print at 100 % / actual size" in text) == (page != 1), page


def test_invalid_writes_nothing(out):
    """FR-5: top tube length 50 (typed in the panel) cannot reach the head tube; the dock
    shows the problem text naming top_tube_length instead of numbers, and F6 prints the
    problem and "Render: invalid input, no files written" and writes no file. Then, with
    outputs present from a valid F6, an invalid F6 leaves them byte-identical (no new
    outputs, FR-5, FR-16)."""
    values = dict(defaults(), top_tube_length=50.0)
    _, problems = check(values)
    assert problems and any("top_tube_length" in p.params for p in problems)
    with session(out) as app:
        c = app.set_number("top_tube_length", 50.0)
        assert c["text"] == numbers_text(None, problems)
        assert c["text"].startswith(INVALID_HEADING) and "top_tube_length" in c["text"]
        app.screenshot("invalid")
        lines = run_and_read_console(app, "F6")
        app.screenshot("invalid-f6")
        assert mode_lines(lines) == [INVALID_RENDER]
        for p in problems:
            assert p.message in lines
        assert outputs(app.folder) == []

        app.set_number("top_tube_length", 550.0)  # valid again: F6 writes the outputs
        assert mode_lines(run_and_read_console(app, "F6"))[0].startswith("Render: wrote ")
        written = output_paths(app.folder, "Untitled")
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in written}
        c = app.set_number("top_tube_length", 50.0)
        assert c["text"] == numbers_text(None, problems)
        lines = run_and_read_console(app, "F6")
        app.screenshot("invalid-f6-after-valid")
        assert mode_lines(lines) == [INVALID_RENDER]
        assert outputs(app.folder) == sorted(p.name for p in written)
        assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in written} == before


def test_preview_writes_nothing(out):
    """FR-12, FR-12a, FR-16: changing values (auto preview) and F5 write no design JSON,
    PDF or STL; only F6 does."""
    with session(out) as app:
        app.set_number("seat_angle", 74.5)
        app.set_number("chainstay_length", 430.0)
        assert outputs(app.folder) == []
        lines = run_and_read_console(app, "F5")
        assert mode_lines(lines) == [PREVIEW]
        assert outputs(app.folder) == []
        app.screenshot("preview")
        lines = run_and_read_console(app, "F6")
        app.screenshot("f6")
        assert mode_lines(lines)[0].startswith("Render: wrote ")
        assert outputs(app.folder) == sorted(p.name for p in output_paths(app.folder,
                                                                           "Untitled"))


INPUT_CLASSES = {"QAbstractButton", "QAbstractSpinBox", "QLineEdit", "QComboBox",
                 "QTextEdit", "QPlainTextEdit", "QAbstractSlider", "QAbstractItemView"}


def test_dock_single_and_read_only(out):
    """FR-7: after five re-runs (and a panel change) exactly one dock named
    scadbike_numbers exists, and it holds no input widget: only a label with no text
    interaction (the test log's widget census)."""
    with session(out) as app:
        censuses = [app.rerun() for _ in range(5)]
        censuses.append(app.set_number("bb_drop", 72.0))
        app.screenshot("after-reruns")
        for c in censuses:
            assert c["docks"] == 1
            classes = {name for widget in c["dock_widgets"] for name in widget}
            assert "QLabel" in classes
            assert not classes & INPUT_CLASSES, classes & INPUT_CLASSES
            assert c["label_interaction"] == 0  # Qt.TextInteractionFlag.NoTextInteraction


def test_save_reopen(out):
    """FR-15a: values set in the panel, File > Save (Ctrl+S) writes frame.json beside
    frame.py; after quitting and reopening (a fresh app profile, so nothing comes from
    the app's session memory) and choosing the set, every panel value equals the value
    that was set (and saved in frame.json), and the dock shows the core's numbers for
    those values, the same as before quitting."""
    changes = {"design_name": "E2E saved", "seat_angle": 74.25, "layout": "hellenic",
               "hellenic_offset": 130.5, "steerer_wall": 1.75}
    by_name = {p.name: p for p in PARAMS}
    expected = dict(defaults(), **changes)
    with session(out, 1) as app:
        for name, value in changes.items():
            set_value(app, by_name[name], value)
        saved = app.census()
        for p in PARAMS:
            assert app.field(p.name, saved)["text"] == shown(p, expected[p.name]), p.name
        app.combo("Control_L+s")
        frame_json = app.wait_file(app.folder / "frame.json")
        app.screenshot("saved")
        app.quit()
    sets = json.loads(frame_json.read_text())["parameterSets"]
    assert list(sets) == ["New set 1"]
    stored = sets["New set 1"]  # the app stores every value as text
    assert set(stored) == set(expected)
    for p in PARAMS:
        want = expected[p.name]
        if isinstance(want, str):
            assert stored[p.name] == want, p.name
        else:
            assert round(float(stored[p.name]), 2) == want, p.name
    with session(out, 2, folder=app.folder) as app2:
        c = app2.choose_set("New set 1")
        app2.screenshot("reopened")
        for p in PARAMS:
            assert app2.field(p.name, c)["text"] == shown(p, expected[p.name]), p.name
        assert_numbers(parse_numbers(c["text"]), expected)
        assert c["text"] == saved["text"]


def to_app(design: Path, frame_json: Path):
    result = subprocess.run([sys.executable, "-m", "scadbike", "to-app", str(design),
                             str(frame_json)],
                            check=False, cwd=REPO, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_round_trip(out):
    """FR-15d, FR-15e, both directions. JSON -> `to-app` -> open in the app, choose the
    set, F6 -> the written <name>.scadbike.json equals the input (FR-15c rule). And
    app -> F6 JSON (equal to the panel values, FR-15c rule) -> `to-app` into a fresh
    frame.json -> open, choose the set -> the same panel values."""
    # JSON -> app -> JSON
    given = dict(defaults(), design_name="rt-in", layout="hellenic", seat_angle=73.75,
                 head_angle=71.5, top_tube_length=545.25, hellenic_offset=110.5,
                 seat_tube_od=31.8, chainstay_length=415.5)
    source = out / "given.scadbike.json"
    source.write_text(design_io.to_json(given))
    first = copy_design(out / "design")
    to_app(source, first / "frame.json")
    with session(out, 1, folder=first) as app:
        app.choose_set("rt-in")
        lines = run_and_read_console(app, "F6")
        app.screenshot("rt-in-f6")
    written = output_paths(first, "rt-in")
    assert mode_lines(lines) == [write_lines(written)]
    assert same_design(design_io.load(written[0]), given)

    # app -> JSON -> app
    by_name = {p.name: p for p in PARAMS}
    changes = {"design_name": "rt-out", "fork_rake": 47.5, "bb_drop": 68.25,
               "top_tube_wall": 0.65}
    expected = dict(defaults(), **changes)
    second = copy_design(out / "design-2")
    with session(out, 2, folder=second) as app:
        for name, value in changes.items():
            set_value(app, by_name[name], value)
        panel = app.census()
        lines = run_and_read_console(app, "F6")
    made = output_paths(second, "rt-out")
    assert mode_lines(lines) == [write_lines(made)]
    assert same_design(design_io.load(made[0]), expected)
    third = copy_design(out / "design-3")
    to_app(made[0], third / "frame.json")  # a fresh frame.json (FR-15d creates it)
    with session(out, 3, folder=third) as app3:
        c = app3.choose_set("rt-out")
        app3.screenshot("rt-out-reopened")
        for p in PARAMS:
            assert app3.field(p.name, c)["text"] == app.field(p.name, panel)["text"], p.name
            assert app3.field(p.name, c)["text"] == shown(p, expected[p.name]), p.name


def test_console_mode_line(out):
    """FR-15c: every run prints one mode line: F5 "Preview: no files written"; F6
    "Render: wrote" with every file it wrote (JSON, PDF, STL, absolute paths in the
    design folder)."""
    with session(out) as app:
        assert mode_lines(run_and_read_console(app, "F5")) == [PREVIEW]
        lines = run_and_read_console(app, "F6")
        app.screenshot("console-f6")
        assert mode_lines(lines) == [write_lines(output_paths(app.folder, "Untitled"))]
        assert mode_lines(run_and_read_console(app, "F5")) == [PREVIEW]
