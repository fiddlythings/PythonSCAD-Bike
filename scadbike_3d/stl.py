# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""STL structural check (FR-12). Pure Python: never imports pythonscad."""

import re
import struct
from pathlib import Path

from scadbike.outputs import OutputError

_HEADER = 80
_RECORD = 50  # normal + 3 vertices (12 float32) + 2-byte attribute
_FACET = re.compile(rb"\bfacet\s+normal\b")
_VERTEX = re.compile(rb"\bvertex\b")


def check_stl(path: Path) -> None:
    """Raise OutputError unless `path` is an STL with at least one triangle.

    Binary: 80-byte header, a little-endian triangle count, and exactly that many
    50-byte records (the size decides, since a binary header may start with "solid").
    ASCII otherwise: starts with "solid", ends with an "endsolid" line, and every facet
    has three vertices. A missing file is an OutputError too.

    Binary detection is by size alone: an ASCII file whose bytes 80-83 happened to give a
    count matching its length would be taken as binary (theoretical; not seen in practice).
    """
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        raise OutputError(f"{path}: no file written") from None
    if not data:
        raise OutputError(f"{path}: empty file")
    if len(data) >= _HEADER + 4:
        (count,) = struct.unpack_from("<I", data, _HEADER)
        if len(data) == _HEADER + 4 + count * _RECORD:
            if count < 1:
                raise OutputError(f"{path}: binary STL with no triangles")
            return
    if not data.startswith(b"solid"):
        raise OutputError(f"{path}: neither ASCII STL nor binary STL of matching size")
    lines = data.rstrip().splitlines()
    if not lines[-1].lstrip().startswith(b"endsolid"):
        raise OutputError(f"{path}: ASCII STL without endsolid (truncated?)")
    facets = len(_FACET.findall(data))
    if facets < 1:
        raise OutputError(f"{path}: ASCII STL with no triangles")
    if len(_VERTEX.findall(data)) != 3 * facets:
        raise OutputError(f"{path}: ASCII STL facets without three vertices each")
