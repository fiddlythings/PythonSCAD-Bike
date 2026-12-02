# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Checked writes and PDF output checks (FR-16: outputs never silently overwrite)."""

import os
import stat

import pytest

from scadbike.drawing.primitives import Line, View
from scadbike.outputs import OutputError, check_pdf, write_checked
from scadbike.pdf.page import TitleBlock, layout_page
from scadbike.pdf.writer import render_pdf


def _pdf(pages: int, name: str = "T") -> bytes:
    title = TitleBlock(name, "2026-12-01", "diamond", "0.1.0", {"stack": 1.0})
    view = View("v", [Line((0, 0), (100, 50), "outline")])
    return render_pdf([layout_page([view], title)] * pages)


def _no_check(path):
    pass


def test_successful_write_replaces(tmp_path):
    """FR-16: a write that passes its check replaces the old file; no temp file left."""
    path = tmp_path / "out.pdf"
    path.write_bytes(b"old")
    write_checked(path, b"new", _no_check)
    assert path.read_bytes() == b"new"
    assert [p.name for p in tmp_path.iterdir()] == ["out.pdf"]


def test_check_sees_new_data_before_replace(tmp_path):
    """FR-16: the check runs on the new bytes while the old file is still in place."""
    path = tmp_path / "out.pdf"
    path.write_bytes(b"old")
    seen = {}

    def check(candidate):
        seen["candidate"] = candidate.read_bytes()
        seen["target"] = path.read_bytes()
        seen["same_folder"] = candidate.parent == path.parent

    write_checked(path, b"new", check)
    assert seen == {"candidate": b"new", "target": b"old", "same_folder": True}


def test_failed_check_keeps_old_file(tmp_path):
    """FR-16: a failing check leaves the old file byte-identical and no temp file."""
    path = tmp_path / "out.pdf"
    path.write_bytes(b"old bytes")

    def check(candidate):
        raise OutputError("bad output")

    with pytest.raises(OutputError, match="bad output"):
        write_checked(path, b"new", check)
    assert path.read_bytes() == b"old bytes"
    assert [p.name for p in tmp_path.iterdir()] == ["out.pdf"]


def test_failed_check_new_file_not_created(tmp_path):
    """FR-16: a failing check on a first write creates nothing."""
    path = tmp_path / "out.pdf"
    with pytest.raises(OutputError):
        write_checked(path, b"x", lambda p: check_pdf(p, pages=1))
    assert list(tmp_path.iterdir()) == []


def test_read_only_folder(tmp_path):
    """FR-16: a read-only folder raises OSError; old file intact."""
    folder = tmp_path / "locked"
    folder.mkdir()
    path = folder / "out.pdf"
    path.write_bytes(b"old")
    os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("cannot make folder read-only (running as root)")
        with pytest.raises(OSError):
            write_checked(path, b"new", _no_check)
        assert path.read_bytes() == b"old"
        assert [p.name for p in folder.iterdir()] == ["out.pdf"]
    finally:
        os.chmod(folder, stat.S_IRWXU)


def test_permissions_kept(tmp_path):
    """FR-16 (with FR-13's rule): new files get 0o666 & ~umask; replaced keep their mode."""
    umask = os.umask(0)
    os.umask(umask)
    new = tmp_path / "new.pdf"
    write_checked(new, b"x", _no_check)
    assert stat.S_IMODE(new.stat().st_mode) == 0o666 & ~umask
    old = tmp_path / "old.pdf"
    old.write_bytes(b"x")
    os.chmod(old, 0o640)
    write_checked(old, b"y", _no_check)
    assert stat.S_IMODE(old.stat().st_mode) == 0o640


def test_check_pdf_accepts_good(tmp_path):
    """FR-16/FR-17: a three-page PDF from our writer, like the sheet, passes the
    three-page check."""
    path = tmp_path / "ok.pdf"
    path.write_bytes(_pdf(3))
    check_pdf(path, pages=3)


@pytest.mark.parametrize(
    "data",
    [b"", _pdf(2)[:-200], _pdf(2)[:9], b"not a pdf at all\n%%EOF\n"],
    ids=["empty", "truncated-tail", "header-only", "no-header"],
)
def test_check_pdf_rejects_broken(tmp_path, data):
    """FR-16: empty, truncated or non-PDF files fail the check."""
    path = tmp_path / "bad.pdf"
    path.write_bytes(data)
    with pytest.raises(OutputError):
        check_pdf(path, pages=2)


def test_check_pdf_rejects_wrong_page_count(tmp_path):
    """FR-16/FR-17: a two-page PDF fails when the sheet's three pages are expected."""
    path = tmp_path / "two.pdf"
    path.write_bytes(_pdf(2))
    with pytest.raises(OutputError, match="page"):
        check_pdf(path, pages=3)


def test_check_pdf_rejects_oversized_page(tmp_path):
    """FR-16/FR-21: a page MediaBox over 5000 mm fails the check."""
    data = _pdf(1)
    start = data.index(b"/MediaBox [") + len(b"/MediaBox [")
    end = data.index(b"]", start)
    too_big = b"0 0 14200 100"  # 14200 pt = 5009.4 mm
    path = tmp_path / "big.pdf"
    path.write_bytes(data[:start] + too_big + data[end:])
    with pytest.raises(OutputError, match="5000"):
        check_pdf(path, pages=1)


def test_check_pdf_rejects_page_without_mediabox(tmp_path):
    """FR-16/FR-21: a page with no MediaBox cannot be checked, so it fails."""
    path = tmp_path / "nobox.pdf"
    path.write_bytes(_pdf(1).replace(b"/MediaBox", b"/NotABox"))
    with pytest.raises(OutputError, match="MediaBox"):
        check_pdf(path, pages=1)


@pytest.mark.parametrize(
    "name",
    ["x /Type /Page y", "a endobj b", "s endstream 1 0 obj t", "<< /Type /Pages >>"],
)
def test_check_pdf_ignores_page_like_design_text(tmp_path, name):
    """FR-16/FR-17: PDF syntax inside drawn text (content streams) does not change
    the page count; the check reads the page tree, not text."""
    path = tmp_path / "text.pdf"
    path.write_bytes(_pdf(2, name))
    check_pdf(path, pages=2)
    with pytest.raises(OutputError, match="page"):
        check_pdf(path, pages=3)


def test_check_pdf_rejects_count_kids_mismatch(tmp_path):
    """FR-16/FR-17: a page tree whose /Count disagrees with its /Kids fails."""
    path = tmp_path / "count.pdf"
    path.write_bytes(_pdf(2).replace(b"/Count 2", b"/Count 3"))
    with pytest.raises(OutputError):
        check_pdf(path, pages=2)


def test_write_checked_fsyncs_before_check(tmp_path, monkeypatch):
    """FR-16: the new bytes are flushed to disk (fsync) before the check and replace."""
    order = []
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (order.append("fsync"), real_fsync(fd)))
    write_checked(tmp_path / "f.bin", b"data", lambda p: order.append("check"))
    assert order == ["fsync", "check"]
