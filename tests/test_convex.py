# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Generic 2D convex geometry tests (PRD FR-11, FR-19: the clipping behind the outline)."""

import pytest

from sabcad.convex import (
    clip_inside, clip_outside, inside, point_segment_distance, segment_polygon_distance)

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]  # counter-clockwise


def _length(segments):
    return sum(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in segments)


def test_inside_is_strict():
    """FR-19: a point on the boundary, or within 1e-9 of it, is outside."""
    assert inside((5.0, 5.0), SQUARE)
    assert not inside((0.0, 5.0), SQUARE)
    assert not inside((10.0, 10.0), SQUARE)
    assert not inside((5e-10, 5.0), SQUARE)
    assert inside((2e-9, 5.0), SQUARE)
    assert not inside((11.0, 5.0), SQUARE)
    assert not inside((5.0, 5.0), [])


def test_clip_a_crossing():
    """FR-19: a segment through the square has one inside part and two outside parts."""
    assert clip_inside((-5.0, 5.0), (15.0, 5.0), SQUARE) == [((0.0, 5.0), (10.0, 5.0))]
    assert clip_outside((-5.0, 5.0), (15.0, 5.0), SQUARE) == [
        ((-5.0, 5.0), (0.0, 5.0)), ((10.0, 5.0), (15.0, 5.0))]


def test_clip_wholly_inside_and_wholly_outside():
    """FR-19."""
    assert clip_inside((2.0, 2.0), (8.0, 3.0), SQUARE) == [((2.0, 2.0), (8.0, 3.0))]
    assert clip_outside((2.0, 2.0), (8.0, 3.0), SQUARE) == []
    assert clip_inside((20.0, 0.0), (30.0, 5.0), SQUARE) == []
    assert clip_outside((20.0, 0.0), (30.0, 5.0), SQUARE) == [((20.0, 0.0), (30.0, 5.0))]


def test_clip_from_the_boundary_inward():
    """FR-19: a segment starting on an edge and entering keeps its inside part only."""
    assert clip_inside((0.0, 5.0), (4.0, 5.0), SQUARE) == [((0.0, 5.0), (4.0, 5.0))]
    assert clip_outside((0.0, 5.0), (4.0, 5.0), SQUARE) == []


def test_clip_along_an_edge_is_outside():
    """FR-19: a segment on an edge (or a corner touch) is outside, not inside."""
    assert clip_inside((2.0, 0.0), (8.0, 0.0), SQUARE) == []
    assert clip_outside((2.0, 0.0), (8.0, 0.0), SQUARE) == [((2.0, 0.0), (8.0, 0.0))]
    assert clip_outside((2.0, 5e-10), (8.0, 5e-10), SQUARE) == [((2.0, 5e-10), (8.0, 5e-10))]
    assert clip_inside((-5.0, 15.0), (15.0, -5.0), [(0, 0), (10, 0), (10, 10), (0, 10)]) \
        == [((0.0, 10.0), (10.0, 0.0))]
    assert clip_inside((10.0, 10.0), (20.0, 20.0), SQUARE) == []  # a corner touch


def test_clip_drops_zero_length_parts():
    """FR-19: parts shorter than 1e-9 are dropped."""
    assert clip_outside((0.0, 5.0), (10.0, 5.0), SQUARE) == []
    assert clip_outside((-5e-10, 5.0), (10.0, 5.0), SQUARE) == []


def test_distances():
    """FR-11, FR-19: point-segment and segment-polygon distances, by hand."""
    assert point_segment_distance((5.0, 3.0), (0.0, 0.0), (10.0, 0.0)) == pytest.approx(3.0)
    assert point_segment_distance((-3.0, 4.0), (0.0, 0.0), (10.0, 0.0)) == pytest.approx(5.0)
    assert point_segment_distance((13.0, 4.0), (0.0, 0.0), (10.0, 0.0)) == pytest.approx(5.0)
    assert point_segment_distance((3.0, 4.0), (1.0, 1.0), (1.0, 1.0)) == pytest.approx(
        (4 + 9) ** 0.5)
    assert segment_polygon_distance((13.0, 0.0), (13.0, 10.0), SQUARE) == pytest.approx(3.0)
    assert segment_polygon_distance((13.0, 14.0), (20.0, 14.0), SQUARE) == pytest.approx(
        5.0)
    assert segment_polygon_distance((-5.0, 5.0), (15.0, 5.0), SQUARE) == 0.0  # crossing
    assert segment_polygon_distance((2.0, 2.0), (3.0, 3.0), SQUARE) == 0.0  # inside
    assert segment_polygon_distance((10.0, 5.0), (15.0, 5.0), SQUARE) == 0.0  # touching
    assert segment_polygon_distance((-5.0, 3.0), (3.0, -5.0), SQUARE) == pytest.approx(
        2 ** 0.5)  # past a corner
