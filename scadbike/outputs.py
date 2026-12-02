# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Checked writes: every output replaces its old file only after passing a check (FR-16)."""

import os
import re
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path

from scadbike.pdf.page import MAX_SIDE
from scadbike.pdf.writer import PT_PER_MM


class OutputError(RuntimeError):
    """A freshly written output failed its check."""


class BuildError(RuntimeError):
    """An output could not be built, so nothing was written; __cause__ is the error."""


def not_built(what: str, err: Exception) -> str:
    """How an output that could not be built is reported: "<what> not built (<error type>:
    <message>)", by the command line and by the web page alike (FR-16)."""
    return f"{what} not built ({type(err).__name__}: {err})"


def build_output(what: str, make: Callable[[], bytes]) -> bytes:
    """`make()`, the output's bytes; on any error, BuildError `not_built(what, error)`.
    Callers build every output before writing any (FR-16)."""
    try:
        return make()
    except Exception as err:
        raise BuildError(not_built(what, err)) from err


def _target_mode(path: Path) -> int:
    """Existing file's permissions, else the default for a new file (0o666 & ~umask)."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        umask = os.umask(0)
        os.umask(umask)
        return 0o666 & ~umask


def write_checked(path: Path, data: bytes, check: Callable[[Path], None]) -> None:
    """Write `data` to a temp file beside `path`, run `check` on it, then replace `path`.

    On any failure the temp file is deleted, `path` is left untouched and the error
    propagates. The result keeps the old file's permissions (new: 0o666 & ~umask).
    """
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, _target_mode(path))
        check(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


_OBJ_HEADER = re.compile(rb"(\d+) 0 obj\b")
_STREAM = re.compile(rb"stream\r?\n")
_LENGTH = re.compile(rb"/Length\s+(\d+)\b")
_REF = rb"\s+(\d+)\s+0\s+R"
_NUM = rb"\s*(-?[\d.]+)"
_MEDIABOX = re.compile(rb"/MediaBox\s*\[" + _NUM * 4 + rb"\s*\]")


def _objects(data: bytes) -> tuple[dict[int, bytes], int]:
    """Object number -> dictionary text (stream bodies skipped via /Length), and the
    offset after the last object. Stream contents (drawn text) are never searched."""
    objects: dict[int, bytes] = {}
    pos = 0
    while (header := _OBJ_HEADER.search(data, pos)) is not None:
        start = header.end()
        end = data.find(b"endobj", start)
        stream = _STREAM.search(data, start, end if end != -1 else len(data))
        if stream:
            length = _LENGTH.search(data, start, stream.start())
            if length is None:
                raise OutputError(f"object {header[1].decode()}: stream without /Length")
            body_end = stream.end() + int(length[1])
            if not re.match(rb"\r?\n?endstream", data[body_end : body_end + 11]):
                raise OutputError(f"object {header[1].decode()}: stream /Length is wrong")
            objects[int(header[1])] = data[start : stream.start()]
            end = data.find(b"endobj", body_end)
        else:
            objects[int(header[1])] = data[start:end]
        if end == -1:
            raise OutputError(f"object {header[1].decode()}: no endobj (truncated?)")
        pos = end + len(b"endobj")
    return objects, pos


def _ref(body: bytes, key: bytes, what: str) -> int:
    m = re.search(re.escape(key) + _REF, body)
    if m is None:
        raise OutputError(f"{what} has no {key.decode()} reference")
    return int(m[1])


def check_pdf(path: Path, pages: int) -> None:
    """Structural check of a PDF from our writer; raises OutputError on any fault.

    Header and %%EOF present; the trailer's /Root catalog points at a page tree whose
    /Count equals its /Kids and equals `pages`; every kid is a /Type /Page object with a
    MediaBox no larger than MAX_SIDE mm per side. Stream contents are skipped by
    /Length, so drawn text cannot look like structure. Flat page trees only (ours).
    Not a general PDF validator.
    """
    data = Path(path).read_bytes()
    if not data:
        raise OutputError(f"{path}: empty file")
    if not data.startswith(b"%PDF-"):
        raise OutputError(f"{path}: no %PDF- header")
    if not data.rstrip().endswith(b"%%EOF"):
        raise OutputError(f"{path}: no %%EOF at the end (truncated?)")
    try:
        _check_page_tree(data, pages)
    except OutputError as err:
        raise OutputError(f"{path}: {err}") from None


def _check_page_tree(data: bytes, pages: int) -> None:
    objects, end = _objects(data)
    trailer = data.find(b"trailer", end)
    if trailer == -1:
        raise OutputError("no trailer")
    catalog = objects.get(_ref(data[trailer:], b"/Root", "trailer"))
    if catalog is None:
        raise OutputError("trailer /Root is not an object")
    tree = objects.get(_ref(catalog, b"/Pages", "catalog"))
    if tree is None or not re.search(rb"/Type\s*/Pages\b", tree):
        raise OutputError("catalog /Pages is not a page tree")
    count = re.search(rb"/Count\s+(\d+)", tree)
    kids = re.search(rb"/Kids\s*\[([^\]]*)\]", tree)
    if count is None or kids is None:
        raise OutputError("page tree lacks /Count or /Kids")
    refs = [int(n) for n in re.findall(rb"(\d+)\s+0\s+R", kids[1])]
    if int(count[1]) != len(refs):
        raise OutputError(f"page tree /Count {int(count[1])} but {len(refs)} kids")
    if len(refs) != pages:
        raise OutputError(f"{len(refs)} page(s), expected {pages}")
    limit = MAX_SIDE * PT_PER_MM
    for number, ref in enumerate(refs, start=1):
        body = objects.get(ref)
        if body is None or not re.search(rb"/Type\s*/Page(?![A-Za-z])", body):
            raise OutputError(f"page {number} is not a /Type /Page object")
        box = _MEDIABOX.search(body)
        if box is None:
            raise OutputError(f"page {number} has no MediaBox")
        x0, y0, x1, y1 = (float(v) for v in box.groups())
        if abs(x1 - x0) > limit + 1e-3 or abs(y1 - y0) > limit + 1e-3:
            raise OutputError(f"page {number} is larger than {MAX_SIDE:g} mm on a side")
