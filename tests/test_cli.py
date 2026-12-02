# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Command line: FR-5, FR-13, FR-14, FR-15b/c/d, FR-16.

Every command runs as a real subprocess (`python -m scadbike ...`). Expected outputs come
from the PRD and the app's own saved file (tests/data/app_frame.json, a byte copy of a
parameter-set file PythonSCAD 1.2.2 wrote), not from the CLI code.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pdf_tools
import pytest
from test_warnings import FLOATING

from data.reference_frames import HW1, HW2, PUBLISHED_FRAMES, actual_top_tube
from scadbike import cli
from scadbike.design_io import FORMAT_VERSION, to_json
from scadbike.outputs import check_pdf

ROOT = Path(__file__).resolve().parent.parent
APP_FRAME = Path(__file__).resolve().parent / "data" / "app_frame.json"
SKIPPED = "STL skipped: pythonscad module not available"


def run(*args, python: tuple[str, ...] = (sys.executable,), env=None):
    return subprocess.run([*python, "-m", "scadbike", *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT, env=env, timeout=600)


def write_design(path: Path, values: dict) -> Path:
    path.write_text(to_json(values))
    return path


def write_raw(path: Path, values: dict, **top) -> Path:
    """A design document written without validation, for invalid inputs."""
    doc = {"format_version": FORMAT_VERSION, "values": values, **top}
    path.write_text(json.dumps(doc))
    return path


def files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


# --- DESIGN.json -> PDF (and STL) -------------------------------------------------------

def test_hw1_writes_checked_pdf_and_skips_stl_on_request(tmp_path):
    """FR-14, FR-17: `python -m scadbike design.json --no-stl` writes a 3-page PDF next
    to the JSON (name from the file name minus .scadbike.json) and no STL."""
    design = write_design(tmp_path / "sample.scadbike.json", HW1["values"])
    result = run(design, "--no-stl")
    assert result.returncode == 0, result.stderr
    assert files(tmp_path) == ["sample.pdf", "sample.scadbike.json"]
    check_pdf(tmp_path / "sample.pdf", 3)
    assert "sample.pdf" in result.stdout


def test_cli_prints_no_warning(tmp_path):
    """FR-5, FR-14: a design warning (HW-1's chainstays overhang the BB shell faces) is
    not printed on the command line, on either stream. The design still builds: exit 0,
    and the PDF it writes carries the warning in its title block."""
    design = write_design(tmp_path / "sample.scadbike.json", HW1["values"])
    result = run(design, "--no-stl")
    assert result.returncode == 0, result.stderr
    assert "Warning" not in result.stdout and "Warning" not in result.stderr
    check_pdf(tmp_path / "sample.pdf", 3)
    assert ("Warning: Chainstays overhang the BB shell faces by 2.98 mm (cs_inset_bb)."
            in pdf_tools.text(tmp_path / "sample.pdf", 1))


def test_plain_json_name_gives_same_base(tmp_path):
    """FR-14: a design named design.json writes design.pdf beside it."""
    design = write_design(tmp_path / "design.json", HW2["values"])
    result = run(design, "--no-stl")
    assert result.returncode == 0, result.stderr
    assert files(tmp_path) == ["design.json", "design.pdf"]


@pytest.mark.pythonscad
def test_hw1_writes_checked_stl(tmp_path):
    """FR-14, FR-12: with the pythonscad module importable, the STL is written beside
    the JSON and passes the STL check."""
    from scadbike_3d.stl import check_stl
    design = write_design(tmp_path / "sample.scadbike.json", HW1["values"])
    result = run(design)
    assert result.returncode == 0, result.stderr
    assert files(tmp_path) == ["sample.pdf", "sample.scadbike.json", "sample.stl"]
    check_pdf(tmp_path / "sample.pdf", 3)
    check_stl(tmp_path / "sample.stl")


@pytest.mark.pythonscad
def test_floating_chainstay_writes_pdf_and_stl(tmp_path):
    """FR-5, FR-14: a design whose chainstays' whole joint lies past the BB shell faces
    (test_warnings.FLOATING: 19 mm chainstays at inset -20) is warned, not refused. The
    command line exits 0 and writes the PDF and the STL, which pass their checks; the PDF's
    title block carries the 20.00 mm overhang warning, and the command line prints none."""
    from scadbike_3d.stl import check_stl
    design = write_design(tmp_path / "floating.scadbike.json", FLOATING)
    result = run(design)
    assert result.returncode == 0, result.stderr
    assert files(tmp_path) == ["floating.pdf", "floating.scadbike.json", "floating.stl"]
    check_pdf(tmp_path / "floating.pdf", 3)
    check_stl(tmp_path / "floating.stl")
    assert "Warning" not in result.stdout and "Warning" not in result.stderr
    assert ("Warning: Chainstays overhang the BB shell faces by 20.00 mm (cs_inset_bb)."
            in pdf_tools.text(tmp_path / "floating.pdf", 1))


def test_without_pythonscad_writes_pdf_and_says_stl_skipped(tmp_path):
    """FR-14: when pythonscad is not importable the PDF is still written, the skip is
    stated, and the exit code is 0. `python -S` drops site-packages, so pythonscad is
    genuinely absent; the repository root on PYTHONPATH provides scadbike."""
    design = write_design(tmp_path / "sample.scadbike.json", HW1["values"])
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    probe = subprocess.run([sys.executable, "-S", "-c", "import pythonscad"],
                           capture_output=True, env=env, cwd=ROOT)
    assert probe.returncode != 0, "pythonscad must be hidden for this test"
    result = run(design, python=(sys.executable, "-S"), env=env)
    assert result.returncode == 0, result.stderr
    assert SKIPPED in result.stdout
    assert files(tmp_path) == ["sample.pdf", "sample.scadbike.json"]
    check_pdf(tmp_path / "sample.pdf", 3)


def test_invalid_design_exits_1_names_param_writes_nothing(tmp_path):
    """FR-5, FR-14: head_angle 95 is invalid: exit 1, every problem on stderr as
    "- message" naming head_angle, no file written."""
    design = write_raw(tmp_path / "bad.scadbike.json", dict(HW1["values"], head_angle=95))
    result = run(design)
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert any(line.startswith("- ") and "head_angle" in line for line in lines)
    assert files(tmp_path) == ["bad.scadbike.json"]


def test_unsolvable_design_exits_1_writes_nothing(tmp_path):
    """FR-5: a design that passes the range checks but fails validation (wall >= OD/2)
    reports the parameters involved and writes nothing."""
    design = write_raw(tmp_path / "bad.json", dict(HW1["values"], top_tube_wall=5.0,
                                                   top_tube_od=10.0))
    result = run(design)
    assert result.returncode == 1
    assert any(line.startswith("- ") and "top_tube_wall" in line
               for line in result.stderr.splitlines())
    assert files(tmp_path) == ["bad.json"]


def test_every_problem_is_listed(tmp_path):
    """FR-5: all problems are reported, not just the first."""
    design = write_raw(tmp_path / "bad.json",
                       dict(HW1["values"], head_angle=95, seat_angle=30))
    result = run(design)
    assert result.returncode == 1
    problems = [line for line in result.stderr.splitlines() if line.startswith("- ")]
    assert any("head_angle" in p for p in problems)
    assert any("seat_angle" in p for p in problems)


def test_missing_or_malformed_design_exits_1(tmp_path):
    """FR-14: an unreadable or non-JSON design is an error with a message; nothing
    written."""
    result = run(tmp_path / "nope.json")
    assert result.returncode == 1 and result.stderr.strip()
    (tmp_path / "junk.json").write_text("{not json")
    result = run(tmp_path / "junk.json")
    assert result.returncode == 1 and result.stderr.startswith("- ")
    assert files(tmp_path) == ["junk.json"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_read_only_folder_exits_2_and_keeps_previous_pdf(tmp_path):
    """FR-16, FR-14: when the output cannot be written, exit 2 and the previous PDF is
    unchanged."""
    design = write_design(tmp_path / "sample.scadbike.json", HW1["values"])
    (tmp_path / "sample.pdf").write_bytes(b"previous pdf")
    tmp_path.chmod(0o555)
    try:
        result = run(design, "--no-stl")
    finally:
        tmp_path.chmod(0o755)
    assert result.returncode == 2
    assert result.stderr.strip()
    assert (tmp_path / "sample.pdf").read_bytes() == b"previous pdf"
    assert files(tmp_path) == ["sample.pdf", "sample.scadbike.json"]


@pytest.mark.parametrize("ref", PUBLISHED_FRAMES, ids=lambda r: r["name"])
def test_published_frames_run(tmp_path, ref):
    """FR-14 on the published reference frames (tests/data/reference_frames.py): each one, with its top
    tube derived from the published reach and stack and rounded to the two decimals a
    design carries (FR-15b), runs to exit 0 with a valid PDF."""
    top_tube = actual_top_tube(ref["values"], ref["reach"], ref["stack"])
    values = dict(ref["values"], top_tube_length=round(top_tube, 2))
    design = write_design(tmp_path / "ref.json", values)
    result = run(design, "--no-stl")
    assert result.returncode == 0, result.stderr
    check_pdf(tmp_path / "ref.pdf", 3)


def test_usage_error_exits_nonzero(tmp_path):
    """FR-14: a wrong command line is an error with a message, never a crash."""
    for args in ([], ["a.json", "b.json"], ["to-app", "a.json"], ["a.json", "--bogus"]):
        result = run(*args)
        assert result.returncode == 1, args
        assert "usage" in result.stderr.lower(), args
        assert "Traceback" not in result.stderr


# --- to-app -----------------------------------------------------------------------------

def two_decimals(**overrides) -> dict:
    """HW-1 with a name, a two-decimal angle and an integer-valued length."""
    return {**HW1["values"], "design_name": "sample 1", "seat_angle": 73.25, **overrides}


def app_file(tmp_path: Path) -> Path:
    frame = tmp_path / "frame.json"
    frame.write_bytes(APP_FRAME.read_bytes())
    return frame


def test_to_app_adds_new_set_in_app_format(tmp_path):
    """FR-15d: the design becomes a new set named after design_name; values are the
    app's strings (17 significant digits, as PythonSCAD 1.2.2 saves them), keys sorted
    as the app writes them; other sets and keys are unchanged; the warning about frame.py is shown."""
    values = two_decimals()
    design = write_design(tmp_path / "sample_1.scadbike.json", values)
    frame = app_file(tmp_path)
    result = run("to-app", design, frame)
    assert result.returncode == 0, result.stderr
    assert "frame.py" in result.stdout + result.stderr
    doc = json.loads(frame.read_text())
    original = json.loads(APP_FRAME.read_text())
    assert doc["fileFormatVersion"] == original["fileFormatVersion"]
    assert list(doc["parameterSets"]) == [*original["parameterSets"], "sample 1"]
    for name, old in original["parameterSets"].items():
        assert doc["parameterSets"][name] == old
    new = doc["parameterSets"]["sample 1"]
    assert list(new) == sorted(values)
    assert all(isinstance(v, str) for v in new.values())
    assert new["seat_angle"] == "73.25"
    assert new["seat_tube_length"] == "540"
    assert new["layout"] == "diamond" and new["design_name"] == "sample 1"
    for name, value in values.items():
        if isinstance(value, str):
            assert new[name] == value
        else:
            assert float(new[name]) == value
            assert new[name] == f"{value:.17g}"
    assert files(tmp_path) == ["frame.json", "sample_1.scadbike.json"]


def test_to_app_keeps_app_bytes(tmp_path):
    """FR-15d: every other set is kept unchanged; for a file in the app's own layout the
    existing text is byte-identical, only the new set is inserted."""
    design = write_design(tmp_path / "p.scadbike.json", two_decimals())
    frame = app_file(tmp_path)
    assert run("to-app", design, frame).returncode == 0
    old, new = APP_FRAME.read_text(), frame.read_text()
    head = old[: old.rindex("        }\n    }\n}\n")]
    assert new.startswith(head + "        },\n        \"sample 1\": {\n")
    assert new.endswith("        }\n    }\n}\n")


def test_to_app_round_trips_through_float(tmp_path):
    """FR-15b/c: a value stored by to-app reads back as the same number (the app
    parses the string with full precision)."""
    values = two_decimals(fork_rake=44.95, bb_drop=70.1)
    design = write_design(tmp_path / "p.json", values)
    frame = app_file(tmp_path)
    assert run("to-app", design, frame).returncode == 0
    new = json.loads(frame.read_text())["parameterSets"]["sample 1"]
    assert new["fork_rake"] == "44.950000000000003"
    assert float(new["bb_drop"]) == 70.1


def _refused(tmp_path, design: Path, frame: Path, needle: str):
    before = frame.read_bytes() if frame.exists() else None
    names = files(tmp_path)
    result = run("to-app", design, frame)
    assert result.returncode == 1, result.stdout
    problems = [line for line in result.stderr.splitlines() if line.startswith("- ")]
    assert problems, result.stderr
    assert any(needle in p for p in problems), problems
    assert (frame.read_bytes() if frame.exists() else None) == before
    assert files(tmp_path) == names


def test_to_app_refuses_existing_set_name(tmp_path):
    """FR-15d: refused when a set named design_name already exists."""
    design = write_design(tmp_path / "p.json", two_decimals(design_name="road"))
    _refused(tmp_path, design, app_file(tmp_path), "road")


def test_to_app_refuses_more_than_two_decimals(tmp_path):
    """FR-15d, FR-15b: refused when any value has more than two decimals; the
    parameter is named."""
    design = write_design(tmp_path / "p.json", two_decimals(fork_rake=45.125))
    _refused(tmp_path, design, app_file(tmp_path), "fork_rake")


def test_to_app_refuses_float_noise(tmp_path):
    """FR-15d: 0.1 + 0.2 style noise is more than two decimals too."""
    design = write_design(tmp_path / "p.json", two_decimals(bb_drop=70.30000000000001))
    _refused(tmp_path, design, app_file(tmp_path), "bb_drop")


def test_to_app_refuses_fr5_failure(tmp_path):
    """FR-15d, FR-5: refused when the design is invalid (out of range, unsolvable)."""
    design = write_raw(tmp_path / "p.json", two_decimals(head_angle=95))
    _refused(tmp_path, design, app_file(tmp_path), "head_angle")
    design = write_raw(tmp_path / "q.json", two_decimals(top_tube_wall=5.0, top_tube_od=10.0))
    _refused(tmp_path, design, app_file(tmp_path), "top_tube_wall")


def test_to_app_refuses_unknown_keys(tmp_path):
    """FR-15d: a key that is not a panel parameter is refused (the app's Save would
    drop it), in the values or at the top level."""
    design = write_raw(tmp_path / "p.json", dict(two_decimals(), colour="red"))
    _refused(tmp_path, design, app_file(tmp_path), "colour")
    design = write_raw(tmp_path / "q.json", two_decimals(), notes="x")
    _refused(tmp_path, design, app_file(tmp_path), "notes")


def test_to_app_checks_format_version_and_does_not_copy_it(tmp_path):
    """FR-15d: the format version is checked (a wrong one is refused) and never copied
    into the set."""
    design = tmp_path / "p.json"
    design.write_text(json.dumps({"format_version": 1, "values": two_decimals()}))
    _refused(tmp_path, design, app_file(tmp_path), "format_version")
    design = write_design(tmp_path / "ok.json", two_decimals())
    frame = app_file(tmp_path)
    assert run("to-app", design, frame).returncode == 0
    assert "format_version" not in json.loads(frame.read_text())["parameterSets"]["sample 1"]


@pytest.mark.parametrize("text", [
    "{not json",
    "[]",
    '{"parameterSets": {}}',
    '{"fileFormatVersion": "2", "parameterSets": {}}',
    '{"fileFormatVersion": "1"}',
    '{"fileFormatVersion": "1", "parameterSets": []}',
    '{"fileFormatVersion": "1", "parameterSets": {"a": "b"}}',
], ids=["not-json", "array", "no-version", "version-2", "no-sets", "sets-list",
        "set-not-object"])
def test_to_app_refuses_non_parameter_set_file(tmp_path, text):
    """FR-15d: refused when frame.json is not a parameter-set file (as PythonSCAD 1.2.2 writes it:
    an object with fileFormatVersion "1" and parameterSets mapping names to objects)."""
    design = write_design(tmp_path / "p.json", two_decimals())
    frame = tmp_path / "frame.json"
    frame.write_text(text)
    _refused(tmp_path, design, frame, "frame.json")


def test_to_app_creates_missing_frame_json(tmp_path):
    """FR-15d/FR-15e: a frame.json that does not exist is created as
    a new parameter-set file holding only the new set, in the app's format."""
    values = two_decimals()
    design = write_design(tmp_path / "p.json", values)
    frame = tmp_path / "frame.json"
    result = run("to-app", design, frame)
    assert result.returncode == 0, result.stderr
    expected = {"fileFormatVersion": "1", "parameterSets": {"sample 1": {
        k: (v if isinstance(v, str) else f"{v:.17g}") for k, v in sorted(values.items())}}}
    assert json.loads(frame.read_text()) == expected
    assert frame.read_text() == json.dumps(expected, indent=4, ensure_ascii=False) + "\n"
    assert files(tmp_path) == ["frame.json", "p.json"]


# A range fault, a cross-field fault and a three-decimal value.
EVERY_FAULT = {"head_angle": 95, "top_tube_wall": 5.0, "top_tube_od": 10.0,
               "fork_rake": 45.125}


def test_design_from_text_matches_read_design(tmp_path):
    """FR-14, FR-16: design_from_text gives the problems read_design gives for a file
    with that text, and a frame and values for a valid text."""
    text = json.dumps({"format_version": FORMAT_VERSION, "values": two_decimals(**EVERY_FAULT)})
    path = tmp_path / "p.json"
    path.write_text(text)
    frame, values, problems = cli.design_from_text(text)
    assert (frame, values) == (None, None) and len(problems) == 3
    assert problems == cli.read_design(path)[2]
    good = to_json(HW1["values"])
    frame, values, problems = cli.design_from_text(good)
    assert frame is not None and values == HW1["values"] and problems == []


def _app_problem_lines(values: dict) -> list[str]:
    """The problem lines the app shows for these values (dock text, FR-5), plus the
    decimal line: the wording the command line must match."""
    from scadbike.validate import check
    from scadbike_app.dock import numbers_text
    _, problems = check(values)
    return numbers_text(None, problems).splitlines()[1:]


def test_to_app_reports_every_problem_at_once(tmp_path):
    """FR-15d, FR-5: range, cross-field, decimal and frame.json problems are all listed
    in one run, the FR-5 ones in the app's own wording (scadbike.validate)."""
    values = two_decimals(**EVERY_FAULT)
    design = write_raw(tmp_path / "p.json", values)
    frame = tmp_path / "frame.json"
    frame.write_text("[]")
    result = run("to-app", design, frame)
    assert result.returncode == 1
    problems = [line for line in result.stderr.splitlines() if line.startswith("- ")]
    app_lines = _app_problem_lines(values)
    assert len(app_lines) == 2  # head_angle range, top_tube_wall >= OD/2
    for line in app_lines:
        assert line in problems
    assert "- Fork rake 45.125 has more than two decimals (fork_rake)." in problems
    assert any("frame.json" in p for p in problems), problems
    assert len(problems) == 4, problems
    assert frame.read_text() == "[]"


def test_build_reports_every_problem_at_once(tmp_path):
    """FR-14, FR-5, FR-15b: `python -m scadbike` lists range,
    cross-field and decimal problems in one run, in the app's wording; nothing written."""
    values = two_decimals(**EVERY_FAULT)
    design = write_raw(tmp_path / "p.json", values)
    result = run(design)
    assert result.returncode == 1
    problems = [line for line in result.stderr.splitlines() if line.startswith("- ")]
    assert problems == [*_app_problem_lines(values),
                        "- Fork rake 45.125 has more than two decimals (fork_rake)."]
    assert files(tmp_path) == ["p.json"]


@pytest.mark.parametrize("command", ["build", "to-app"])
@pytest.mark.parametrize("key, literal", [("fork_rake", "45.1200000000000000001"),
                                          ("fork_rake", "45.125"),
                                          ("seat_tube_length", "1000000000000000.001")])
def test_more_than_two_decimals_refused_by_both_routes(tmp_path, command, key, literal):
    """FR-15b, FR-15d: both commands refuse a value
    with more than two decimals, judged from the JSON text (so a float cannot hide the
    extra digits), with the same message; nothing written."""
    design = tmp_path / "p.json"
    text = to_json(two_decimals(**{key: 12345.0})).replace("12345.0", literal)
    design.write_text(text)
    frame = app_file(tmp_path)
    args = ("to-app", design, frame) if command == "to-app" else (design, "--no-stl")
    result = run(*args)
    assert result.returncode == 1
    label = {"fork_rake": "Fork rake", "seat_tube_length": "Seat tube length"}[key]
    assert f"- {label} {literal} has more than two decimals ({key})." in \
        result.stderr.splitlines()
    assert frame.read_bytes() == APP_FRAME.read_bytes()
    assert files(tmp_path) == ["frame.json", "p.json"]


def test_to_app_fr5_and_decimals_together(tmp_path):
    """FR-15d, FR-5: a design that loads but fails validation also gets its decimal
    problems reported in the same run."""
    design = write_raw(tmp_path / "p.json", two_decimals(top_tube_wall=5.0, top_tube_od=10.0,
                                                       fork_rake=45.125))
    _refused(tmp_path, design, app_file(tmp_path), "top_tube_wall")
    result = run("to-app", design, tmp_path / "frame.json")
    assert any("fork_rake" in line for line in result.stderr.splitlines())


def test_to_app_non_numbers_do_not_crash_decimal_check(tmp_path):
    """FR-15d, FR-5: NaN, infinity, huge and non-numeric values are FR-5 problems; the
    decimal check skips them instead of crashing."""
    design = tmp_path / "p.json"
    values = two_decimals(fork_rake="abc", bb_drop=True)
    text = json.dumps({"format_version": FORMAT_VERSION, "values": values})
    text = text.replace('"seat_angle": 73.25', '"seat_angle": NaN')
    text = text.replace('"head_angle": 72.0', '"head_angle": Infinity')
    text = text.replace('"lower_stack": 12.0', '"lower_stack": 1' + "0" * 400)
    design.write_text(text)
    result = run("to-app", design, app_file(tmp_path))
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    for needle in ("fork_rake", "bb_drop", "seat_angle", "head_angle", "lower_stack"):
        assert needle in result.stderr, needle


def test_to_app_into_empty_parameter_set_file(tmp_path):
    """FR-15d: a parameter-set file with no sets takes the new set."""
    design = write_design(tmp_path / "p.json", two_decimals())
    frame = tmp_path / "frame.json"
    frame.write_text('{"fileFormatVersion": "1", "parameterSets": {}}')
    assert run("to-app", design, frame).returncode == 0
    assert list(json.loads(frame.read_text())["parameterSets"]) == ["sample 1"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_to_app_write_failure_exits_2_keeps_file(tmp_path):
    """FR-15d, FR-16: the write goes through a temp file then replace; when the folder is
    read-only the command exits 2 and frame.json is unchanged."""
    design = write_design(tmp_path / "p.json", two_decimals())
    frame = app_file(tmp_path)
    tmp_path.chmod(0o555)
    try:
        result = run("to-app", design, frame)
    finally:
        tmp_path.chmod(0o755)
    assert result.returncode == 2 and result.stderr.strip()
    assert frame.read_bytes() == APP_FRAME.read_bytes()


# --- main() in process: always returns an int ------------------------------------------

def test_main_returns_codes_in_process(tmp_path, capsys):
    """FR-14: main() returns 0 on success, 1 on an invalid design or a usage error, 0 for
    --help; it never raises SystemExit."""
    good = write_design(tmp_path / "good.json", HW1["values"])
    bad = write_raw(tmp_path / "bad.json", dict(HW1["values"], head_angle=95))
    assert cli.main([str(good), "--no-stl"]) == 0
    assert cli.main([str(bad)]) == 1
    assert cli.main([]) == 1
    assert cli.main(["to-app", str(good)]) == 1
    assert cli.main(["--help"]) == 0
    assert "head_angle" in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_main_returns_2_on_write_failure(tmp_path, capsys):
    """FR-16, FR-14: main() returns 2 when the output folder is read-only."""
    design = write_design(tmp_path / "good.json", HW1["values"])
    tmp_path.chmod(0o555)
    try:
        assert cli.main([str(design), "--no-stl"]) == 2
    finally:
        tmp_path.chmod(0o755)
    assert "Write failed" in capsys.readouterr().err


@pytest.mark.parametrize("error", [ImportError("no scadbike_3d.solids"),
                                   RuntimeError("render crashed")],
                         ids=["import", "runtime"])
def test_stl_failure_is_a_write_failure(tmp_path, capsys, monkeypatch, error):
    """FR-14, FR-12, FR-16: any failure building the STL (even an import failure after
    find_spec found pythonscad) is reported as a write failure, exit 2, with no
    traceback; every output is built before any is written, so no PDF is written
    either."""
    def broken(*args):
        raise error
    monkeypatch.setattr(cli.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(cli, "_stl_bytes", broken)
    design = write_design(tmp_path / "p.json", HW1["values"])
    assert cli.main([str(design)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("Write failed:") and str(error) in err
    assert "Traceback" not in err
    assert files(tmp_path) == ["p.json"]


# A valid design whose side view is wider than FR-21's 5000 mm page limit:
# its 1:1 side elevation (page 2) would be 5634 x 1901 mm.
HUGE = dict(HW1["values"], seat_tube_length=2000.0, top_tube_length=2000.0,
            chainstay_length=2000.0, fork_length=2000.0, head_tube_length=600.0)


@pytest.mark.parametrize("stl", [True, False], ids=["with-stl", "no-stl"])
def test_page_too_large_exits_1_writes_nothing(tmp_path, stl):
    """FR-21, FR-14, FR-16: a valid design whose page would exceed
    5000 mm exits 1 with the reason as a "- " problem line, no traceback, and writes
    nothing: an older PDF and STL of the same name are left as they were."""
    design = write_design(tmp_path / "huge.scadbike.json", HUGE)
    (tmp_path / "huge.pdf").write_bytes(b"old pdf")
    (tmp_path / "huge.stl").write_bytes(b"old stl")
    result = run(design, *(() if stl else ("--no-stl",)))
    assert result.returncode == 1, result.stderr
    assert result.stderr.splitlines() == [
        "- PDF not built (PageTooLarge: page would be 5634 x 1901 mm; the limit is "
        "5000 mm per side)"]
    assert result.stdout == ""
    assert (tmp_path / "huge.pdf").read_bytes() == b"old pdf"
    assert (tmp_path / "huge.stl").read_bytes() == b"old stl"
    assert files(tmp_path) == ["huge.pdf", "huge.scadbike.json", "huge.stl"]


@pytest.mark.parametrize("written", ['{"fileFormatVersion": "1", "parameterSets": {}}\n',
                                     "[]\n"], ids=["set-missing", "not-a-set-file"])
def test_to_app_failed_read_back_is_write_failure(tmp_path, capsys, monkeypatch, written):
    """FR-16, FR-15d: if the temp frame.json does not read back with the new set, that is
    a write failure (exit 2) and frame.json is unchanged."""
    monkeypatch.setattr(cli, "_app_text", lambda doc: written)
    design = write_design(tmp_path / "p.json", two_decimals())
    frame = app_file(tmp_path)
    assert cli.main(["to-app", str(design), str(frame)]) == 2
    assert capsys.readouterr().err.startswith("Write failed:")
    assert frame.read_bytes() == APP_FRAME.read_bytes()
    assert files(tmp_path) == ["frame.json", "p.json"]
