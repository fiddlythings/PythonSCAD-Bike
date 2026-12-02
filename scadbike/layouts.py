# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Frame layouts: where the seat stays meet the frame in the mid-plane (PRD 5.4)."""

import math
from typing import Protocol

from .model import SolveError, Vec3


class Layout(Protocol):
    name: str

    def stay_top(self, side_nodes: dict[str, Vec3], values: dict) -> Vec3:
        """Mid-plane point (y = 0) where the seat stays end."""
        ...


def along(start: Vec3, toward: Vec3, distance: float, params: tuple[str, ...]) -> Vec3:
    """The point `distance` from `start` toward `toward`; `params` name the inputs that set
    the segment, reported if it has zero length."""
    length = math.dist(start, toward)
    if length == 0:
        raise SolveError(params, f"Zero-length reference segment ({', '.join(params)}).")
    return tuple(s + distance * (t - s) / length for s, t in zip(start, toward))


class Diamond:
    name = "diamond"

    def stay_top(self, side_nodes, values):
        """st_tt moved seat_stay_offset down the seat tube."""
        return along(side_nodes["st_tt"], side_nodes["bb"], values["seat_stay_offset"],
                     ("seat_tube_length", "seat_tube_extension"))


class Hellenic:
    name = "hellenic"

    def stay_top(self, side_nodes, values):
        """st_tt moved hellenic_offset forward along the top tube."""
        return along(side_nodes["st_tt"], side_nodes["tt_ht"], values["hellenic_offset"],
                     ("top_tube_length",))


LAYOUTS: dict[str, Layout] = {"diamond": Diamond(), "hellenic": Hellenic()}
