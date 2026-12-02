# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The parameter panel (FR-1, FR-2, FR-15b): one `add_parameter` call per input.

The calls use PythonSCAD 1.2.2's `add_parameter` keywords (range, step, options, group,
description). `add_parameter` is passed in, so this
module never imports pythonscad and is testable with a fake.
"""

from collections.abc import Callable

from scadbike.params import PARAMS, Param

DECIMALS = 2  # FR-15b step 0.01; FR-15c number format


def unit_label(p: Param) -> str:
    """The label with its unit, "<label> (<unit>)", or the label alone (FR-1); the web
    form's field labels are the same (FR-27)."""
    return f"{p.label} ({p.unit})" if p.unit else p.label


def description(p: Param) -> str:
    """The text under the parameter name: unit_label, then "; <hint>" when the parameter
    has a hint (FR-15b)."""
    return f"{unit_label(p)}; {p.hint}" if p.hint else unit_label(p)


def _add(add_parameter: Callable, p: Param):
    common = {"description": description(p), "group": p.group}
    if p.choices is not None:
        options = {c: c.capitalize() for c in p.choices}
        return add_parameter(p.name, p.default, options=options, **common)
    if isinstance(p.default, str):
        return add_parameter(p.name, p.default, **common)
    return add_parameter(p.name, float(p.default), range=[p.minimum, p.maximum],
                         step=p.step, **common)


def read_values(add_parameter: Callable) -> dict:
    """Register every input, in PARAMS order, and return the values the panel gives."""
    return {p.name: _add(add_parameter, p) for p in PARAMS}


def rounded(values: dict) -> dict:
    """Numbers rounded to two decimals (FR-15c); text and choices unchanged."""
    return {name: v if isinstance(v, str) else round(v, DECIMALS)
            for name, v in values.items()}
