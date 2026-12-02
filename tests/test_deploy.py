# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The generic container in deploy/ (PRD FR-34), read from its Containerfile.

What it serves, and how, is checked over HTTP by tests/e2e_web/test_served.py against a
running copy; these tests check what the image is built from and whom it runs as.
"""

import re
from pathlib import Path

CONTAINERFILE = Path(__file__).resolve().parents[1] / "deploy" / "scadbike-web.Containerfile"


def instructions() -> list[tuple[str, str]]:
    """The Containerfile's instructions, (KEYWORD, arguments), continuation lines joined."""
    text = re.sub(r"\\\n", " ", CONTAINERFILE.read_text(encoding="utf-8"))
    lines = [line.strip() for line in text.splitlines()]
    return [(line.split(maxsplit=1)[0].upper(), line.split(maxsplit=1)[1])
            for line in lines if line and not line.startswith("#")]


def test_container_runs_as_non_root_user():
    """FR-34: the container runs as a non-root user: the image's last USER names a user
    other than root (name or uid 0), and it comes after the last RUN, so nothing the image
    runs at start is root's."""
    steps = instructions()
    users = [i for i, (keyword, _) in enumerate(steps) if keyword == "USER"]
    assert users, "the image sets no USER, so it runs as root"
    user = steps[users[-1]][1].split(":")[0]
    assert user not in ("root", "0")
    runs = [i for i, (keyword, _) in enumerate(steps) if keyword == "RUN"]
    assert not runs or runs[-1] < users[-1]


def test_base_image_pinned_by_digest():
    """FR-34: the base image is pinned by its digest, so a rebuild gets the same base even
    after its tag moves."""
    bases = [arguments for keyword, arguments in instructions() if keyword == "FROM"]
    assert len(bases) == 1
    assert re.fullmatch(r"\S+@sha256:[0-9a-f]{64}", bases[0])
