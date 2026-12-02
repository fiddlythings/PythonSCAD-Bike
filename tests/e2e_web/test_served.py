# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""How a deployed copy serves the page's files (PRD FR-34), checked over HTTP, no browser.

These tests check the server, not the build, so they run only against a deployed copy, such
as the container in deploy/: set SCADBIKE_WEB_URL to its address. They are skipped
otherwise, because the local test server in conftest.py is not what gets deployed.
"""

import gzip
import hashlib
import json
import os
import urllib.error
import urllib.request

import pytest
from conftest import URL_ENV

pytestmark = pytest.mark.web

# FR-34, "the right MIME types": the types a browser needs for each kind of file. A module
# script must have a JavaScript type (the HTML standard accepts both of these), a style
# sheet text/css, and WebAssembly streaming compilation application/wasm. The worker reads
# the .py files as text, so any text type serves; the engine's data file is binary.
TYPES = {
    "index.html": {"text/html"},
    "app.js": {"text/javascript", "application/javascript"},
    "version.json": {"application/json"},
    "style.css": {"text/css"},
    "py/scadbike/__init__.py": {"text/x-python", "text/plain"},
    "engine/pythonscad.wasm": {"application/wasm"},
    "engine/pythonscad.data": {"application/octet-stream"},
}
ENGINE = ("engine/pythonscad.js", "engine/pythonscad.wasm", "engine/pythonscad.data")
LARGE = "engine/pythonscad.wasm"  # 100 KB or more, so the build wrote a .gz sibling


@pytest.fixture(scope="module")
def base():
    url = os.environ.get(URL_ENV)
    if not url:
        pytest.skip(f"these tests check a deployed server's replies: set {URL_ENV} to its "
                    "address")
    return url.rstrip("/") + "/"


def get(base: str, path: str, headers: dict | None = None):
    """GET `path`: (status, headers, body as sent, still encoded if it was)."""
    request = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:  # urllib raises on a 304 too
        return error.code, error.headers, error.read()


def essence(content_type: str) -> str:
    return content_type.split(";")[0].strip().lower()


@pytest.mark.parametrize("path", sorted(TYPES))
def test_content_types(base, path):
    """FR-34: each kind of file is served with a type the browser accepts for it, wasm as
    application/wasm."""
    status, headers, _ = get(base, path)
    assert status == 200
    assert headers["Content-Type"], f"{path} is served with no Content-Type"
    assert essence(headers["Content-Type"]) in TYPES[path]


@pytest.mark.parametrize("path", sorted({*TYPES, *ENGINE}))
@pytest.mark.parametrize("encoding", ["identity", "gzip"])
def test_no_cache_everywhere(base, path, encoding):
    """FR-34: every file, the engine included and however it is encoded, is served
    `Cache-Control: no-cache`, so a browser revalidates it on each visit."""
    status, headers, _ = get(base, path, {"Accept-Encoding": encoding})
    assert status == 200
    assert headers["Cache-Control"] == "no-cache"


def decode(encoding: str | None, body: bytes) -> bytes:
    """The body as sent, decoded. Decoding br needs the brotli module, which the tests do not
    require: without it, a br reply is skipped, with the reason."""
    if encoding is None:
        return body
    if encoding == "gzip":
        return gzip.decompress(body)
    assert encoding == "br", f"unexpected Content-Encoding {encoding}"
    brotli = pytest.importorskip("brotli", reason="the server sent br; checking it needs brotli")
    return brotli.decompress(body)


# (what the client sends as Accept-Encoding, the Content-Encodings the server may choose):
# a client that takes gzip only; one that takes br and gzip, as browsers do (the container
# sends br where the build wrote .br siblings, else gzip); and one that takes the file only
# as it is, by asking for identity or by refusing gzip with q=0.
ACCEPTED = {
    "gzip": ("gzip", {"gzip"}),
    "br-gzip": ("br, gzip", {"br", "gzip"}),
    "identity": ("identity", {None}),
    "gzip-refused": ("gzip;q=0", {None}),
}


@pytest.mark.parametrize("case", list(ACCEPTED))
def test_large_file_sent_as_accepted(base, case):
    """FR-34: a file of 100 KB or more goes out compressed from its pre-compressed sibling,
    in an encoding the client accepts, and as it is to a client that accepts none. Either
    way the decoded bytes are the pinned engine file (the sha256 in version.json), and the
    reply varies by Accept-Encoding, so no cache in between hands an encoded file to a client
    that cannot read it."""
    accept, allowed = ACCEPTED[case]
    _, _, versions = get(base, "version.json")
    pinned = json.loads(versions)["engine"]["sha256"]["pythonscad.wasm"]
    status, headers, body = get(base, LARGE, {"Accept-Encoding": accept})
    assert status == 200
    encoding = headers["Content-Encoding"]
    assert encoding in allowed
    assert int(headers["Content-Length"]) == len(body)
    assert hashlib.sha256(decode(encoding, body)).hexdigest() == pinned
    assert "accept-encoding" in headers["Vary"].lower()
    assert essence(headers["Content-Type"]) == "application/wasm"


@pytest.mark.parametrize("path", sorted({*TYPES, *ENGINE}))
@pytest.mark.parametrize("encoding", ["identity", "gzip"])
def test_revisit_gets_not_modified(base, path, encoding):
    """FR-34: a revisit costs a small "not modified" reply: each file has an ETag, and a
    request that names it (If-None-Match) is answered 304 with no body, still no-cache."""
    accept = {"Accept-Encoding": encoding}
    status, headers, _ = get(base, path, accept)
    assert status == 200
    etag = headers["ETag"]
    assert etag
    status, headers, body = get(base, path, {**accept, "If-None-Match": etag})
    assert (status, body) == (304, b"")
    assert headers["Cache-Control"] == "no-cache"
