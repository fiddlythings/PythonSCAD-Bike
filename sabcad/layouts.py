# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Frame layouts: where the seat stays meet the frame in the mid-plane (PRD 5.4), and the
tube they join (FR-5a)."""

import math
from typing import Protocol

from .model import SolveError, Vec3


class Layout(Protocol):
    name: str
    receiving_tube: str  # the main tube the seat stays join (FR-5a)
    # The inputs that set the seat stay's angle to that tube, named when the stay is too
    # close to parallel to it for a defined tip (FR-5a).
    stay_angle_inputs: tuple[str, ...]
    # The inputs that set that tube's length, named if its axis had zero length (FR-5a).
    receiving_length_inputs: tuple[str, ...]
    # The further inputs that place that tube, beyond the two lists above: they set a seat
    # stay's length and direction alike (FR-5).
    receiving_place_inputs: tuple[str, ...]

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
    receiving_tube = "seat_tube"
    # In side view the stay runs along the seat tube exactly when the rear axle
    # (chainstay_length, bb_drop) lies on the seat tube's line (seat_angle);
    # seat_stay_offset places the stay top on it, and the layout chooses the tube.
    stay_angle_inputs = ("layout", "seat_angle", "chainstay_length", "bb_drop",
                         "seat_stay_offset")
    receiving_length_inputs = ("seat_tube_length", "seat_tube_extension")
    receiving_place_inputs = ()

    def stay_top(self, side_nodes, values):
        """st_tt moved seat_stay_offset down the seat tube."""
        return along(side_nodes["st_tt"], side_nodes["bb"], values["seat_stay_offset"],
                     ("seat_tube_length", "seat_tube_extension"))


class Hellenic:
    name = "hellenic"
    receiving_tube = "top_tube"
    # In side view the stay runs along the top tube exactly when the rear axle
    # (chainstay_length, bb_drop) lies on the top tube's line, which runs from st_tt
    # (seat_angle, seat_tube_length, seat_tube_extension) for top_tube_length;
    # hellenic_offset places the stay top on it, and the layout chooses the tube.
    stay_angle_inputs = ("layout", "seat_angle", "seat_tube_length", "seat_tube_extension",
                         "top_tube_length", "chainstay_length", "bb_drop", "hellenic_offset")
    receiving_length_inputs = ("top_tube_length",)
    # The front end places the head tube, and so the top tube's direction.
    receiving_place_inputs = ("head_angle", "head_tube_length", "top_tube_head_offset",
                              "lower_stack", "fork_length", "fork_rake", "front_wheel_radius",
                              "rear_wheel_radius")

    def stay_top(self, side_nodes, values):
        """st_tt moved hellenic_offset forward along the top tube."""
        return along(side_nodes["st_tt"], side_nodes["tt_ht"], values["hellenic_offset"],
                     ("top_tube_length",))


LAYOUTS: dict[str, Layout] = {"diamond": Diamond(), "hellenic": Hellenic()}
