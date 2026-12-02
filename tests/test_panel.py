# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""App layer, pure parts: the parameter panel calls (FR-1, FR-2, FR-15b), the
numbers dock text (FR-5, FR-6), F6 detection (FR-12a) and the F6 outputs with their one
console line (FR-12, FR-15c, FR-16).

The app's `add_parameter` and `export` are replaced by fakes that record their calls;
the expected calls come from PRD FR-15b and PythonSCAD 1.2.2's `add_parameter` keywords.
"""

import datetime
import json
import os
from pathlib import Path

import pytest
from data.reference_frames import HW1

from scadbike import design_io
from scadbike.drawing.sheet import NUMBER_LABELS
from scadbike.outputs import check_pdf
from scadbike.params import GROUPS, PARAMS, by_name, defaults
from scadbike.validate import Problem, check
from scadbike_app import dock, panel, render


class FakePanel:
    """Records add_parameter calls; returns `answers[name]` if given, else the default."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, name, default, **kwargs):
        self.calls.append((name, default, kwargs))
        return self.answers.get(name, default)


def _calls():
    fake = FakePanel()
    values = panel.read_values(fake)
    return fake, values


# --- panel.read_values ------------------------------------------------------------------

def test_every_param_registered_once_in_order():
    """FR-1: every input is in the panel, once each, in PARAMS order."""
    fake, _ = _calls()
    assert [c[0] for c in fake.calls] == [p.name for p in PARAMS]


def test_returns_defaults_from_a_default_panel():
    """FR-1: a panel that returns its defaults gives exactly defaults()."""
    _, values = _calls()
    assert values == defaults()


def test_returns_what_the_panel_returns():
    """FR-1: the values are the panel's, not the defaults."""
    fake = FakePanel({"head_angle": 71.25, "layout": "hellenic", "design_name": "Mine"})
    values = panel.read_values(fake)
    assert values["head_angle"] == 71.25
    assert values["layout"] == "hellenic" and values["design_name"] == "Mine"


def test_groups_and_units_in_labels():
    """FR-1: grouped (Geometry, Front end, Rear triangle, Tubes, Layout), unit in the label."""
    fake, _ = _calls()
    for (name, _default, kw), p in zip(fake.calls, PARAMS):
        assert kw["group"] == p.group and kw["group"] in GROUPS, name
        assert kw["description"].startswith(p.label), name
        if p.unit and p.hint is None:
            assert kw["description"] == f"{p.label} ({p.unit})", name


def test_head_angle_label():
    """FR-1: the panel label is "<label> (<unit>)"."""
    fake, _ = _calls()
    kw = {c[0]: c[2] for c in fake.calls}["head_angle"]
    assert kw["description"] == "Head tube angle (deg)"


def test_inset_label_carries_its_hint():
    """FR-15b, FR-5: a parameter's hint follows its label and unit, after "; ", so the
    panel says which sign of the chainstay inset is an overhang."""
    fake, _ = _calls()
    kw = {c[0]: c[2] for c in fake.calls}["cs_inset_bb"]
    assert kw["description"] == ("Chainstay inset at BB shell face (mm); positive: inside "
                                 "the shell face; negative: overhang")


def test_number_calls_are_float_step_range():
    """FR-15b: every number is a float parameter with step 0.01 and its 5.2 range; no
    max_length, no options."""
    fake, _ = _calls()
    numbers = [c for c in fake.calls if not isinstance(by_name(c[0]).default, str)]
    assert len(numbers) == len(PARAMS) - 2
    for name, default, kw in numbers:
        p = by_name(name)
        assert type(default) is float and default == p.default, name
        assert kw["step"] == 0.01, name
        assert kw["range"] == [p.minimum, p.maximum], name
        assert set(kw) == {"description", "group", "range", "step"}, name


def test_layout_is_a_labelled_choice():
    """FR-2, FR-15b: layout uses options {"diamond": "Diamond", "hellenic": "Hellenic"}."""
    fake, _ = _calls()
    _name, default, kw = next(c for c in fake.calls if c[0] == "layout")
    assert default == "diamond"
    assert kw == {"description": "Layout", "group": "Layout",
                  "options": {"diamond": "Diamond", "hellenic": "Hellenic"}}


def test_design_name_is_text():
    """FR-15b: design_name is a text parameter (no range, step, max_length or options)."""
    fake, _ = _calls()
    _name, default, kw = next(c for c in fake.calls if c[0] == "design_name")
    assert default == "Untitled"
    assert kw == {"description": "Design name", "group": "Layout"}


def test_rounded_to_two_decimals():
    """FR-15c: values are used and stored rounded to two decimals; text is unchanged."""
    values = dict(defaults(), head_angle=71.23456, bb_drop=70.005000001, design_name="A.b")
    out = panel.rounded(values)
    assert out["head_angle"] == 71.23 and out["bb_drop"] == 70.01
    assert out["design_name"] == "A.b" and out["layout"] == "diamond"
    assert set(out) == set(values)


# --- dock text --------------------------------------------------------------------------

def test_dock_shows_every_number_with_unit():
    """FR-6: every derived number, labelled with its unit, to 0.1; stack and reach shown."""
    frame, problems = check(dict(HW1["values"]))
    assert not problems
    text = dock.numbers_text(frame, [])
    lines = text.splitlines()
    assert lines[0] == f"Stack (mm): {frame.numbers['stack']:.1f}"
    assert lines[1] == f"Reach (mm): {frame.numbers['reach']:.1f}"
    assert f"Trail (mm): {frame.numbers['trail']:.1f}" in lines
    assert f"TT slope (deg): {frame.numbers['top_tube_slope']:.1f}" in lines
    # One down tube row: PRD 5.3's down_tube_length, which is the down
    # tube's own length by definition (BB to the down tube/head tube joint).
    assert [line for line in lines if line.startswith("Down tube")] == [
        f"Down tube length (mm): {frame.numbers['down_tube_length']:.1f}"]
    assert frame.numbers["tube_length:down_tube"] == frame.numbers["down_tube_length"]
    # Every other key of frame.numbers is shown with its unit and its value to 0.1. A
    # right-side tube equal to its left mirror shares the left one's line (PRD 5.4).
    expected = set()
    for key, value in frame.numbers.items():
        if key == "tube_length:down_tube":
            continue
        label = NUMBER_LABELS[key.removesuffix("_r") + "_l" if key.endswith("_r") else key]
        line = (f"TT slope (deg): {value:.1f}" if key == "top_tube_slope"
                else f"{label} (mm): {value:.1f}")
        assert line in lines, key
        expected.add(line)
    assert len(lines) == len(expected)  # nothing extra or substituted


def test_dock_text_shows_warning():
    """FR-5, FR-6: the dock shows the numbers, then a newline and one "Warning: <message>"
    line per design warning (HW-1: chainstays overhanging the BB shell); without warnings
    (the defaults) or with invalid input, exactly what it showed before."""
    frame, problems = check(dict(HW1["values"]))
    assert dock.dock_text(frame, problems) == (
        dock.numbers_text(frame, problems) + "\nWarning: Chainstays overhang the BB shell "
        "faces by 2.98 mm (cs_inset_bb).")
    frame, problems = check(defaults())
    assert dock.dock_text(frame, problems) == dock.numbers_text(frame, problems)
    assert "Warning" not in dock.dock_text(frame, problems)
    frame, problems = check(dict(HW1["values"], head_angle=95.0))
    assert frame is None
    assert dock.dock_text(frame, problems) == dock.numbers_text(frame, problems)


def test_dock_shows_problems_instead_of_numbers():
    """FR-5: invalid input shows every problem message, no numbers."""
    problems = [Problem(("head_angle",), "Head tube angle must be between 45 and 89 deg "
                                         "(head_angle)."),
                Problem(("bb_drop",), "Bottom bracket drop is too big (bb_drop).")]
    text = dock.numbers_text(None, problems)
    assert text.splitlines() == ["Invalid input, no files written:",
                                 "- " + problems[0].message, "- " + problems[1].message]
    assert "mm):" not in text


def test_test_log_only_with_env_flag(tmp_path):
    """FR-7 (test log): the dock writes its test log only when SCADBIKE_TEST_LOG=1;
    without it (normal use) there is no log path, so nothing is written."""
    assert dock.test_log_path(tmp_path, environ={}) is None
    assert dock.test_log_path(tmp_path, environ={"SCADBIKE_TEST_LOG": "0"}) is None
    assert dock.test_log_path(tmp_path, environ={"SCADBIKE_TEST_LOG": ""}) is None
    assert (dock.test_log_path(tmp_path, environ={"SCADBIKE_TEST_LOG": "1"})
            == tmp_path / "scadbike-numbers.log")


class _FakeQt:
    """Stand-ins for the PyQt6.QtWidgets classes the census looks for."""
    class QWidget: pass
    class QDockWidget(QWidget): pass
    class QScrollArea(QWidget): pass
    class QComboBox(QWidget): pass
    class QPlainTextEdit(QWidget): pass
    class QLabel(QWidget): pass
    class QAbstractSpinBox(QWidget): pass
    class QLineEdit(QWidget): pass
    class QCheckBox(QWidget): pass


class _FakeWidget:
    """A widget with only the methods the census calls; finds nothing unless given."""

    def __init__(self, children=(), parent=None, text=""):
        self.children, self.parent, self._text = list(children), parent, text

    def findChild(self, cls, name=""):
        return None

    def findChildren(self, cls, name="", options=None):
        return [c for c in self.children if isinstance(c, cls)]

    def parentWidget(self):
        return self.parent

    def text(self):
        return self._text


class _FakeLabel(_FakeQt.QLabel, _FakeWidget):
    def __init__(self, text="", parent=None):
        _FakeWidget.__init__(self, parent=parent, text=text)

    def textInteractionFlags(self):
        return type("Flags", (), {"value": 0})()

    def metaObject(self):
        return None


class _FakeDock(_FakeQt.QDockWidget, _FakeWidget):
    def __init__(self, content=None, children=()):
        _FakeWidget.__init__(self, children=children)
        self.content = content

    def widget(self):
        return self.content


def test_test_log_census_records_missing_widgets_as_none():
    """FR-7 (test log): if the app lacks a widget the census looks for (the
    Customizer, its scroll area, preset box, the console, or a parameter row's input),
    the log records None instead of raising, so the test log can never stop a design run."""
    content = _FakeLabel("Stack (mm): 549.9")
    dock_widget = _FakeDock(content)
    window = _FakeWidget(children=[dock_widget])  # no Customizer, no console
    log = dock.census(window, dock_widget, _FakeQt, None)
    assert log["text"] == "Stack (mm): 549.9" and log["docks"] == 1
    assert log["fields"] is None and log["preset"] is None
    assert log["scroll"] is None and log["console"] is None
    assert log["dock_widgets"] == [["_FakeLabel"]]

    # A Customizer without scroll area or preset box, and a parameter label whose row
    # has no input widget (and one with no parent at all).
    row = _FakeWidget()
    orphan = _FakeLabel("orphan")
    in_row = _FakeLabel("seat angle", parent=_FakeWidget(parent=row))
    customizer = _FakeDock(children=[orphan, in_row])
    window = type("W", (_FakeWidget,), {
        "findChild": lambda self, cls, name="": customizer if cls is _FakeQt.QDockWidget
        else None})(children=[dock_widget])
    log = dock.census(window, dock_widget, _FakeQt, None)
    assert log["fields"] == {"orphan": {"rect": None, "text": None},
                             "seat angle": {"rect": None, "text": None}}
    assert log["preset"] is None and log["scroll"] is None


# --- F6 detection (FR-12a) --------------------------------------------------------------

def _fake_export(writes: bool, seen: list):
    def export(solid, path):
        seen.append(Path(path))
        if writes:
            Path(path).write_text("solid probe\nendsolid probe\n")
    return export


def test_render_detected_when_export_writes(tmp_path):
    """FR-12a: export() wrote the probe file -> F6; the probe is deleted afterwards."""
    seen = []
    assert render.is_full_render(_fake_export(True, seen), "solid", tmp_path) is True
    assert len(seen) == 1 and seen[0].parent.parent == tmp_path
    assert list(tmp_path.iterdir()) == []


def test_preview_detected_when_export_is_a_no_op(tmp_path):
    """FR-12a: export() silently did nothing -> preview; nothing is left behind."""
    seen = []
    assert render.is_full_render(_fake_export(False, seen), "solid", tmp_path) is False
    assert list(tmp_path.iterdir()) == []


def test_probe_path_is_fresh_each_time(tmp_path):
    """FR-12a: every probe goes to a fresh, unique name, so a stale file cannot pass."""
    seen = []
    export = _fake_export(True, seen)
    render.is_full_render(export, "solid", tmp_path)
    render.is_full_render(export, "solid", tmp_path)
    assert seen[0] != seen[1] and not seen[1].exists()


def test_probe_cleanup_failure_is_reported(tmp_path, monkeypatch):
    """FR-12a, "nothing fails silently": a probe folder that cannot be removed is named
    in one console line, and detection still answers."""
    def no_rmtree(path, *a, **kw):
        raise PermissionError("denied")
    monkeypatch.setattr(render.shutil, "rmtree", no_rmtree)
    lines = []
    assert render.is_full_render(_fake_export(True, []), "solid", tmp_path, lines.append)
    (left,) = list(tmp_path.iterdir())
    assert lines == [f"Probe cleanup failed: {left} left behind: denied"]


def test_stale_file_does_not_fake_a_render(tmp_path):
    """FR-12a: the probe never reuses an existing path, so an earlier file cannot make a
    preview look like F6."""
    seen = []
    render.is_full_render(_fake_export(True, seen), "solid", tmp_path)
    seen[0].parent.mkdir()
    seen[0].write_text("stale")  # recreate the old probe file
    assert render.is_full_render(_fake_export(False, []), "solid", tmp_path) is False


# --- console line and outputs (FR-12, FR-15c, FR-16) ------------------------------------

def test_preview_line():
    """FR-15c: a preview prints exactly "Preview: no files written"."""
    assert render.PREVIEW_LINE == "Preview: no files written"


def test_render_invalid_line():
    """FR-15c, FR-5: F6 with invalid input names the mode and writes nothing."""
    assert render.INVALID_RENDER_LINE == "Render: invalid input, no files written"


def test_output_paths_use_safe_name(tmp_path):
    """FR-15c: <name>.scadbike.json, .pdf, .stl in the design folder, name made safe."""
    paths = render.output_paths(tmp_path, "My frame/2")
    assert paths == [tmp_path / "My_frame_2.scadbike.json", tmp_path / "My_frame_2.pdf",
                     tmp_path / "My_frame_2.stl"]


@pytest.mark.pythonscad
def test_render_writes_three_checked_files(tmp_path):
    """FR-12, FR-15c, FR-13: F6 with valid input writes the design JSON (values rounded to
    two decimals, loads back equal), a 3-page PDF and an STL, and says so in one line."""
    values = panel.rounded(dict(HW1["values"], design_name="Test frame", head_angle=72.0))
    frame, problems = check(values)
    assert not problems
    lines = []
    render.write_outputs(frame, values, tmp_path, "2026-12-01", lines.append)
    json_path, pdf, stl = render.output_paths(tmp_path, "Test frame")
    assert lines == [f"Render: wrote {json_path}, {pdf}, {stl}"]
    assert design_io.load(json_path) == values
    assert json.loads(json_path.read_text())["format_version"] == 2
    check_pdf(pdf, 3)
    assert stl.stat().st_size > 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        p.name for p in (json_path, pdf, stl))


GOOD_STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\n" \
           b"vertex 0 1 0\nendloop\nendfacet\nendsolid t\n"

# A valid design whose side view is wider than FR-21's 5000 mm page limit:
# its 1:1 side elevation (page 2) would be 5634 x 1901 mm.
HUGE = dict(HW1["values"], design_name="Huge", seat_tube_length=2000.0,
            top_tube_length=2000.0, chainstay_length=2000.0, fork_length=2000.0,
            head_tube_length=600.0)
TOO_LARGE = ("PDF not built (PageTooLarge: page would be 5634 x 1901 mm; the limit is "
             "5000 mm per side)")


def test_render_failure_is_reported_not_silent(tmp_path, monkeypatch):
    """FR-16, FR-15c: a failed write keeps the old file, and the console line says which
    files were written and which failed."""
    values = panel.rounded(dict(HW1["values"], design_name="Fail"))
    frame, _ = check(values)
    json_path, pdf, stl = render.output_paths(tmp_path, "Fail")
    pdf.write_bytes(b"old")

    monkeypatch.setattr(render, "make_pdf", lambda *a: b"not a pdf")
    monkeypatch.setattr(render, "_stl_bytes", lambda *a: GOOD_STL)
    lines = []
    render.write_outputs(frame, values, tmp_path, "2026-12-01", lines.append)
    assert len(lines) == 1
    assert lines[0].startswith(f"Render: wrote {json_path}; FAILED {pdf}: OutputError: ")
    assert pdf.read_bytes() == b"old"
    assert not stl.exists()


def test_unexpected_build_error_is_reported_then_raised(tmp_path, monkeypatch):
    """FR-15c, FR-16, "nothing fails silently": an unexpected error
    while building an output (e.g. a pythonscad RuntimeError rendering the STL) gives the
    one build-failure mode line, writes no file at all, then propagates."""
    values = panel.rounded(dict(HW1["values"], design_name="Boom"))
    frame, _ = check(values)

    def broken_stl(*args):
        raise RuntimeError("export exploded")
    monkeypatch.setattr(render, "_stl_bytes", broken_stl)
    lines = []
    with pytest.raises(RuntimeError, match="export exploded"):
        render.write_outputs(frame, values, tmp_path, "2026-12-01", lines.append)
    assert lines == ["Render: STL not built (RuntimeError: export exploded), "
                     "no files written"]
    assert list(tmp_path.iterdir()) == []


def test_page_too_large_writes_nothing(tmp_path, monkeypatch):
    """FR-21, FR-15c, FR-16: a valid design whose page would exceed
    5000 mm gets one mode line "Render: <message>, no files written"; no output is
    written or replaced, the old JSON, PDF and STL stay as they were, and nothing is
    raised. Every output is built before any is written."""
    values = panel.rounded(HUGE)
    frame, problems = check(values)
    assert problems == []
    old = {}
    for path in render.output_paths(tmp_path, "Huge"):
        path.write_bytes(b"old " + path.suffix.encode())
        old[path] = path.read_bytes()
    built = []
    monkeypatch.setattr(render, "_stl_bytes", lambda *a: built.append(a) or GOOD_STL)
    lines = []
    render.write_outputs(frame, values, tmp_path, "2026-12-01", lines.append)
    assert lines == [f"Render: {TOO_LARGE}, no files written"]
    assert {p: p.read_bytes() for p in old} == old
    assert sorted(tmp_path.iterdir()) == sorted(old)


def test_stl_build_failure_writes_nothing(tmp_path, monkeypatch):
    """FR-12, FR-15c, FR-16: an STL export that wrote nothing (OutputError while
    building) gives the build-failure mode line; the JSON and PDF are not written
    either, and nothing is raised."""
    values = panel.rounded(dict(HW1["values"], design_name="NoStl"))
    frame, _ = check(values)

    def empty_stl(*args):
        raise render.OutputError("render.stl: no file written")
    monkeypatch.setattr(render, "_stl_bytes", empty_stl)
    lines = []
    render.write_outputs(frame, values, tmp_path, "2026-12-01", lines.append)
    assert lines == ["Render: STL not built (OutputError: render.stl: no file written), "
                     "no files written"]
    assert list(tmp_path.iterdir()) == []


def test_probe_export_error_gets_a_mode_line(tmp_path):
    """FR-15c, FR-12a and the "silent failure" anti-goal (PRD section 2): an error other
    than OSError from the probe export gives one mode line naming it; nothing is written
    and the run does not raise."""
    def export(solid, path):
        raise RuntimeError("probe exploded")
    values = panel.rounded(dict(HW1["values"]))
    frame, problems = check(values)
    lines = []
    render.finish_run(export, "solid", tmp_path, frame, values, problems, "2026-12-01",
                      lines.append)
    assert lines == ["Render detection failed: RuntimeError: probe exploded"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only folder")
def test_unwritable_folder_is_reported_and_writes_nothing(tmp_path):
    """FR-15c, FR-12a: if the F6 probe cannot be made (read-only design folder), the run
    says so in one line, does not raise, and writes nothing."""
    folder = tmp_path / "ro"
    folder.mkdir()
    folder.chmod(0o555)
    values = panel.rounded(dict(HW1["values"]))
    frame, problems = check(values)
    lines, seen = [], []
    try:
        render.finish_run(_fake_export(True, seen), "solid", folder, frame, values,
                          problems, "2026-12-01", lines.append)
    finally:
        folder.chmod(0o755)
    assert len(lines) == 1
    assert lines[0].startswith(f"Render detection failed: {folder} is not writable: ")
    assert seen == [] and list(folder.iterdir()) == []


def test_finish_run_modes(tmp_path):
    """FR-15c: one mode line per run: preview, or F6 with invalid input."""
    values = panel.rounded(dict(HW1["values"]))
    frame, problems = check(values)
    lines = []
    render.finish_run(_fake_export(False, []), "solid", tmp_path, frame, values, problems,
                      "2026-12-01", lines.append)
    bad = [Problem(("bb_drop",), "bad")]
    render.finish_run(_fake_export(True, []), "solid", tmp_path, None, values, bad,
                      "2026-12-01", lines.append)
    assert lines == [render.PREVIEW_LINE, render.INVALID_RENDER_LINE]
    assert list(tmp_path.iterdir()) == []


def test_today_is_iso():
    """FR-20: the title block date is today's ISO date."""
    assert render.today() == datetime.date.today().isoformat()
