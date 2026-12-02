# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Design warnings (FR-5): not invalid, but warned. A chainstay that overhangs the BB shell
faces still gives a frame; `check()` attaches the warning to it. Where the warning shows:
the PDF title block (test_pdf), the app's numbers dock (test_panel), never the command
line (test_cli)."""

import math

import pytest

from data.reference_frames import HW1, HW2
from scadbike.model import DesignWarning
from scadbike.numbers import warnings_text
from scadbike.params import defaults
from scadbike.validate import check

HW_OVERHANG = DesignWarning(
    ("cs_inset_bb",), "Chainstays overhang the BB shell faces by 2.98 mm (cs_inset_bb).")

# PRD FR-5: 19 mm chainstays, a common size, at the largest overhang the range allows (-20,
# reached with the other defaults: spacing 86.49 mm). Each chainstay's whole joint on the
# shell then lies past the face plane, so the stay does not touch the shell. Such a design is
# allowed with the same warning, not refused.
FLOATING = dict(defaults(), chainstay_od=19.0, cs_inset_bb=-20.0)
FLOATING_OVERHANG = DesignWarning(
    ("cs_inset_bb",), "Chainstays overhang the BB shell faces by 20.00 mm (cs_inset_bb).")


def test_warning_threshold():
    """FR-5: an inset below zero overhangs the shell faces and is warned, not refused: at
    -0.01 the warning names 0.01 mm and the input. Exactly flush (0) and the default inset
    (0.5) give no warning."""
    assert defaults()["cs_inset_bb"] == 0.5
    for inset in (0.0, 0.5):
        frame, problems = check(dict(defaults(), cs_inset_bb=inset))
        assert problems == [] and frame.warnings == (), inset
    frame, problems = check(dict(defaults(), cs_inset_bb=-0.01))
    assert problems == []
    assert frame.warnings == (DesignWarning(
        ("cs_inset_bb",), "Chainstays overhang the BB shell faces by 0.01 mm (cs_inset_bb)."),)


def test_warning_same_for_both_layouts():
    """FR-5, FR-2: the layout does not change the chainstays, so HW-1 (diamond) and HW-2
    (Hellenic), both with the inset -2.98, give the same warning."""
    for ref, layout in ((HW1, "diamond"), (HW2, "hellenic")):
        frame, problems = check(dict(ref["values"]))
        assert problems == [] and frame.layout == layout
        assert frame.warnings == (HW_OVERHANG,)


def test_warnings_text():
    """FR-5, FR-6: the warning line is "Warning: " and the message, one per warning; no
    warnings, or no frame (invalid input), give no text."""
    frame, _ = check(dict(HW1["values"]))
    assert warnings_text(frame) == ("Warning: Chainstays overhang the BB shell faces by "
                                    "2.98 mm (cs_inset_bb).")
    frame, _ = check(defaults())
    assert warnings_text(frame) == ""
    frame, problems = check(dict(HW1["values"], head_angle=95.0))
    assert frame is None and problems
    assert warnings_text(frame) == ""


def _joint_y_range(frame, values: dict, lines: int = 720) -> tuple[float, float]:
    """The smallest and largest y - bb.y of the left chainstay's joint on the BB shell (mm).

    Shares no code with bb_joint: each of `lines` straight lines of the chainstay's outer
    surface, from its BB end (`cs_bb_l`) toward `cs_dropout_l`, is bisected to where it leaves
    the shell's outer cylinder (radius bb_shell_od/2, axis along y through the BB)."""
    bb, start, end = (frame.nodes[n] for n in ("bb", "cs_bb_l", "cs_dropout_l"))
    length = math.dist(start, end)
    u = [(e - s) / length for s, e in zip(start, end)]
    # Two unit vectors across the chainstay, by Gram-Schmidt from z.
    e1 = [-u[2] * u[0], -u[2] * u[1], 1 - u[2] * u[2]]
    e1 = [c / math.hypot(*e1) for c in e1]
    e2 = [u[1] * e1[2] - u[2] * e1[1], u[2] * e1[0] - u[0] * e1[2], u[0] * e1[1] - u[1] * e1[0]]
    r, shell = values["chainstay_od"] / 2, values["bb_shell_od"] / 2

    def point(n: list[float], t: float) -> list[float]:
        return [s + nc + t * uc - b for s, nc, uc, b in zip(start, n, u, bb)]

    def off_axis(n: list[float], t: float) -> float:
        x, _, z = point(n, t)
        return math.hypot(x, z)

    ys = []
    for k in range(lines):
        a = 2 * math.pi * k / lines
        n = [r * (math.cos(a) * p + math.sin(a) * q) for p, q in zip(e1, e2)]
        low, high = 0.0, length
        assert off_axis(n, low) < shell < off_axis(n, high)
        for _ in range(60):
            middle = (low + high) / 2
            low, high = (middle, high) if off_axis(n, middle) < shell else (low, middle)
        ys.append(point(n, low)[1])
    return min(ys), max(ys)


def test_floating_chainstay_warned_not_refused():
    """FR-5: a chainstay whose whole joint on the shell lies past the face, so it does not
    touch the shell, is allowed with the same overhang warning, not refused. 19 mm chainstays
    at inset -20 (FLOATING): check() gives a frame, not problems, carrying exactly the
    20.00 mm overhang warning. The joint's y runs from about 34.96 to 54.00 mm, all past the
    face plane at 34, measured independently of bb_joint (the furthest point checks the
    measurement against the inset)."""
    frame, problems = check(FLOATING)
    assert problems == []
    assert frame.warnings == (FLOATING_OVERHANG,)
    face = FLOATING["bb_shell_width"] / 2
    nearest, furthest = _joint_y_range(frame, FLOATING)
    assert furthest == pytest.approx(face - FLOATING["cs_inset_bb"], abs=1e-3)
    assert nearest > face, "the whole joint lies past the face: the stay does not touch"
