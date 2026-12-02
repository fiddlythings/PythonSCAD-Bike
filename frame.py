# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""SCAD-Bike: a bicycle frame design for PythonSCAD.

Open this file in PythonSCAD and trust it once ("Trust Design", or `--trust-python`).
Edit the frame in the parameter panel; derived numbers show in the "Frame numbers" panel.
F5 previews and writes nothing. F6 (full render) writes <name>.scadbike.json, <name>.pdf
and <name>.stl beside this file. File > Save stores the panel's sets in frame.json.

The app runs this file twice per run; the first run stops inside the add_parameter calls,
so nothing is written before the last of them (FR-15f).
"""

import os
import sys

from pythonscad import add_parameter, cube, export, modelpath

# FR-15f: our own folder first, so a `scadbike` in the app's start folder cannot shadow it.
FOLDER = os.path.dirname(modelpath())
if FOLDER in sys.path:
    sys.path.remove(FOLDER)
sys.path.insert(0, FOLDER)

from scadbike.validate import check
from scadbike_3d.solids import frame_solid
from scadbike_app import dock, panel, render

values = panel.rounded(panel.read_values(add_parameter))
# Below here the panel is complete: side effects are allowed.

dock.show_customizer()
frame, problems = check(values)
dock.show_numbers(frame, problems, FOLDER)
for problem in problems:
    print(problem.message)
if frame is not None:
    frame_solid(frame, values).show()

render.finish_run(export, cube(1), FOLDER, frame, values, problems, render.today())
