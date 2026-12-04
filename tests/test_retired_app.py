# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The PythonSCAD desktop app was retired on 2026-12-03: the web page and the command line
are the product (PRD section 1). Nothing of the app layer remains, and what stays imports.

The retired names are built from fragments so this file does not contain them.
"""

import importlib
import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

from sabcad import cli

ROOT = Path(__file__).resolve().parent.parent

APP_PACKAGE = "scad" + "bike_app"
RETIRED = re.compile("|".join(re.escape(f) for f in (
    "scad" + "bike_app", "to" + "-app", "to" + "_app", "APP" + "IMAGE", "TEST" + "_LOG",
    "numbers" + ".log", "frame" + ".py")))


def test_app_layer_is_gone():
    """PRD section 1: no app package, no app entry file, no app e2e suite."""
    assert importlib.util.find_spec(APP_PACKAGE) is None
    assert not (ROOT / ("frame" + ".py")).exists()
    assert not (ROOT / "tests" / ("e2e_" + "app")).exists()
    assert not (ROOT / APP_PACKAGE).exists()


def test_cli_has_no_to_app(capsys):
    """FR-14: the CLI is `python -m sabcad DESIGN.json [--no-stl]`; the retired
    subcommand is an ordinary bad command line: a usage message and exit code 1, the same as
    any other two positional arguments."""
    retired = cli.main(["to" + "-app", "a.json", "b.json"])
    retired_err = capsys.readouterr().err
    other = cli.main(["nonsense", "a.json", "b.json"])
    other_err = capsys.readouterr().err
    assert retired == other == cli.INVALID
    assert "usage" in retired_err.lower()
    assert "unrecognized arguments" in retired_err
    assert "Traceback" not in retired_err
    assert other_err.lower().count("usage") == retired_err.lower().count("usage")


# tracked path -> reason it may keep a retired name
EXCEPTIONS: dict[str, str] = {
    "tests/test_retired_app.py": "the test name test_cli_has_no_to_app names the retired subcommand",
}


def _hits() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.splitlines()
    hits = []
    for path in out:
        full = ROOT / path
        if not full.is_file():
            continue
        try:
            text = full.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits += [f"{path}:{n}" for n, line in enumerate(text.splitlines(), 1)
                 if RETIRED.search(line)]
    return hits


def test_no_tracked_file_mentions_the_app_layer():
    """PRD section 1: no tracked file (the PRD included) names the retired app layer,
    except the paths in EXCEPTIONS."""
    hits = [h for h in _hits() if h.rsplit(":", 1)[0] not in EXCEPTIONS]
    assert hits == [], hits[:20]


def test_exceptions_are_still_needed():
    """Each EXCEPTIONS path still holds a retired name; otherwise drop it."""
    hit_paths = {h.rsplit(":", 1)[0] for h in _hits()}
    stale = [p for p in EXCEPTIONS if p not in hit_paths]
    assert not stale, f"exceptions with no hit: {stale}"


def test_remaining_imports_resolve():
    """What stays after the removal imports: the CLI, the bridge, the parameters, and the
    3D model when the pythonscad module is available."""
    for name in ("sabcad.cli", "sabcad_web.bridge", "sabcad.params"):
        importlib.import_module(name)
    if importlib.util.find_spec("pythonscad") is None:
        pytest.skip("pythonscad module not available")
    importlib.import_module("sabcad_3d.solids")
