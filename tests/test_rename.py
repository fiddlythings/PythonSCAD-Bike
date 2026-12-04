# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The old product name is gone from tracked files; the repo stays public-safe.

The product is "Sketch-A-Bike CAD" (internal name sabcad).
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Built from fragments so this file does not contain the names it forbids.
OLD_NAMES = re.compile("sc" + "ad[-_ ]?" + "bike", re.IGNORECASE)

# tracked path -> reason it may keep an old name (starts empty)
EXCEPTIONS: dict[str, str] = {}

HYGIENE = re.compile("BIKE" + r"-\d+|/m" + "nt/|~/Pro" + "jects"
                     + "|/ho" + r"me/[^/\s]+/|/Us" + r"ers/[^/\s]+/")


def _tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    return [p for p in out.splitlines() if (ROOT / p).is_file()]


def _hits(pattern: re.Pattern, skip=lambda p: False) -> list[str]:
    hits = []
    for path in _tracked():
        if skip(path):
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{path}:{n}")
    return hits


def test_old_names_are_gone_from_tracked_files():
    hits = [h for h in _hits(OLD_NAMES) if h.rsplit(":", 1)[0] not in EXCEPTIONS]
    assert not hits, f"{len(hits)} old-name hits, first 20: {hits[:20]}"


def test_exceptions_are_still_needed():
    hit_paths = {h.rsplit(":", 1)[0] for h in _hits(OLD_NAMES)}
    stale = [p for p in EXCEPTIONS if p not in hit_paths]
    assert not stale, f"exceptions with no hit: {stale}"


def test_no_database_files_tracked():
    assert [p for p in _tracked() if p.endswith(".db")] == []


def test_public_repo_hygiene():
    hits = _hits(HYGIENE, skip=lambda p: p.startswith("web/vendor/"))
    assert not hits, f"{len(hits)} private-detail hits, first 20: {hits[:20]}"
