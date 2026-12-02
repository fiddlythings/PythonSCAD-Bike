# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""The engine worker and the page shell (PRD FR-26, FR-32).

The engine is the pinned PythonSCAD WebAssembly build, run in a Web Worker through its
embedding API only. Failure cases block one file with Playwright's routing.
"""

import hashlib
import re

import pytest
from conftest import screenshot, wait_ready
from playwright.sync_api import expect

from scadbike.design_io import to_json
from scadbike.drawing.sheet import make_pdf
from scadbike.params import defaults
from scadbike.validate import check, safe_name
from scadbike_3d.stl import check_stl

pytestmark = pytest.mark.web

FAILED = '[data-engine="failed"]'
FAILED_TEXT = "The engine could not load"
DATA = "**/engine/pythonscad.data"
# A test init script, not part of the page: it records each data-engine state the page
# goes through and each determinate state of the progress bar.
RECORD = """
window.__seen = {engine: [], progress: []};
new MutationObserver(() => {
  const state = document.body && document.body.dataset.engine;
  if (state && state !== window.__seen.engine.at(-1)) window.__seen.engine.push(state);
  const bar = document.getElementById('engine-progress');
  if (bar && bar.hasAttribute('value'))
    window.__seen.progress.push([Number(bar.getAttribute('value')), Number(bar.max)]);
}).observe(document, {subtree: true, childList: true, attributes: true,
                      attributeFilter: ['data-engine', 'value', 'max']});
"""


def failure_detail(page) -> str:
    return page.locator("#engine-error").text_content()


# How the engine's data file may come (FR-34): (the Accept-Encoding asked for, or None for the
# browser's own, and the Content-Encodings the server may answer with). A browser accepts br
# and gzip; the container sends br where the build wrote .br siblings, else gzip. A client
# that asks for the file as it is, or refuses gzip with q=0, gets it uncompressed. Browsers
# do not let a route change their Accept-Encoding, so for those two the test fetches the
# file with that header itself and answers the browser's request with the server's reply.
ENCODINGS = {
    "compressed": (None, {"gzip", "br"}),
    "identity": ("identity", {None}),
    "gzip-refused": ("gzip;q=0", {None}),
}


@pytest.mark.parametrize("case", list(ENCODINGS))
def test_engine_becomes_ready_without_dialogs(page, site, case):
    """FR-26, FR-32, FR-34: the engine loads in the worker with no dialog (no trust prompt).
    `data-engine` goes from loading to ready, and the progress bar showed bytes received of
    the total. The engine's data file comes compressed, as the site serves large files to a
    browser that accepts that (FR-34), or uncompressed to one that does not; either way the
    bar's total is the data file's own decoded size (the pinned file's), never a smaller
    compressed one, and the last count equals it, so the bar is full only when the whole
    file is in. The page shows the engine's version, which runs CPython 3.14."""
    accept, allowed = ENCODINGS[case]
    responses = []  # (status, Content-Encoding) of each reply to a request for the data file

    def as_asked(route):
        reply = route.fetch(headers={**route.request.headers, "accept-encoding": accept})
        responses.append((reply.status, reply.headers.get("content-encoding")))
        route.fulfill(response=reply)

    if accept:
        page.route(DATA, as_asked)
    else:
        page.on("response", lambda r: r.url.endswith(DATA.removeprefix("**"))
                and responses.append((r.status, r.headers.get("content-encoding"))))
    page.add_init_script(RECORD)
    page.goto(site)
    wait_ready(page)
    data = page.request.get(f"{site}{DATA.removeprefix('**/')}").body()  # decoded
    pinned = page.request.get(f"{site}version.json").json()["engine"]["sha256"]
    assert hashlib.sha256(data).hexdigest() == pinned["pythonscad.data"]
    seen = page.evaluate("window.__seen")
    assert seen["engine"] == ["loading", "ready"]
    sent = [encoding for status, encoding in responses if status == 200]
    assert len(sent) == 1 and sent[0] in allowed, responses
    assert seen["progress"], "the progress bar never showed bytes received"
    assert {total for _, total in seen["progress"]} == {len(data)}
    loaded, total = seen["progress"][-1]
    assert loaded == total == len(data)
    version = page.locator("#engine-version")
    expect(version).to_be_visible()
    expect(version).to_contain_text(re.compile(r"PythonSCAD \d+\.\d+\.\d+"))
    expect(version).to_contain_text(re.compile(r"Python 3\.14\.\d+"))
    expect(page.locator("#engine-progress")).to_be_hidden()
    if case == "compressed":
        screenshot(page, "ready-shell")


def _manifest_with(change):
    def handle(route):
        response = route.fetch()
        manifest = response.json()
        change(manifest["files"])
        route.fulfill(response=response, json=manifest)
    return handle


def _not_found(route):
    route.fulfill(status=404, body="not found")


# case: (route pattern, handler, console errors to allow, expected failure detail)
FAILURES = {
    "engine-js-404": ("**/engine/pythonscad.js", _not_found, r"pythonscad\.js", r"worker"),
    "engine-wasm-404": ("**/engine/pythonscad.wasm", _not_found, r"pythonscad\.wasm",
                        r"wasm"),
    "engine-data-404": (DATA, _not_found, r"pythonscad\.data", r"404.*pythonscad\.data"),
    "package-file-404": ("**/py/manifest.json",
                         _manifest_with(lambda files: files.append("scadbike/missing.py")),
                         r"missing\.py", r"404.*py/scadbike/missing\.py"),
    "bridge-import-fails": ("**/py/manifest.json",
                            _manifest_with(lambda files: files.remove("scadbike/cli.py")),
                            None, r"ModuleNotFoundError: No module named 'scadbike\.cli'"),
}


@pytest.mark.parametrize("case", sorted(FAILURES))
def test_engine_404_and_import_failure(page, site, console, case):
    """FR-32: a non-2xx fetch of any engine or package file, or a bridge import that fails,
    makes the pane say the engine could not load, with Retry. It fails at once from the
    error itself, long before the 180 s watchdog, and the detail names the cause."""
    pattern, handler, allow, detail = FAILURES[case]
    if allow:
        console.allow(allow)
    page.route(pattern, handler)
    page.goto(site)
    page.wait_for_selector(FAILED, state="attached", timeout=60_000)
    expect(page.get_by_text(FAILED_TEXT)).to_be_visible()
    expect(page.get_by_role("button", name="Retry")).to_be_visible()
    assert re.search(detail, failure_detail(page)), failure_detail(page)


# Drives worker.js directly: sends seven requests at once, before the engine is ready, and
# returns every message except progress. Files come back as their sha256, and the STL
# (ASCII from this engine) also as text.
DRIVE_WORKER = """
async ([today]) => {
  const params = await (await fetch('params.json')).json();
  const values = Object.fromEntries(params.params.map((p) => [p.name, p.default]));
  const worker = new Worker('worker.js', {type: 'module'});
  const seen = [];
  const hex = (buf) => Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
  const done = new Promise((resolve, reject) => {
    worker.onmessage = async ({data}) => {
      if (data.type === 'progress') return;
      if (data.type === 'file') {
        seen.push({type: 'file', id: data.id, name: data.name,
                   isBytes: data.bytes instanceof Uint8Array, sha256: null,
                   text: data.name.endsWith('.stl') ? new TextDecoder().decode(data.bytes) : null});
        const entry = seen.at(-1);
        entry.sha256 = hex(await crypto.subtle.digest('SHA-256', data.bytes));
        return;
      }
      seen.push(data);
      if (data.type === 'failed') reject(new Error(data.message));
      if (data.type === 'reply' && data.reply.id === 7) resolve();
    };
  });
  const send = (id, op, extra = {}) => worker.postMessage({type: 'request', id, op, values, ...extra});
  send(1, 'update'); send(2, 'update'); send(3, 'update');
  send(4, 'pdf', {today}); send(5, 'save'); send(6, 'stl'); send(7, 'stl');
  await done;
  await new Promise((r) => setTimeout(r, 0));  // let the last digest finish
  worker.terminate();
  return seen;
}
"""


def test_worker_queue_and_files(page, site, tmp_path):
    """FR-26, FR-30: the worker answers JSON requests through the bridge, one at a time.
    Requests sent while the engine loads wait for it. Of the waiting updates and STLs only
    the newest runs; each replaced one gets a superseded reply. PDF and Save are never
    dropped. Each file comes as bytes just before the reply that names it, intact: the PDF
    and the design file equal the core's byte for byte (the values went through JavaScript,
    which writes 73.0 as 73), and the STL passes `check_stl`."""
    values = defaults()
    today = "2026-12-01"
    stem = safe_name(values["design_name"])
    page.goto(site)
    seen = page.evaluate(DRIVE_WORKER, [today])

    def reply(id_):
        return next(m["reply"] for m in seen if m["type"] == "reply" and m["reply"]["id"] == id_)

    order = [(m["type"], m.get("id", m.get("reply", {}).get("id"))) for m in seen]
    assert order == [("reply", 1), ("reply", 2), ("reply", 6), ("ready", None),
                     ("reply", 3), ("file", 4), ("reply", 4), ("file", 5), ("reply", 5),
                     ("file", 7), ("reply", 7)]
    for id_ in (1, 2, 6):
        assert reply(id_) == {"id": id_, "ok": False, "superseded": True}
    update = reply(3)
    assert update["ok"] and update["problems"] == [] and update["side_svg"].startswith("<svg")
    files = {m["id"]: m for m in seen if m["type"] == "file"}
    names = {4: f"{stem}.pdf", 5: f"{stem}.scadbike.json", 7: f"{stem}.stl"}
    for id_, name in names.items():
        assert files[id_]["name"] == name and files[id_]["isBytes"]
        assert reply(id_) == {"id": id_, "ok": True, "file": name}
    frame, problems = check(values)
    assert problems == []
    assert files[4]["sha256"] == hashlib.sha256(make_pdf(frame, values, today)).hexdigest()
    assert files[5]["sha256"] == hashlib.sha256(to_json(values).encode("utf-8")).hexdigest()
    stl = tmp_path / names[7]
    stl.write_text(files[7]["text"], encoding="ascii")
    check_stl(stl)


@pytest.mark.parametrize("block", ["abort", "hang"])
def test_missing_data_fails_with_retry(page, site, console, block):
    """FR-32: the engine's data file blocked (the request aborted, or never answered) never
    leaves the page hanging: it says the engine could not load, with Retry, at the latest
    when the load watchdog fires (?engineTimeout=10 here, 180 s by default). Once the file
    is reachable again, Retry makes the engine ready."""
    console.allow(r"pythonscad\.data")
    held = []
    page.route(DATA, (lambda route: route.abort()) if block == "abort"
               else (lambda route: held.append(route)))
    page.goto(site + "?engineTimeout=10")
    page.wait_for_selector(FAILED, state="attached", timeout=60_000)
    expect(page.get_by_text(FAILED_TEXT)).to_be_visible()
    if block == "hang":
        assert held, "the engine never asked for its data"
        assert "not ready after 10 s" in failure_detail(page)
    screenshot(page, f"failed-{block}")
    for route in held:  # the failed worker is gone; let its request go
        route.abort()
    page.unroute(DATA)
    page.get_by_role("button", name="Retry").click()
    wait_ready(page)
    expect(page.get_by_text(FAILED_TEXT)).to_be_hidden()
