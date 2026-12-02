# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Full render (F6) detection and outputs in the app (FR-12, FR-12a, FR-15c, FR-16).

Nothing visible to design code tells F5 from F6, but `export()` writes a file only in F6
(PRD 3). So `is_full_render` exports a tiny solid into a fresh temporary folder in the
design folder and looks for the file. `export` and the solid are passed in, so this module
imports pythonscad only when it writes the STL.
"""

import datetime
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from scadbike import design_io
from scadbike.drawing.sheet import make_pdf
from scadbike.model import Frame
from scadbike.outputs import BuildError, OutputError, build_output, check_pdf, write_checked
from scadbike.validate import safe_name
from scadbike_3d.stl import check_stl  # pure Python, no pythonscad

PREVIEW_LINE = "Preview: no files written"
INVALID_RENDER_LINE = "Render: invalid input, no files written"
PROBE_PREFIX = ".scadbike-probe-"

Emit = Callable[[str], None]  # where console lines go; print in the app


def today() -> str:
    return datetime.date.today().isoformat()


def is_full_render(export: Callable, solid, folder: Path, emit: Emit = print) -> bool:
    """True if `export(solid, path)` writes a file, i.e. this run is F6 (FR-12a).

    The path is inside a new, uniquely named folder, so no stale file can be mistaken for
    a written one. The folder is then removed; if that fails, `emit` names the leftover
    folder. An unwritable folder raises OSError.
    """
    probe_dir = Path(tempfile.mkdtemp(dir=folder, prefix=PROBE_PREFIX))
    try:
        probe = probe_dir / "probe.stl"
        export(solid, str(probe))
        return probe.is_file() and probe.stat().st_size > 0
    finally:
        try:
            shutil.rmtree(probe_dir)
        except OSError as err:
            emit(f"Probe cleanup failed: {probe_dir} left behind: {err}")


def output_paths(folder: Path, design_name: str) -> list[Path]:
    """<name>.scadbike.json, <name>.pdf, <name>.stl in `folder` (FR-15c)."""
    name = safe_name(design_name)
    return [Path(folder) / f"{name}{suffix}" for suffix in (".scadbike.json", ".pdf", ".stl")]


def _stl_bytes(frame: Frame, values: dict, folder: Path) -> bytes:
    from scadbike_3d.solids import stl_bytes  # imports pythonscad
    return stl_bytes(frame, values, folder)


_EXPECTED = (OSError, OutputError, ValueError)  # write, check and build failures


def write_outputs(frame: Frame, values: dict, folder: Path, date: str,
                  emit: Emit = print) -> None:
    """Build the design JSON, PDF and STL in memory, then write each, checked before it
    replaces an old file (FR-16), and emit the one console line for this F6 run (FR-15c).

    A build failure (e.g. a page over FR-21's limit) writes nothing:
    "Render: <what> not built (<error>), no files written". A write stops at the first
    failure; the line names the files written and the one that failed. An unexpected
    error (not a build, write or check failure) is re-raised after the line, so it stays
    visible."""
    json_path, pdf, stl = output_paths(folder, values["design_name"])
    try:
        steps = (
            (json_path, build_output("Design file",
                                     lambda: design_io.to_json(values).encode("utf-8")),
             design_io.check_design),
            (pdf, build_output("PDF", lambda: make_pdf(frame, values, date)),
             lambda p: check_pdf(p, 3)),
            (stl, build_output("STL", lambda: _stl_bytes(frame, values, folder)), check_stl),
        )
    except BuildError as err:
        emit(f"Render: {err}, no files written")
        if isinstance(err.__cause__, _EXPECTED):
            return
        raise err.__cause__ from None
    written = []
    for path, data, check in steps:
        try:
            write_checked(path, data, check)
        except Exception as err:
            done = f"wrote {', '.join(map(str, written))}; " if written else ""
            emit(f"Render: {done}FAILED {path}: {type(err).__name__}: {err}")
            if isinstance(err, _EXPECTED):
                return
            raise
        written.append(path)
    emit(f"Render: wrote {', '.join(map(str, written))}")


def finish_run(export: Callable, solid, folder: Path, frame: Frame | None, values: dict,
               problems: list, date: str, emit: Emit = print) -> None:
    """After the preview is shown: detect F6 and emit this run's one mode line (FR-15c),
    writing the outputs only on F6 with valid input. A folder where the F6 probe cannot
    be made, or a probe export that raises, is reported and nothing is written."""
    try:
        full_render = is_full_render(export, solid, folder, emit)
    except OSError as err:
        emit(f"Render detection failed: {folder} is not writable: {err}")
        return
    except Exception as err:  # the probe export itself failed: say so, write nothing
        emit(f"Render detection failed: {type(err).__name__}: {err}")
        return
    if not full_render:
        emit(PREVIEW_LINE)
    elif problems:
        emit(INVALID_RENDER_LINE)
    else:
        write_outputs(frame, values, folder, date, emit)
