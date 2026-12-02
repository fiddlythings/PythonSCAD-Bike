# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""README and its examples (PRD FR-24, FR-25)."""

import re
from pathlib import Path

import pytest

from scadbike import design_io
from scadbike.params import defaults
from scadbike.validate import check

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = {"example-diamond": ("diamond", "Example diamond"),
            "example-hellenic": ("hellenic", "Example Hellenic")}


@pytest.mark.parametrize("stem", sorted(EXAMPLES))
def test_example_design_is_current_and_valid(stem):
    """FR-25: each example design file loads, passes validation, and is the current
    defaults with only its layout and design name set, so a change to the defaults that
    is not carried into the examples fails here."""
    layout, name = EXAMPLES[stem]
    values = design_io.load(REPO / "docs" / "example" / f"{stem}.scadbike.json")
    assert values == dict(defaults(), layout=layout, design_name=name)
    frame, problems = check(values)
    assert problems == [] and frame is not None


def test_example_pdfs_exist():
    """FR-25: the example PDF of each example design sits beside it."""
    for stem in EXAMPLES:
        pdf = REPO / "docs" / "example" / f"{stem}.pdf"
        assert pdf.read_bytes().startswith(b"%PDF-")


def test_readme_has_web_section():
    """FR-24: the README has a "Try it in the browser" section, on building and serving the
    web version yourself (6.7)."""
    text = (REPO / "README.md").read_text()
    assert re.search(r"^## Try it in the browser$", text, re.MULTILINE)


def test_readme_links_resolve():
    """FR-24, FR-25: every relative link and image in the README points at a file in the
    repository."""
    text = (REPO / "README.md").read_text()
    targets = [t for t in re.findall(r"\]\(([^)\s]+)\)", text) if "://" not in t]
    assert targets, "README has no relative links"
    missing = [t for t in targets if not (REPO / t).is_file()]
    assert missing == []
