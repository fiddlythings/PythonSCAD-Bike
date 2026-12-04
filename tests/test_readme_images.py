# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The README's images (PRD FR-25): they exist, are PNG files of the size the script that
makes them gives, and are all used."""

import importlib.util
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
IMG = REPO / "docs" / "img"
PNG = b"\x89PNG\r\n\x1a\n"


def _load_shots():
    spec = importlib.util.spec_from_file_location(
        "readme_shots", REPO / "tools" / "readme_shots.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shots = _load_shots()


def png_size(path: Path) -> tuple[int, int]:
    """Width and height from the IHDR chunk."""
    head = path.read_bytes()[:24]
    assert head.startswith(PNG), f"{path.name} is not a PNG"
    return struct.unpack(">II", head[16:24])


def readme_images() -> set[str]:
    text = (REPO / "README.md").read_text()
    return set(re.findall(r"\]\((docs/img/[^)\s]+)\)", text))


@pytest.mark.parametrize("name", shots.SHOTS)
def test_shots_exist_and_are_wide_pngs(name):
    """FR-25: each screenshot the script makes is in docs/img/, a PNG at least 800 px wide.
    The page shots are the script's 1280 x 800 viewport; the PDF page is its 1600 px wide
    landscape A4 render."""
    width, height = png_size(IMG / name)
    assert width >= 800
    if name == "web-pdf-page-1.png":
        assert width == shots.PDF_WIDTH_PX and 1000 <= height <= 1300
    else:
        assert (width, height) == (shots.VIEWPORT["width"], shots.VIEWPORT["height"])


def test_readme_references_every_shot():
    """FR-25: the README shows each screenshot."""
    assert {f"docs/img/{name}" for name in shots.SHOTS} <= readme_images()


def test_readme_has_no_stale_shots():
    """FR-25: every image in docs/img/ is used by the README, and every image the README
    uses is there."""
    files = {f"docs/img/{p.name}" for p in IMG.glob("*.png")}
    assert files == readme_images()


def test_shots_script_without_a_page_says_so():
    """With no URL and no engine folder the script stops with a message, not a traceback."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("SABCAD_WEB_URL", "SABCAD_ENGINE_DIR")}
    run = subprocess.run([sys.executable, str(REPO / "tools" / "readme_shots.py")],
                         env=env, capture_output=True, text=True)
    assert run.returncode == 2
    assert "SABCAD_WEB_URL" in run.stderr and "Traceback" not in run.stderr
