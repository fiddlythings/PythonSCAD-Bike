# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Dropout plates, one definition for page 3 and the 3D model (PRD FR-11).

One plate per side at each axle, centred on the axle in x and z, `dropout_thickness`
thick along y. The plates' inner faces sit at y = +-O.L.D./2 (`rear_old` at the rear,
`front_old` at the front), so the gap between them is the O.L.D.; each plate extends
outward by its thickness. The left plate is at +y; the right plate mirrors it.
"""

PLATE_LENGTH = 40.0  # mm along x
PLATE_HEIGHT = 30.0  # mm along z


def plate_faces(old: float, thickness: float) -> tuple[float, float]:
    """(inner, outer) face y of the left plate."""
    return old / 2, old / 2 + thickness


def plate_mid(old: float, thickness: float) -> float:
    """y of the left plate's mid-plane, where a stay or fork blade end sits."""
    inner, outer = plate_faces(old, thickness)
    return (inner + outer) / 2
