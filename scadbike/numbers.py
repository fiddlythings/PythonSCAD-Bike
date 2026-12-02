# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The frame numbers as text (FR-6, FR-7, FR-28): what the app's numbers dock and the web
page both show; and the design warnings as text (FR-5). Pure: no Qt and no engine."""

from scadbike.drawing.sheet import NUMBER_LABELS, title_numbers
from scadbike.model import Frame, warning_line
from scadbike.validate import Problem

INVALID_HEADING = "Invalid input, no files written:"

# Every PRD 5.3 number is a length in mm, except the top tube slope in degrees.
_DEGREE_LABELS = {NUMBER_LABELS["top_tube_slope"]: "TT slope (deg)"}


def numbers_text(frame: Frame | None, problems: list[Problem]) -> str:
    """One line per derived number, "<label> (<unit>): <value to 0.1>", in the title block's
    order; or, with problems, a heading and one line per problem message."""
    if problems:
        return "\n".join([INVALID_HEADING] + [f"- {p.message}" for p in problems])
    return "\n".join(f"{_DEGREE_LABELS.get(label, f'{label} (mm)')}: {value:.1f}"
                     for label, value in title_numbers(frame.numbers).items())


def warnings_text(frame: Frame | None) -> str:
    """One "Warning: <message>" line per design warning of the frame (FR-5); "" when it
    has none, or there is no frame (invalid input)."""
    if frame is None:
        return ""
    return "\n".join(warning_line(w.message) for w in frame.warnings)
