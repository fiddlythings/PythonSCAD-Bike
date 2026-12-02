# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""STL structural check: FR-12, FR-16. Pure Python, no pythonscad needed."""

import struct
import subprocess
import sys

import pytest

from scadbike.outputs import OutputError
from scadbike_3d.stl import check_stl

FACET = (b"  facet normal 0 0 1\n    outer loop\n"
         b"      vertex 0 0 0\n      vertex 1 0 0\n      vertex 0 1 0\n"
         b"    endloop\n  endfacet\n")


def _binary(count: int, triangles: int) -> bytes:
    """80-byte header, a declared count, then `triangles` 50-byte records."""
    record = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    return b"\0" * 80 + struct.pack("<I", count) + record * triangles


GOOD = {
    "ascii": b"solid frame\n" + FACET * 2 + b"endsolid frame\n",
    "binary": _binary(2, 2),
    # A binary header may itself begin with "solid"; the size rule decides.
    "binary, header starts with solid": b"solid" + _binary(1, 1)[5:],
}

BAD = {
    "empty": b"",
    "ascii without endsolid": b"solid frame\n" + FACET,
    "ascii without facets": b"solid frame\nendsolid frame\n",
    "ascii facet with two vertices": b"solid f\n" + FACET.replace(b"      vertex 0 1 0\n", b"")
                                     + b"endsolid f\n",
    "binary, count larger than data": _binary(3, 2),
    "binary, count smaller than data": _binary(1, 2),
    "binary, no triangles": _binary(0, 0),
    "short header": b"\0" * 50,
}


@pytest.mark.parametrize("data", GOOD.values(), ids=GOOD.keys())
def test_check_stl_accepts(tmp_path, data):
    """FR-12: a well-formed ASCII or binary STL with at least one triangle passes."""
    path = tmp_path / "frame.stl"
    path.write_bytes(data)
    check_stl(path)


@pytest.mark.parametrize("data", BAD.values(), ids=BAD.keys())
def test_check_stl_rejects(tmp_path, data):
    """FR-12: an empty file, an ASCII file that is truncated or has no complete facet,
    or a binary file whose triangle count does not match its size is an error."""
    path = tmp_path / "frame.stl"
    path.write_bytes(data)
    with pytest.raises(OutputError):
        check_stl(path)


def test_check_stl_missing_file(tmp_path):
    """FR-12: a missing file fails the check with OutputError (never passes silently)."""
    with pytest.raises(OutputError):
        check_stl(tmp_path / "absent.stl")


def test_stl_module_does_not_import_pythonscad():
    """FR-12: the STL check is pure Python, so the command line and tests
    can check an STL without the PythonSCAD module loaded."""
    code = ("import sys, scadbike_3d, scadbike_3d.stl; "
            "sys.exit('pythonscad' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
