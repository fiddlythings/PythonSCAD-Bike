// Copyright (C) 2026 Reagen Ward
// SPDX-License-Identifier: GPL-2.0-or-later

// The engine worker (PRD FR-26, FR-32).
//
// It loads the pinned PythonSCAD WebAssembly engine, writes our Python packages into the
// engine's file system from py/manifest.json, and answers the page's requests through
// scadbike_web.bridge.call. Python runs only through the engine's embedding API
// (EmsEvaluatePython); the worker never calls callMain, so no trust prompt can appear.
//
// Messages from the page:
//   {type: "request", id, op, ...}      a bridge request (see scadbike_web/bridge.py)
// Messages to the page:
//   {type: "progress", loaded, total}   bytes of the engine's data file received so far
//                                       (decoded), of its size; each null while unknown
//   {type: "ready", version}            the engine runs and the bridge is imported
//   {type: "failed", message}           the engine could not start, or stopped working
//   {type: "file", id, name, bytes}     a file a reply names (bytes: a transferred
//                                       Uint8Array), posted just before that reply
//   {type: "reply", reply}              the bridge's reply, {id, ok, ...}
//
// Requests run one at a time, in arrival order; requests that arrive while the engine loads
// wait for it. At most one update and one stl wait in the queue: a newer one replaces the
// waiting one, which gets the reply {id, ok: false, superseded: true}. pdf, save and load are
// never dropped.

import factory from './engine/pythonscad.js';

const BASE = new URL('./', import.meta.url);
const PACKAGES = '/sb';
const OUT = '/out';
const REQUEST = '/req.json';
const VERSION = '/version.json';
const COALESCED = new Set(['update', 'stl']);
const STDERR_LINES = 20;

let engine = null;
let evaluate = null;  // EmsEvaluatePython: '' on success, else the Python traceback
// The size of the engine's data file, from the engine's own metadata (see start): the total
// for the progress bar.
let dataSize = null;
let ready = false;
let stopped = false;
let running = false;
const queue = [];
const stderr = [];  // the engine's last stderr lines, added to a failure message

self.onmessage = (event) => receive(event.data);
// Emscripten's data loader rejects a promise nobody awaits when its fetch fails (a 404 or
// a network error); without this, the load would hang until the page's watchdog fires.
self.addEventListener('unhandledrejection', (event) => {
  event.preventDefault();  // handled: it becomes the failure message
  fail(describe(event.reason));
});
start();

function post(message, transfer = []) {
  self.postMessage(message, transfer);
}

function describe(error) {
  return error instanceof Error ? `${error.name}: ${error.message}` : String(error);
}

function fail(message) {
  if (stopped) return;
  stopped = true;
  const tail = stderr.length ? `\n\nEngine output:\n${stderr.join('\n')}` : '';
  post({type: 'failed', message: message + tail});
}

function keepStderr(line) {
  console.warn(line);
  stderr.push(line);
  if (stderr.length > STDERR_LINES) stderr.shift();
}

// Emscripten reports the data download as "Downloading data... (loaded/total)". It counts
// the bytes received after decoding, but takes its total from the Content-Length header,
// which is the compressed size when the server sends the file gzip- or brotli-encoded; so
// the total used is the data file's own size. A status without counts, or an unknown size,
// leaves the bar indeterminate.
function progress(status) {
  if (ready) return;
  const counts = /\((\d+)\/(\d+)\)/.exec(status || '');
  post({type: 'progress',
        loaded: counts ? Number(counts[1]) : null,
        total: counts ? dataSize : null});
}

async function fetchOk(path) {
  const url = new URL(path, BASE);
  // no-cache: revalidate, so a page update never mixes old and new Python files.
  const response = await fetch(url, {cache: 'no-cache'});
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}: ${url}`);
  return response;
}

function python(code) {
  const traceback = evaluate(code, 0);
  if (traceback) throw new Error(traceback);
}

async function writePackages() {
  const {files} = await (await fetchOk('py/manifest.json')).json();
  const texts = await Promise.all(files.map(async (f) => (await fetchOk(`py/${f}`)).text()));
  files.forEach((file, i) => {
    const path = `${PACKAGES}/${file}`;
    engine.FS.mkdirTree(path.slice(0, path.lastIndexOf('/')));
    engine.FS.writeFile(path, texts[i]);
  });
}

function engineVersion() {
  python(`import json, sys, openscad
with open('${VERSION}', 'w', encoding='utf-8') as f:
    json.dump({'pythonscad': openscad.version_string(), 'python': sys.version.split()[0]}, f)`);
  const v = JSON.parse(engine.FS.readFile(VERSION, {encoding: 'utf8'}));
  return `PythonSCAD ${v.pythonscad}, Python ${v.python}`;
}

async function start() {
  try {
    engine = await factory({
      noInitialRun: true,
      locateFile: (path) => new URL(`engine/${path}`, BASE).href,
      print: (line) => console.log(line),
      printErr: keepStderr,
      setStatus: progress,
      // Emscripten asks whether the data file was fetched already, giving its size from the
      // engine's metadata; the answer is no (null), so it fetches the file itself.
      getPreloadedPackage: (name, size) => {
        dataSize = size;
        return null;
      },
      onAbort: (what) => fail(`The engine stopped: ${what}`),
    });
    if (stopped) return;
    engine.cwrap('EmsInitPython', null, [])();
    evaluate = engine.cwrap('EmsEvaluatePython', 'string', ['string', 'number']);
    await writePackages();
    engine.FS.mkdirTree(OUT);
    python(`import sys; sys.path.insert(0, '${PACKAGES}'); import scadbike_web.bridge as _b`);
    const version = engineVersion();
    if (stopped) return;
    ready = true;
    post({type: 'ready', version});
    schedule();
  } catch (error) {
    fail(describe(error));
  }
}

function receive(message) {
  if (message?.type !== 'request') {
    post({type: 'reply', reply: {id: message?.id ?? null, ok: false,
                                 error: `Unknown message type: ${message?.type}`}});
    return;
  }
  if (COALESCED.has(message.op)) {
    const waiting = queue.findIndex((r) => r.op === message.op);
    if (waiting !== -1) {
      const [old] = queue.splice(waiting, 1);
      post({type: 'reply', reply: {id: old.id, ok: false, superseded: true}});
    }
  }
  queue.push(message);
  schedule();
}

// One request per task, so that messages which arrived during a request are received (and
// coalesced) before the next one starts.
function schedule() {
  if (!ready || stopped || running || queue.length === 0) return;
  running = true;
  setTimeout(() => {
    running = false;
    if (stopped) return;
    runNext();
    schedule();
  }, 0);
}

function clear(dir) {
  for (const name of engine.FS.readdir(dir)) {
    if (name === '.' || name === '..') continue;
    const path = `${dir}/${name}`;
    if (engine.FS.isDir(engine.FS.stat(path).mode)) {
      clear(path);
      engine.FS.rmdir(path);
    } else {
      engine.FS.unlink(path);
    }
  }
}

function runNext() {
  const {type, ...request} = queue.shift();
  let traceback;
  try {
    clear(OUT);
    engine.FS.writeFile(REQUEST, JSON.stringify(request));
    traceback = evaluate(
      `_b.call(open('${REQUEST}', encoding='utf-8').read(), '${OUT}')`, 0);
  } catch (error) {
    // The engine itself failed (it aborted or ran out of memory); it cannot go on.
    post({type: 'reply', reply: {id: request.id, ok: false, error: describe(error)}});
    fail(`The engine stopped: ${describe(error)}`);
    return;
  }
  if (traceback) {
    post({type: 'reply', reply: {id: request.id, ok: false, error: traceback}});
    return;
  }
  let reply;
  try {
    reply = JSON.parse(engine.FS.readFile(`${OUT}/reply.json`, {encoding: 'utf8'}));
    if (reply.file) {
      const bytes = engine.FS.readFile(`${OUT}/${reply.file}`);
      post({type: 'file', id: reply.id, name: reply.file, bytes}, [bytes.buffer]);
    }
  } catch (error) {
    reply = {id: request.id, ok: false, error: `Reading the reply failed: ${describe(error)}`};
  }
  post({type: 'reply', reply});
}
