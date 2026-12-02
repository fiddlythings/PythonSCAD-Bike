# SCAD-Bike

A bicycle frame designer that runs inside PythonSCAD (an OpenSCAD fork with
Python). You type builder dimensions (angles, tube lengths, BB drop, stay
spacings, tube sizes) into PythonSCAD's parameter panel and it derives stack,
reach, trail, wheelbase and the other numbers as you go. It handles diamond and
Hellenic layouts and writes a 3D model (STL) and a three-page PDF layout
sheet: page 1 is an overview of the side elevation fitted to one A4 page (not
to scale), page 2 the side elevation at 1:1, page 3 the rear triangle at 1:1 in
plan with true-length views of the stays. A command line does the same from a
design file.

For tube mitre templates, use the Sketchabike miter template generator:
[miter.sketchabike.com](https://miter.sketchabike.com/)
([source](https://github.com/sketchabike/miter-template)). Tiling or plotting
the full-size PDF is up to you.

## What it looks like

The default frame in PythonSCAD: the editor with `frame.py`, the 3D model, the
parameter panel (Customizer) and the "Frame numbers" panel.

![Diamond frame in PythonSCAD](docs/img/app-diamond-3d.png)

The same frame with the Hellenic layout chosen in the panel:

![Hellenic frame in PythonSCAD](docs/img/app-hellenic-3d.png)

### Example layout sheet

The PDF the default diamond frame produces (shown reduced). Page 1 is the
overview: the whole side elevation with its dimensions on one A4 page, drawn at
1:7 and marked "not to scale", with a title block of derived numbers and a
scale bar:

![Example sheet, page 1: overview of the side elevation](docs/example/example-diamond-page-1.png)

Pages 2 and 3 print at 1:1. Page 2 is the side elevation with the main
dimensions:

![Example sheet, page 2: side elevation at 1:1](docs/example/example-diamond-page-2.png)

Page 3 is the rear triangle in plan, with the chainstay and seat stay at their
true lengths:

![Example sheet, page 3: rear triangle at 1:1](docs/example/example-diamond-page-3.png)

The full-size PDFs and the design files they came from:

- Diamond: [example-diamond.pdf](docs/example/example-diamond.pdf),
  [example-diamond.scadbike.json](docs/example/example-diamond.scadbike.json)
- Hellenic: [example-hellenic.pdf](docs/example/example-hellenic.pdf),
  [example-hellenic.scadbike.json](docs/example/example-hellenic.scadbike.json)

## Requirements

- PythonSCAD 1.2.2 (tested with the 1.2.2 Linux AppImage; later versions are untested).
- Python 3.12 or later for the command line (tested with 3.13; PythonSCAD 1.2.2
  runs the same core on its bundled 3.12). The core uses only the standard
  library; the STL needs the `pythonscad` pip module.
- Tested on Linux only. Windows and macOS are untested.

## Installation

```
git clone https://github.com/fiddlythings/PythonSCAD-Bike
cd PythonSCAD-Bike
```

Install PythonSCAD 1.2.2 (on Linux, the AppImage). Nothing else is
needed for the app: `frame.py` loads the packages from its own folder.

For the command line, either run it from the repository folder:

```
python -m scadbike --help
```

or install it, which gives a `scadbike` command:

```
pip install .              # PDF only
pip install . pythonscad   # PDF and STL
```

With uv: `uv run python -m scadbike ...` from the repository folder.

## Using it in PythonSCAD

1. Open `frame.py` in PythonSCAD (File > Open), or start the app with
   `--trust-python frame.py`.
2. Trust it once. PythonSCAD has no plugin API, so SCAD-Bike is a Python
   package plus a design file, and the app asks before it runs Python code
   from a design. Choose "Trust Design" (or start the app with
   `--trust-python`).
3. Edit the frame in the Customizer (parameter panel). Inputs are in five
   groups (Layout, Geometry, Front end, Rear triangle, Tubes), each with its
   unit.
4. The "Frame numbers" panel shows stack, reach, trail and the other derived
   numbers, or what is wrong with the input.
5. F5 (and every panel change) previews the frame and writes nothing; the
   console says "Preview: no files written".
6. F6 (full render) writes `<name>.scadbike.json`, `<name>.pdf` and
   `<name>.stl` beside `frame.py`. `<name>` is the design name with anything
   other than ASCII letters, digits, `-` and `_` replaced by `_`. The console
   says "Render: wrote ..." with every file. Invalid input writes nothing.
   Every output is built and checked before any is written, and only then
   replaces an old file of the same name.

### Saving and loading designs

The app keeps panel values in named parameter sets: "+" adds one, the preset
box switches between them. File > Save writes all sets to `frame.json` beside
`frame.py`, and **overwrites `frame.json` without asking**. Unsaved panel
changes live only in the app. SCAD-Bike never writes `frame.json` while the
app is in use and never edits `frame.py`.

The `.scadbike.json` file F6 writes is the design file the command line reads.
To bring one back into the app, close `frame.py` in the app first, then:

```
python -m scadbike to-app my_frame.scadbike.json frame.json
```

## Command line

```
python -m scadbike DESIGN.scadbike.json [--no-stl]
python -m scadbike to-app DESIGN.scadbike.json frame.json
```

The first form writes the PDF and STL **beside the design file, named after
the file** (minus `.scadbike.json`, else minus `.json`): `my_frame.pdf` and
`my_frame.stl`. This differs from the app, which names its outputs after the
design name. `--no-stl` writes the PDF only. Without the `pythonscad` module
the PDF is still written and the command prints "STL skipped: pythonscad
module not available" (exit 0).

`to-app` adds the design to the app's parameter-set file as a new set named
after its design name (a missing `frame.json` is created). Close `frame.py` in
the app first, or its File > Save will drop the new set. It refuses a set name
that already exists.

Both forms refuse a design that fails validation or has a value with more than
two decimals, listing every problem in one run, in the app's wording.

Exit codes:

- 0: success.
- 1: invalid design, a PDF that cannot be built (for example a page over
  5000 mm), a refused `to-app`, or wrong usage. Each problem is printed to
  stderr as "- message"; nothing is written.
- 2: write failure, including an STL that cannot be rendered.

### Design files

A design file is JSON: `{"format_version": 2, "values": {...}}`, with every
input named in `values` (no more, no fewer). A file with another format
version is refused. The easiest way to get one is to press F6 in the app. To
start from the defaults instead:

```
python -c "from pathlib import Path; from scadbike import design_io, params; design_io.save(Path('my_frame.scadbike.json'), params.defaults())"
python -m scadbike my_frame.scadbike.json
```

## Printing the PDF

Page 1, the overview, is landscape A4 and not to scale: it says so, with its
scale (for example 1:7), and has a 100 mm scale bar drawn at that scale. Print
it on any A4 or Letter printer with fit-to-page; do not measure from it.

Pages 2 and 3: print at 100 % / actual size (the sheet says so). Each is sized
to fit its drawing at 1:1, so a large page needs a plotter or tiling. Check the
scale against the 100 mm ruler on the sheet before you use the drawing.

## Parameters

All lengths are in mm and all angles in degrees, with two-decimal precision
(the panel steps by 0.01). The full list of inputs with their meaning,
defaults and ranges is in `specs/PRD.md`, section 5.2; the derived numbers are
defined in section 5.3.

The chainstays meet the BB shell where you set them with "Chainstay inset at
BB shell face" (`cs_inset_bb`): how far each chainstay's joint on the shell
lies inside the shell's end face, at its outermost point. Positive is inside
the face; negative means the chainstay overhangs the face by that much. The
default, 0.5 mm, sits just inside. The chainstays' centre spacing at the BB
follows from the inset and is shown with the derived numbers as "Chainstay
spacing at BB".

A design can be valid and still carry a warning. Today there is one: a
negative inset gives "Warning: Chainstays overhang the BB shell faces by ...
mm (cs_inset_bb)." It shows in the PDF's title block, in the app's "Frame
numbers" panel and on the web page under the drawing, but not on the command
line. The design still builds and every file is written.

## Running the tests

```
uv run --python 3.13 --extra dev pytest -q
```

The suite runs on Python 3.12, 3.13 and 3.14 (use `--python 3.12`, `3.13` or
`3.14`). The default run leaves out the `app` and `web` tests below.

The `dev` extra installs pytest, the `pythonscad` pip module (for the tests
marked `pythonscad`, which build the 3D model and STL), `python-xlib` and
`playwright`. The PDF tests read the output back with Poppler (`pdfinfo`,
`pdftotext`, `pdftoppm`), which must be on `PATH`. Test files go to `tmp/test-output/`.
Expected values come from hand-worked examples and published geometry charts
(`specs/reference-frames.md`), not from the code under test.

The app suite (tests marked `app`, in `tests/e2e_app/`) drives the real
PythonSCAD AppImage on a virtual display with real key and mouse events. It is
skipped by default. It needs Linux, Xvfb and an executable AppImage, named by
the `SCADBIKE_PYTHONSCAD_APPIMAGE` environment variable:

```
SCADBIKE_PYTHONSCAD_APPIMAGE=/path/to/PythonSCAD.AppImage \
    uv run --extra dev pytest -m app tests/e2e_app -v
```

The web suite (tests marked `web`, in `tests/e2e_web/`) drives the built web
page in real browsers, Chromium and Firefox. It is skipped by default. It builds
the page itself with `tools/build_web.py` and serves it locally, so it needs the
Playwright browsers and the engine files in a folder named by
`SCADBIKE_ENGINE_DIR`. The engine files are `pythonscad.js`, `pythonscad.wasm`
and `pythonscad.data` from PythonSCAD's v1.2.2 release
(`pythonscad-v1.2.2-wasm.zip`). Running `tools/build_web.py` once downloads and
checks them and keeps them in `~/.cache/scadbike/engine/`, in a folder named for
the sha256 of the `.wasm` (see "Try it in the browser" below).

With `SCADBIKE_WEB_URL` set, the suite tests the page at that URL instead, such
as a deployed copy, and also checks how its server answers: the file types,
compression, `no-cache` and "not modified" replies (`tests/e2e_web/test_served.py`,
skipped otherwise). The 3D view's tests draw with WebGL, which headless Firefox
lacks on a host without EGL, so they run Firefox in a window on a private Xvfb
display and need Xvfb as well:

```
uv run --extra dev playwright install chromium firefox webkit
uv run python tools/build_web.py
SCADBIKE_ENGINE_DIR=~/.cache/scadbike/engine/9541e3a6e73dec813646671a36b54c2a14c3da448323e6d39bb294b824246cb8 \
    uv run --extra dev pytest -m web tests/e2e_web
```

## Try it in the browser

The web version runs the same Python core in a browser, with nothing to install:
you type the same dimensions, watch the drawing and the frame numbers, and
download the 1:1 PDF, the STL or the design file. Its engine is PythonSCAD built
for WebAssembly. The first visit downloads about 12 MB from a server that sends
the pre-compressed files the build writes, such as the container in `deploy/`; a
plain static server sends the files uncompressed, about 36 MB. Later visits only
check that the browser's copy is still current.

![The web version: inputs on the left, the side view and the frame numbers on the right](docs/img/web-workbench.png)

There is no hosted copy to link to; build and serve it yourself.

Build the site into `dist/web/`:

```
uv run python tools/build_web.py
```

It downloads the pinned engine from PythonSCAD's v1.2.2 release on GitHub
(`pythonscad-v1.2.2-wasm.zip`), checks the zip and the three engine files in it
against the sha256 values in `web/engine.lock.json`, and keeps them in
`~/.cache/scadbike/engine/`. To use engine files you already have, name their
folder in `SCADBIKE_ENGINE_DIR`; they are checked the same way. Any mismatch stops
the build, and nothing is written.

Serve `dist/web/` with the container in `deploy/` (see
[deploy/README.md](deploy/README.md)), or with any static web server that sends
the right types (`.wasm` as `application/wasm`, `.js` as `text/javascript`) and
`Cache-Control: no-cache` on every file.

## Status and limitations

This is the first release.

- Builder dimensions in only; stack and reach are derived, not inputs.
- Straight fork blades, raked at the crown; straight stays.
- Tubes in the 3D model run on their centre lines. Where a tube joins another (the
  stays, seat tube and down tube at the BB shell; the top and down tubes at the head
  tube; the top tube and seat stays at the seat tube, or the seat stays at the top tube
  on a Hellenic; the fork blades at the crown) its end is mitred to the outside of that
  part. Seat stay tops are capped; the head tube, steerer and stay ends at the dropouts
  are not cut. The drawings do not include mitre templates.
- No tube catalogue: tube sizes are typed in.

Planned: a fit-first mode that takes stack and reach as inputs, and BikeCAD
export.

## Licence

GPL-2.0-or-later, matching PythonSCAD. This program is free software; you can
redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation; either version 2 of the
License, or (at your option) any later version. See `LICENSE`.

The web page's 3D view uses three.js, which is MIT-licensed. Its files, with
their licence, are in `web/vendor/three/`.
