# PRD: SCAD-Bike, a PythonSCAD bicycle frame designer

Status: v2. This document is the project's governing specification: the code and tests
follow it, and it is meant to be complete enough to rebuild the software from.

Marking: **[U]** = a user requirement, decided by the author. **[P]** = a proposed design
detail, open to revision. **[B]** = left to the builder.

## 1. Purpose

A parametric frame designer that runs inside PythonSCAD (an OpenSCAD fork with Python).
Its intended user is a framebuilder who designs and builds steel frames. The tool turns a set of builder dimensions
into a 3D model and a full-size PDF layout drawing for the bench. **[U]**

It serves the author's own needs first. It is open source under GPL-2.0-or-later and
available for other framebuilders to try or use. It is not a product and has no support
promise. **[U]**

## 2. Goals, non-goals, anti-goals

### Goals (first release)

- G1. Design diamond and Hellenic frames from builder dimensions in PythonSCAD's parameter panel. **[U]**
- G2. Show every derived number (including stack and reach) live while editing. **[U]**
- G3. Produce a 3D model of the frame and fork. **[U]**
- G4. Produce a 1:1 PDF layout drawing. **[U]**
- G5. Model a frame as a general tube graph so cargo and other layouts are additions, not rewrites. **[U]**
- G6. Produce the same PDF and STL from a command line, without the app. **[P]** (makes outputs testable and serves later tools)

### Non-goals (first release)

- Fit-first input (stack/reach as inputs). First release takes builder dimensions only;
  stack and reach are derived and shown. Fit-first is a **firm** future feature, so the
  first release must not make it hard (section 8). **[U]**
- Mitre templates: use a separate mitre template generator, such as
  https://miter.sketchabike.com/ (source: https://github.com/sketchabike/miter-template);
  the README links to it. **[U]**
- Tiling or plotting the PDF: the user's job. **[U]**
- Cut list: later, may be a companion tool. **[U]**
- BikeCAD export: later, but a **firm** future requirement (jigs need it); a separate tool
  is acceptable. **[U]**
- Curved fork blades, bent stays: later. **[U]** / **[P]**
- Tube catalogue: later; tube sizes are typed. **[U]**
- Drawing wheels and tyres: never; axle positions only. **[U]**
- Cargo, recumbent and other layouts: later. **[U]**
- 3MF export, structural analysis, weight, rider fit, components. **[P]**
- Running in stock OpenSCAD. **[P]** The web version is section 6.7.

### Anti-goals (it has failed even if it "works")

- A drawing that is not exactly 1:1 when printed at 100 %.
- Numbers in the panel, the drawing and the 3D model that disagree with each other.
- Geometry logic that can only be run or tested inside PythonSCAD.
- Silent failure: an impossible frame or a failed write must be reported, never produce a
  quietly wrong or missing output. (Project rule.)

## 3. Constraints

- Runtime: PythonSCAD 1.2.2 or later (tested: Linux AppImage 1.2.2). Its bundled Python is
  3.12.3; the core and command line must run on Python 3.12, 3.13 and 3.14. **[P]**
- PythonSCAD has no plugin API; the tool is a Python package plus a design file. **[U]**
- Every desktop-app user trusts the design once ("Trust Design", or `--trust-python`). Documented, never bypassed.
  The web version (6.7) runs Python only through the engine's embedding API, which has no trust step.
- Verified facts about PythonSCAD 1.2.2 that constrain the build:
  - `__file__` is undefined when the app runs a design.
  - Command-line parameter sets (`-p`/`-P`/`-D`) do not reach `add_parameter` values in a Python design.
  - Driving Qt widgets from Qt callbacks inside the design crashes the app (GIL error).
    Design code may update its own panels during a run only.
  - The pip wheel runs headless and exports STL; it has no PDF export, and a failed export
    prints to stderr and raises nothing.
  - After a parameter change the app marked the design file as modified (`design.py*`).
- Verified facts about saving, paths and render modes in the 1.2.2 app:
  - `modelpath()` returns the design file's absolute path in F5 and F6. The working
    directory is wherever the app was started, not the design folder.
  - The design's folder is on `sys.path`, but last; the app's start folder comes before it.
    Edited modules are reloaded on the next run without a restart.
  - Every run starts the script twice. The first start ends inside the `add_parameter`
    calls and sees design defaults, not the selected set's values.
  - Panel values are never written into the design source. File > Save (Ctrl+S) writes them
    as the app's parameter sets to `<design>.json` beside the design, overwriting it without
    asking. "+" creates a named set in memory only; the next Save writes it. The first panel
    change on `<design default>` silently creates "New set 1".
  - The parameter-set file: `{"fileFormatVersion": "1", "parameterSets": {name: {param:
    value}}}`. Loading accepts strings, numbers and booleans; missing parameters take the
    default; unknown keys are ignored on load and **dropped on the next Save**. Saving writes
    every value as a string, floats with 17 significant digits.
  - The app restores open tabs, unsaved editor text and the selected set from its own
    session file at the next start.
  - The value a design receives from a float parameter is rounded to the decimals of its
    `step`; a float with no `step` is rounded to a whole number. `range` limits the spin box
    only: loaded values outside it reach the design unchanged. `max_length` truncates text
    silently.
  - Nothing visible to design code tells F5 from F6 (`rendervars()`, `$preview` via
    `scad()`, Qt actions and widgets all identical). `export()` from design code writes the
    file in F6 only; in F5 and auto-preview it silently does nothing (returns `None`, no
    error). The in-app STL is ASCII.
  - Design code cannot untick a panel checkbox: a change made during its run does not stick.
- No third-party Python dependencies in the core, because importing pip packages in the
  app's bundled Python is unverified. **[P]**
- Units: millimetres and degrees. **[P]**
- Licence: everything in the repository is open source under GPL-2.0-or-later: the core,
  the app layer, the command line, the web page, and the build and deployment files. These
  are the same terms as PythonSCAD and OpenSCAD, on which it is built. GPL is chosen over a
  permissive licence so that no licences are mixed and upstream's goals are honoured
  **[U]**. Third-party files keep their own licences: three.js is MIT, vendored with its
  licence in `web/vendor/three/`; the PythonSCAD engine that the web page serves is GPL,
  and the page's footer links its exact source (FR-33) **[U]**. Every source file written
  for this project starts with two lines, in that file type's comment form:
  `Copyright (C) 2026 Reagen Ward`, then `SPDX-License-Identifier: GPL-2.0-or-later`. This
  covers Python, JS, HTML, CSS, build and deployment files, and tests. Vendored third-party
  files keep their own notices **[U]**.

## 4. Approach

Chosen: **C, PythonSCAD with a pure-Python core**. **[U]**

| | Approach | Why not chosen |
|---|---|---|
| A | `.scad` library + stock Customizer | No live numbers, awkward general tube model, no real test framework; the PDF would need a companion anyway |
| B | A + companion web front end | Two front ends to build and test for one user |
| C | **PythonSCAD, pure-Python core** | Chosen: testable core, live numbers panel proven, PDF and later exports are plain Python |
| D | Fork BentSim | Recumbent-only single-tube frame, dormant since 2022, pinned to OpenSCAD 2021.01 |

### Architecture **[P]**

```
scadbike/                 pure Python, never imports pythonscad
  params     parameter definitions: name, label, unit, default, range, group (single source
             for the panel, the JSON file and the command line)
  model      tube graph: named nodes (3D points) and tubes (node pair, OD, wall)
  solve      builder dimensions -> solved tube graph, derived numbers, validation
  layouts    diamond, hellenic: which nodes and tubes exist and how they are placed
  drawing    side view, rear-triangle plan, true-length stay views -> 2D primitives
  pdf        dependency-free PDF writer for those primitives
  design_io  read/write a design as JSON
  cli        python -m scadbike design.json  -> PDF (+ STL if the pythonscad module is present)
scadbike_3d/              needs the pythonscad module (app or pip wheel)
  solids     solved tube graph -> PythonSCAD solids; STL export with checks
scadbike_app/             only inside the PythonSCAD app
  panel      add_parameter calls generated from params; numbers dock
frame.py                  the design file the user opens in PythonSCAD
```

## 5. Geometry definitions **[P]**

Every number below has exactly one meaning. Tests and the drawing use these definitions.
They are checked against BikeCAD's conventions when the BikeCAD format is examined (R4).

### 5.1 Coordinates

- Origin at the BB centre. x forward, z up, y to the rider's left. Frame mid-plane is y = 0.
- Angles are measured from horizontal, where horizontal is parallel to the line through
  both axle centres when both wheel radii are equal. With unequal radii, horizontal is the
  ground line; axle heights are the wheel radii.

### 5.2 Inputs (builder dimensions)

| Name | Meaning | Default |
|---|---|---|
| `seat_angle` | Seat tube centre line angle | 73.0° |
| `seat_tube_length` | BB centre to top of seat tube, along its centre line | 540 |
| `seat_tube_extension` | Top of seat tube above the seat tube/top tube centre-line intersection | 20 |
| `top_tube_length` | Actual centre-to-centre: seat tube/top tube intersection to top tube/head tube intersection | 550 |
| `head_angle` | Steering axis angle | 72.0° |
| `head_tube_length` | Head tube top face to bottom face, along the axis | 140 |
| `top_tube_head_offset` | Head tube top face to top tube/head tube intersection, along the axis | 20 |
| `down_tube_head_offset` | Head tube bottom face to down tube/head tube intersection, along the axis | 30 |
| `bb_drop` | Rear axle centre height minus BB centre height | 70 |
| `chainstay_length` | BB centre to rear axle centre, straight line | 420 |
| `fork_length` | Front axle centre to crown race seat, straight line | 370 |
| `fork_rake` | Perpendicular distance from front axle centre to the steering axis | 45 |
| `lower_stack` | Crown race seat to head tube bottom face, along the axis | 12 |
| `rear_wheel_radius`, `front_wheel_radius` | Outside radius of wheel plus tyre; used for BB height and trail only | 340, 340 |
| `layout` | `diamond` or `hellenic` | diamond |
| `seat_stay_offset` (diamond) | Seat stay/seat tube intersection below the seat tube/top tube intersection, along the seat tube | 25 |
| `hellenic_offset` (Hellenic) | Seat stay/top tube intersection forward of the seat tube/top tube intersection, along the top tube | 120 |

Tube sizes, typed per tube **[U]**: outside diameter and optional wall for top tube, down
tube, seat tube, chainstays, seat stays, fork blades, steerer; head tube OD and wall;
BB shell OD and width. Defaults: common steel sizes **[B]**.

Rear-triangle and fork inputs **[P]**: rear O.L.D. (default 135), front O.L.D. (100) — the
spacing between the dropout plates' inner faces (FR-11);
chainstay inset at the BB shell face (FR-5; the centre spacing at the BB is derived from
it, 5.4), chainstay centre spacing at the dropout, seat
stay centre spacing at the dropout, seat stay centre spacing at the top junction, fork
blade centre spacing at the crown, steerer length above the head tube, dropout plate
thickness. Defaults **[B]**.

Defaults and ranges of the tube and rear-triangle inputs (implemented in
`scadbike/params.py`, the single source). Lengths in mm. A wall of 0 means a solid tube.
Other lengths in the table above: range 1-2000, except `bb_drop` 0-200; `fork_rake`,
`lower_stack`, `seat_tube_extension`, `top_tube_head_offset`, `down_tube_head_offset`,
`seat_stay_offset`, `hellenic_offset` 0-300; wheel radii 100-500. Angles 45-89.
Every number input in this section, lengths and angles alike, has step 0.01 (FR-15b).

| Input | Default | Range |
|---|---|---|
| `top_tube_od` / `_wall` | 28.6 / 0.8 | OD 10-60, wall 0-5 |
| `down_tube_od` / `_wall` | 31.8 / 0.9 | same |
| `seat_tube_od` / `_wall` | 28.6 / 0.9 | same |
| `chainstay_od` / `_wall` | 22.2 / 0.8 | same |
| `seat_stay_od` / `_wall` | 16.0 / 0.8 | same |
| `fork_blade_od` / `_wall` | 25.4 / 0.9 | same |
| `steerer_od` / `_wall` | 28.6 / 2.0 | same |
| `head_tube_od` / `_wall` | 36.0 / 1.0 | same |
| `bb_shell_od`, `bb_shell_width` | 38.0, 68.0 | 20-60, 60-120 |
| `rear_old`, `front_old` | 135, 100 | 90-200 |
| `cs_inset_bb` | 0.5 (positive: inside the shell face; negative: overhang, FR-5) | −20 to 30 |
| `cs_spacing_dropout`, `ss_spacing_dropout` | 141, 141 (= rear O.L.D. + plate thickness: stay ends on the plate mid-plane, FR-11) | 60-200 |
| `ss_spacing_top` | 28.6 (= seat tube OD: each stay's centre line lands on the receiving tube's surface; FR-5) | 10-150 |
| `fork_blade_spacing_crown` | 70 | 30-150 |
| `steerer_length_above` | 30 | 0-300 |
| `dropout_thickness` | 6 | 2-20 |

### 5.3 Solving (side view) **[P]**

1. Rear axle R = (−√(chainstay_length² − bb_drop²), bb_drop).
2. Front axle height z_F = bb_drop + (front_wheel_radius − rear_wheel_radius).
3. Steering axis direction a = (−cos head_angle, sin head_angle) pointing up and back.
   The crown race seat C lies on the axis; the front axle lies `fork_rake` in front of the
   axis, perpendicular to it, and `fork_length` from C. Head tube bottom = C + lower_stack·a;
   head tube top = bottom + head_tube_length·a.
4. Seat tube/top tube intersection S lies on the seat tube line at
   (seat_tube_length − seat_tube_extension) from the BB.
5. The front end's x position is the one unknown. It is set so that the distance from S to
   the top tube/head tube intersection equals `top_tube_length` (one equation, one unknown;
   the root with the head tube in front of S).
6. If there is no real solution, or any tube has zero or negative length, the frame is invalid (FR-5).

Derived numbers and their definitions:

| Number | Definition |
|---|---|
| `stack`, `reach` | Vertical and horizontal distance from BB centre to head tube top centre |
| `effective_top_tube` | Horizontal distance from the seat tube line (at head-tube-top height) to the head tube top centre = reach + stack / tan(seat_angle) |
| `top_tube_slope` | Angle of the top tube centre line above horizontal, degrees (positive rising to the front) |
| `seat_tube_ctc` | BB centre to the seat tube/top tube intersection = seat_tube_length − seat_tube_extension |
| `down_tube_length` | BB centre to the down tube/head tube intersection |
| `front_center` | Straight-line distance BB centre to front axle centre |
| `wheelbase` | Horizontal distance between the axle centres |
| `trail` | Ground trail: (front_wheel_radius·cos(head_angle) − fork_rake) / sin(head_angle) |
| `bb_height` | rear_wheel_radius − bb_drop |
| `tube_length:<tube>` | Centre-line length of each tube between its end nodes (true 3D for stays and blades) |
| `cs_spacing_bb` | Chainstay centre spacing at the BB, derived from `cs_inset_bb` (5.4); shown as "Chainstay spacing at BB" in the numbers panel and the title block |

These definitions were checked by hand against the published charts in
`specs/reference-frames.md` (front centre, wheelbase, trail and effective top tube agree
within 1.5 mm on every frame).

### 5.4 Rear triangle and fork in 3D **[P]**

- Chainstays and seat stays are straight in the first release, one each side, mirrored
  about y = 0, running between their centre spacings. At the BB the spacing is derived:
  it is the spacing at which each chainstay's joint on the shell lies `cs_inset_bb` inside
  the shell face. The joint is the curve where the chainstay's outer surface leaves the
  shell's outer cylinder, and the inset is measured at its furthest point along the shell
  axis. Found numerically to 1e-6 mm. These are FR-5 problems, each naming the inputs
  involved **[P]**:
  - an inset that no spacing reaches, including one that would need the chainstays to
    touch each other at the BB;
  - chainstays too short for the inset to be defined;
  - a chainstay at least as wide as the BB shell, which has no defined joint on it.
- Diamond seat stays end on the seat tube at `seat_stay_offset`. Hellenic seat stays pass
  either side of the seat tube and end on the top tube at `hellenic_offset`.
- Fork blades are raked at the crown **[U]**: each blade is a straight line from the crown
  (at the crown race seat height, blade spacing apart) to its front dropout.

## 6. Functional requirements

IDs are stable; every test names the requirement it covers.

### 6.1 Inputs and validation

- FR-1. All inputs in 5.2 are editable in the parameter panel, grouped (Geometry, Front end,
  Rear triangle, Tubes, Layout) with units in the labels. Builder dimensions only. **[U]**
- FR-2. Layout is chosen in the panel: diamond or Hellenic. **[U]**
- FR-3. Wall thickness is optional per tube; given, the 3D tube is hollow. **[U]**
- FR-4. Wheel radii are inputs for BB height and trail only. **[U]** (no wheels drawn)
- FR-5. Invalid input is reported in the numbers panel and the console with the parameter
  names involved, and no PDF or STL is written. Invalid includes at least: non-positive
  lengths or diameters; wall ≥ OD/2; angles outside 45°–89°; no solution in 5.3 step 5;
  `bb_drop` ≥ `chainstay_length`; offsets that place an intersection outside its tube;
  Hellenic seat stays that cannot clear the seat tube: invalid **[U]** when the shortest 3D
  distance between a seat stay's centre line (`ss_top` to `ss_dropout`) and the seat tube's
  centre line (`bb` to `seat_tube_top`, extension included) is less than
  (`seat_tube_od` + `seat_stay_od`)/2, i.e. the tubes touch or cross where the stays pass
  the seat tube; reported against `ss_spacing_top`, `ss_spacing_dropout`,
  `hellenic_offset`, `seat_tube_od` and `seat_stay_od`; a chainstay inset the geometry
  cannot reach, or chainstays too short or too wide for a defined joint (5.4). **[P]**
  Also invalid **[U]**: the front axle's horizontal distance ahead of
  the BB centre is not greater than `front_wheel_radius` (the front wheel would hit the BB
  and down tube); reported against `top_tube_length` and the front-end inputs. This catches
  top tubes that only just reach the head tube and solve into a nonsense frame.
  Also invalid **[U]**: `top_tube_head_offset` + `down_tube_head_offset`
  ≥ `head_tube_length` (the top tube would join the head tube at or below the down tube);
  reported against all three. And **[U]**: a rear stay dropout end (centre spacing/2)
  outside its plate, i.e. not within [rear_old/2, rear_old/2 + dropout_thickness];
  reported against the stay spacing, `rear_old` and `dropout_thickness`.
  And **[U]**: seat stay tops that do not reach the tube they join (the seat tube on a
  diamond, the top tube on a Hellenic): invalid when `ss_spacing_top`/2 > (that tube's OD +
  `seat_stay_od`)/2 − 1 mm, so every stay overlaps its tube by at least 1 mm and the mitre
  (3D conventions) has something to cut; reported against `ss_spacing_top`, `seat_stay_od`
  and that tube's OD.
  Not invalid, but warned **[U]**: a chainstay that overhangs the BB shell. Some designs
  want the overhang, so the design still builds. This holds even when a chainstay's whole
  joint lies past the face and the stay does not touch the shell. Such a design is allowed
  with the same warning, not refused **[U]**.
  - The user sets it directly with a chainstay inset at the shell face, which replaces the
    centre spacing as an input: positive sits inside the face, negative overhangs it. The
    centre spacing at the BB becomes a derived number **[U]**.
  - The overhang is measured as the furthest point of the chainstay's joint on the shell,
    along the shell's axis, past the face plane **[P]**.
  - The warning names the overhang in mm and the inputs involved. It shows on the web page,
    in the app's numbers panel and in the PDF title block, but not on the command line
    **[U]**. The title block has one warning row today, the only warning rule there is. A
    change that adds a second rule must extend the block in the same change; until then
    a second warning is a loud error at PDF time, not overlapping text **[P]**.
  - In 3D an overhanging chainstay is shown as mitred, not trimmed: its end follows the
    shell's round past the face, as brazed **[U]**. A flush trim was ruled out (2026-12-02).
    Because the stays splay outward, they pass the face plane behind the joint even with
    no overhang. And at a real overhang a flush cut opens the stay's bore.
  - The default design sits just inside the faces, the equivalent of about 40 mm centre
    spacing with the other defaults **[U]**. The old default, 48 mm, overhung by 3.3 mm.
  - The default inset is 0.5 mm **[U]**.
  - The design file format moves to version 2 with the new input. A version-1 file is
    refused with the message naming the version. Nothing converts it, because no saved
    designs need keeping **[P]**.

### 6.2 Numbers panel

- FR-6. A read-only dock panel shows every derived number in 5.3, each labelled with its
  unit, updated on every re-run. **[U]** Stack and reach always shown. **[U]**
- FR-7. Created once, found and updated on later runs; no interactive widgets in it. **[P]**

### 6.3 3D model

- FR-8. Round tubes at outside diameter on the solved centre lines; hollow when wall is given. **[U]**
- FR-9. BB shell at its real width and OD; head tube at its real OD and length. **[U]**
- FR-10. Straight-blade fork, blades raked at the crown, with steerer and a simple crown. **[U]**
- FR-11. Simple plate dropouts at both axle positions at the set spacings. **[U]**
  Plate definition **[U]** (a builder expects O.L.D. to be the inside spacing): one plate per side at each axle, `dropout_thickness` thick along y, 40 mm along
  x and 30 mm along z, centred on the axle in x and z. The plates' INNER faces sit at
  y = ±O.L.D./2 (`rear_old` at the rear, `front_old` at the front), so the gap between the
  plates equals O.L.D.; each plate extends outward by `dropout_thickness`. Stays end on the
  plate mid-plane: the rear chainstay and seat stay dropout ends use their own spacing
  inputs and must land within the plate (FR-5); the fork blade dropout ends are at
  y = ±(front_old/2 + dropout_thickness/2). Page 3 (rear triangle) dimensions O.L.D. between the inner
  faces. Page 3 and the 3D model use the same plate constants from one module.
- 3D conventions **[P]**: tubes are cylinders on their centre lines. **[U]** Every tube end
  that joins another part is mitred to it: the tube is cut by that part's outer solid (a
  cylinder of the part's OD on its axis, long enough to clear the joint; the crown box for
  the fork blades). Seat tube, down tube and chainstays are cut by the BB shell; top tube
  and down tube by the head tube; the top tube's rear end by the seat tube; seat stay tops
  by the seat tube (diamond) or the top tube (Hellenic). The cut changes no centre line or
  derived number. Head tube, steerer and stay ends at the dropouts are not cut (stay ends
  lie on the plate, FR-5). Bores stay open, so a cut tube shows its bore at the joint and
  the receiving tube's wall is not breached. **[U]** Seat stay tops are capped: the stay's
  bore stops one wall thickness short of its top node, so the end that is not mitred into
  the receiving tube is closed by a flat cap (a solid stay has no bore to stop). The
  BB shell is solid (no wall input); the crown is a box 20 mm along the steering axis, 30 mm
  deep, as wide as `fork_blade_spacing_crown` + `fork_blade_od`, top face at the crown race.
- FR-12. STL written on full render (F6) in the app and by the command line, then checked:
  file exists, size > 0, valid STL header and triangle count (ASCII or binary). A failed
  check is an error. **[P]**
  - FR-12a. **[U]** In the app, design code detects F6 by exporting a
    tiny solid to a fresh, uniquely named temporary file in the design folder and checking
    that the file appeared (then deleting it). This relies on verified but undocumented
    behaviour: `export()` writes only during F6. All outputs (STL, PDF, design JSON per
    FR-15c) are written only when F6 is detected. Every export goes to a fresh temporary
    name and is checked before it replaces anything, because a stale file at the target
    would otherwise pass an "exists" check.
  - FR-12b. **Rejected alternative (FR-12a chosen instead); kept to document the choice.**
    A "Write outputs" checkbox in the panel. While ticked, every run writes the PDF and
    JSON, and the STL on F6 only. Known costs: the tick is saved in the set and reloads
    ticked; design code cannot untick it; with automatic preview on, every panel change
    writes. A "write once, then untick" checkbox cannot be built, because design code
    cannot untick a panel checkbox (section 3).

### 6.4 Design files and command line

- FR-13. A design is a JSON file: format version (2; other versions are refused, FR-5),
  `design_name` (text, FR-15c/FR-20),
  layout, every input in 5.2. Neutral
  key names from 5.2, not BikeCAD's, until the BikeCAD format is examined. **[P]**
- FR-14. `python -m scadbike design.json` writes the PDF next to the JSON, and the STL
  when the pythonscad module is importable. Exit code non-zero and a message on any error. **[P]**
- FR-15. Saving and reopening in the app, based on the verified app behaviour (section 3).
  Requirements: explicit save, never a silent overwrite by our code, and an exact
  round trip between app and JSON. **[U]** FR-15a–f, including the `to-app` command.
  - FR-15a. In-app save is the app's own parameter sets: File > Save writes `frame.json`
    beside `frame.py`; one set is one frame design, named with "+". Our code never writes
    `frame.json` while the app is in use and never edits `frame.py`. The README states that
    Save overwrites `frame.json` and that unsaved panel changes live only in the app.
  - FR-15b. Every number input is a float parameter with `step=0.01` (two decimals for mm
    and degrees; this step sets the precision the design receives), its 5.2 `range`, a
    `group` from FR-1 and a `description` with the unit. A parameter may carry a short
    hint (for `cs_inset_bb`: "positive: inside the shell face; negative: overhang"); the
    description adds it after the label and unit, and the web form shows it in the
    input's tooltip **[P]**. No float without `step`; no
    `max_length`. Ranges are enforced by FR-5 validation, because the app does not clamp
    loaded values. `layout` uses `options={"diamond": "Diamond", "hellenic": "Hellenic"}`.
    `design_name` is a text parameter. PythonSCAD's signature is `add_parameter(name,
    default, description=None, group=None, range=None, step=None, max_length=None,
    options=None)`; parameters with the same `group` share a collapsible panel section, and
    the panel label is the name with `_` shown as a space, with `description` below it.
    Calls: numbers `add_parameter("seat_angle", 73.0, range=[45, 89], step=0.01,
    group="Geometry", description=...)`; layout `add_parameter("layout", "diamond",
    options={"diamond": "Diamond", "hellenic": "Hellenic"}, group="Layout")` (a dict shows
    the labels and the design receives the key); text `add_parameter("design_name",
    "Untitled", group="Layout", description=...)`.
  - FR-15c. On F6 (FR-12a) with valid input, the design writes `<name>.scadbike.json`
    (FR-13 format, the exact values it received), `<name>.pdf` and `<name>.stl` in the
    design's folder, `os.path.dirname(modelpath())`, never the working directory. The
    `.scadbike.json` suffix means a design file can never be the app's `frame.json`.
    `<name>` is `design_name` with every character other than letters, digits, `-` and `_`
    replaced by `_`; a name that is empty or only `_` after this is invalid (FR-5). Every
    run prints one console line naming the mode it detected: "Preview: no files written"
    or "Render: wrote …" with every file, so a failed F6 detection is visible, not silent.
    Further mode lines **[P]**: "Render: invalid input, no files written" (F6 with
    invalid input, after the problem lines); a "Render: FAILED …" line naming what was written
    and what failed when a write fails; "Render detection failed: <folder> is not writable: …"
    when the probe cannot run (preview still shown, nothing written). Problem messages print
    as additional lines before the mode line.
    Build failures **[P]**: every output is built in memory before any file
    is written; if one cannot be built the line is "Render: <Design file|PDF|STL> not built
    (<ErrorType>: <message>), no files written". A probe export error other than OSError gives
    "Render detection failed: <ErrorType>: <message>".
    With invalid input, FR-5 applies: messages in the numbers panel and console, no files.
  - Number format in `<name>.scadbike.json`: JSON numbers rounded to two decimals (the
    precision of FR-15b). Two designs are equal when every value is equal after that
    rounding; text and choices compare as strings.
  - FR-15d. JSON to app: `python -m scadbike to-app design.scadbike.json frame.json` adds
    the design as a new parameter set named after `design_name`. It refuses, with a message
    and non-zero exit, if that set name already exists, if any value has more than two
    decimals or fails FR-5, if the design file has a key that is not a panel parameter
    (other than the format version, which it checks and does not copy), or if `frame.json`
    is not a parameter-set file (a missing `frame.json` is created as a new parameter-set
    file holding only this set, which is what FR-15e's "fresh frame.json" relies on **[P]**).
    It reports every problem in one run. It writes through a
    temporary file then replaces, and keeps every other set unchanged. It warns that the
    app must not have `frame.py` open, because the app's Save rewrites `frame.json` from
    memory and would drop the new set.
  - FR-15e. Round trip, tested end to end: JSON → `to-app` → open in the app, choose the
    set, F6 → the written JSON equals the input under the FR-15c comparison rule. And app → F6 JSON →
    `to-app` into a fresh `frame.json` → the same panel values.
  - FR-15f. `frame.py` puts its own folder first on `sys.path` before importing
    `scadbike`, writes no file before its last `add_parameter` call, and shows the
    Customizer dock during its run (the app hides it by default).
- FR-16. All outputs of one run are built in memory first; if any cannot be built (e.g. page
  too large, FR-21) nothing is written — the command line exits 1 when the design itself
  cannot be drawn (e.g. page too large) and 2 when the STL cannot be built or a write fails;
  the app prints the build-failure line (FR-15c), and the web page shows it as a problem
  with the design in plain words, as the command line words it, not as an internal error
  **[P]**. Both the command line and
  `to-app` refuse values with more than two decimals, judged from the JSON text (FR-15b).
  Outputs never silently overwrite: each write replaces the previous file of the
  same name only after the new one passes its checks. **[P]**

### 6.5 PDF layout drawing

- FR-17. One PDF file, three pages **[U]** (overview added 2026-12-02 from a builder's print the
  author supplied):
  - Page 1, overview, NOT 1:1: the side elevation of FR-18, with its dimensions and
    angles, scaled to fit one landscape A4 page (297 × 210 mm; it prints on Letter with the
    printer's fit-to-page, since it is not to scale anyway) **[P]**. Text is 3 mm tall and
    lines keep the FR-21 weights on the paper **[P]**. The page says "Overview - not to scale
    (1:N)", where N is the scale, rounded up to a whole number so the drawing fits **[P]**.
    It has the title block of FR-20, with a 100 mm scale bar drawn at the overview's scale and
    labelled "100 mm at 1:N" in place of the 1:1 ruler, and the heading in place of the print
    note, inside the title block **[P]**. Labels are laid out for the overview's own text size
    (3 × N mm in model units), not scaled up from the 1:1 layout; label gaps, dimension ticks
    and extension-line gaps grow in proportion to the text size so they read on paper, and the
    dimensions beside the tubes sit at least the tube radius plus the label's depth plus a
    clearance away (never closer than at 1:1), so labels stay clear of the tubes at any N; at
    3.5 mm text all of these equal the 1:1 values **[P]**. The page is always
    297 × 210 mm: a design name too long for its title block slot is shortened with "…" on
    this page only; the 1:1 pages show it in full **[P]**.
  - Pages 2 and 3: the side elevation (FR-18) and rear triangle (FR-19), each sized to fit its
    content at exactly 1:1. No tiling. **[U]**
- FR-18. Page 2, side elevation (1:1): tube centre lines, tube outlines at outside diameter,
  fork, axle position marks (no wheels), and dimensions and angles for: seat and head
  angles, seat tube length, top tube length, head tube length, chainstay length, BB drop,
  fork length and rake, stack, reach, wheelbase. **[U]** (list **[P]**)
  Drawing conventions **[P]**: side view maps model x→x, z→y; one chainstay, seat
  stay and fork blade are drawn in projection; the steering axis is drawn in segments
  (rake foot → crown race → head tube bottom, head tube top → steerer top) so it never
  overprints the head tube centre line; STA is measured at the BB and HTA at the rake foot
  point on the axis, both from the rear horizontal; dimensions are placed to clear tubes
  and each other. A dimension or extension line is broken where it would pass behind another
  label, leaving 1 mm clear around the label; tube outlines and centre lines are never broken.
  This holds on every page and on screen **[P]**.
  Dimension text **[U]** (from the builder drawings the author supplied, 2026-12-02): every
  linear dimension's text runs parallel to its dimension line, centred along it and just
  outside it, turned so it reads left to right or bottom to top (never upside down); a
  vertical dimension has vertical text. Angle labels stay horizontal beside their arcs.
  Placement **[P]**: the text sits on the side of the line its top faces ("above" the line as
  read), as on the sample drawings; a label longer than its dimension's span moves to the
  outer side (away from the part it measures), still centred; one already on the outer
  side stays. The chainstay dimension sits at least 40 mm below the stay, further when its
  label would otherwise cross the BB-drop extension line. Stacked parallel dimensions (the rear plan's spacings) are at
  least 20 mm apart, so their enlarged on-screen labels (FR-28) do not overlap.
  This applies to every page and to the on-screen drawings (FR-28).
  Label text **[U]**: a length is its value to 0.1 followed by "mm" with no space (e.g.
  "550.0mm"), with no name wherever the dimension's position says what it is: tube lengths
  (seat, top, head tube, chainstay, fork), the rear plan's spacings, the true-length stays,
  rake and BB drop. A short prefix only where a bare number would be ambiguous **[U]**:
  "Stack 549.9mm", "Reach 390.8mm", "WB 1008.1mm" and "O.L.D. 135.0mm". Angles are the value
  with "°" (e.g. "73.0°"). The title
  block lists the derived numbers; 3D stay and blade lengths are labelled "Chainstay tube,
  true 3D", "Seat stay tube, true 3D", "Fork blade tube, true 3D" so they cannot be
  confused with the mid-plane CS and Fork dimensions on the drawing.
- FR-19. Page 3, rear triangle (1:1): a top-down plan (stays, BB shell, dropouts, O.L.D., centre
  spacings) plus a true-length view of one chainstay and one seat stay, each in its own
  plane, with true length and angles dimensioned. **[U]**
- FR-20. Every 1:1 page (pages 2 and 3; the overview per FR-17) carries a 100 mm scale-check ruler, the note "Print at 100 % / actual
  size", and a title block: design name, date, layout, tool version, and the derived numbers. **[P]**
- FR-21. Page layout is deterministic **[P]**:
  - margin 15 mm on all sides; title block band 50 mm high along the bottom, full width; its frame is 45 mm high, leaving the band's top 5 mm empty so drawings never touch the frame **[P]**; the page widens if a narrow drawing would leave the title block too little room **[P]**;
  - page width and height = content bounding box + margins + title block, rounded up to whole mm;
  - maximum 5000 mm per side; larger is an error;
  - line weights: outlines 0.35 mm, centre lines 0.25 mm dash-dot, dimensions 0.18 mm;
  - text: Helvetica (a standard PDF font), 3.5 mm; encoded as WinAnsi (Windows-1252), so
    every character of that set prints (including "…", "–", "’", "€" and "°"); any other
    character prints as "?" **[P]**.
- FR-22. Scale accuracy: in the PDF's own coordinates, every drawn length equals its model
  length within 0.01 mm (1 mm = 72/25.4 pt). **[P]**
- FR-23. Written by our own dependency-free PDF writer; PythonSCAD's PDF export is not used. **[U]**

### 6.6 Documentation **[U]**

- FR-24. The README is a user guide that stands alone. It covers:
  - what the tool does and does not do (for mitre templates it links the generator named in
    section 2);
  - requirements;
  - installation;
  - basic use in the app and from the command line;
  - printing at 1:1;
  - a pointer to the parameters (5.2);
  - running the tests;
  - "Try it in the browser": how to build and serve the web version yourself (6.7);
  - limits and plans;
  - the licence.

  Every command it documents has been run.
- FR-25. The README shows what the tool produces:
  - app screenshots (`docs/img/`) of the default frame in both layouts, taken in the real app;
  - the example layout sheet: page images of the default diamond.

  Under `docs/example/` it links the example PDFs and the design files they were made
  from: the defaults, design names "Example diamond" and "Example Hellenic". They are
  regenerated whenever the drawing or the defaults change, and a test checks that each
  example design file loads and passes validation.

### 6.7 Web version

A page that runs the unchanged Python core in the browser, so a builder can try SCAD-Bike
from a link with nothing to install.

- FR-26. Purpose and engine **[U]** / **[P]**:
  - A builder enters the same dimensions as in the app, watches the drawing and the frame
    numbers as they type, and downloads the 1:1 PDF layout sheet, the STL or the design
    file. No Python is shown and no code is edited.
  - The page runs the unchanged core (`scadbike`, `scadbike_3d`) in the upstream PythonSCAD
    WebAssembly engine (CPython 3.14, Manifold backend) in a Web Worker, called only through
    the engine's embedding API. No trust or authorisation prompt ever appears.
  - Geometry, validation and drawing are not re-implemented in JavaScript.
  - The page never loads the engine, or anything else, from a third-party host at run time.
  - The only Python the page calls is a bridge package, `scadbike_web`, whose functions are
    plain Python and testable natively. Calls pass JSON in and out.
- FR-27. Inputs **[P]**: the form is generated from `scadbike.params.PARAMS` (one source). It
  has every input of the app's panel, in the same groups, with the same labels, units, ranges
  and 0.01 step, and shows two decimals. Each change triggers an update, debounced so typing
  does not stutter. Range and two-decimal faults are reported by the core's validation, with
  the app's messages; the page does not re-implement them.
- FR-28. Live drawing and numbers **[P]**:
  - Side and Rear tabs show the drawing, rendered to SVG (in mm) by `scadbike/drawing/svg.py`
    from the same `View` items the PDF writer renders, so the screen shows the same geometry,
    dimensions and labels as the PDF. Title blocks are left out. The views zoom and pan.
    On screen, lines keep the PDF's relative weights at a fixed screen width (4 px per mm of
    the PDF line width, dashes scaled alike), so they stay visible at any zoom; the SVG
    itself keeps the PDF's mm widths. **[P]**
  - On screen, every drawing label is shown at least 9 px tall, so the dimensions read at
    the whole-drawing view; once zoomed in far enough that the label's true size (3.5 mm,
    FR-21) is larger, it is shown at that size. Each label is scaled about its own anchor
    point. The PDF and the SVG text sizes are unchanged. **[U]**
    The on-screen views use a 25 mm margin around the drawing, so labels enlarged at Fit are
    not clipped; this holds for a drawing pane of a 1280 × 720 window or larger. In smaller
    windows labels may touch until zoomed in. The PDF margins are unchanged. **[P]**
  - The newest values always win: every request carries an increasing id, and a reply older
    than the last one applied for its kind, or one the worker marks superseded, is dropped,
    so a stale drawing, number list or file never replaces a newer one. **[P]**
  - The frame numbers are the labels and values of the app's numbers panel, in the same
    order, under the drawing.
  - While the input is invalid, the last valid drawing stays, greyed, and the problems show
    in red above the numbers, with the app's text.
- FR-29. 3D tab **[P]**: shows the solid STL (three.js, vendored at a pinned version, with
  orbit controls and a spinner while it renders). It is re-rendered shortly after typing
  stops, only while the 3D tab is open or an STL download is pending.
  - Before asking for any STL, the 3D tab checks that the browser provides WebGL 2. If not,
    the 3D pane shows one plain line, "The 3D view needs WebGL 2, which this browser does
    not provide. The drawings and downloads still work.", asks for no STL for the view,
    and remembers the result for the page's life. "Internal error" stays for STL
    tracebacks and unreadable STLs. **[P]**
  - A lost WebGL context is redrawn when the browser restores it. **[P]**
- FR-30. Downloads, Load and Save **[U]** / **[P]**:
  - Downloads are named by the FR-15c rule: `<safe_name(design_name)>.pdf`,
    `<safe_name(design_name)>.stl` and `<safe_name(design_name)>.scadbike.json`.
  - PDF is byte-identical to the app's for the same values and date. This holds because the
    PDF writer is deterministic (FR-23: no creation dates or IDs), so the same values and
    the same date string give the same bytes. The page passes the browser's local date as
    `YYYY-MM-DD`.
  - STL passes `check_stl` and is geometrically equal to the app's (volume within 0.5 mm³,
    bounding box within 0.001 mm); the triangulation may differ.
  - Save writes the design JSON, byte-identical to the command line's, because both use
    `design_io.to_json` (FR-13).
  - Load reads a design JSON written by Save, the command line or the app, with the checks of
    FR-15b and FR-16, including the two-decimal rule taken from the JSON text. On failure the
    problems are shown and the form is unchanged. Only design files load, not the app's
    parameter-set file.
  - Every download button is disabled while the input is invalid or the engine is not ready.
    Load JSON is enabled whenever the engine is ready, valid form or not.
  - Each download acts on the bridge's reply for the current values, not on the button's
    state: if the bridge returns problems, they are shown and nothing downloads. Files are
    saved as `application/octet-stream`, so no browser opens them in a viewer. While a file
    is being made its button shows busy, and a second click is ignored.
  - One STL is kept, with the update it was made for; the STL download reuses it only when
    that update is the current form's, otherwise a new STL is made first.
  - Messages about files **[P]**:
    - A refused load or download shows in its own red box above the frame's problems:
      "Could not load <file name>:" or "Could not make the PDF:" / "the STL:" / "the design
      file:", then one "- <problem>" line per problem.
    - A traceback, a malformed reply or a page error during a load or download shows in the
      "Internal error" box, with the cause under Details.
    - Neither changes the frame's state: validity, greying, buttons and the frame's own
      problems stay as they were. Both clear at the next load or download, and on any change
      to the form.
    - An update's internal error still greys the frame and disables the downloads until the
      next good update.
    - If the engine stops during a file request, the engine's "stopped unexpectedly" view
      with Retry is the message, and the button returns to idle.
  - Design warnings (FR-5) **[P]**:
    - The bridge's update reply carries `warnings` (message strings; empty without a frame).
    - The page shows them in an amber note under the drawing (`role="status"`), one
      `Warning: <message>` line each.
    - The drawings and downloads stay live.
    - The note clears on the next reply without warnings, and on an internal error.
    - A reply carrying both problems and warnings breaks the contract and shows as an
      internal error.
    - So does a failed update reply (`ok: false`) that is anything but exactly
      `{id, ok, error}`.
    - An input's tooltip shows its range, then its hint (FR-15b) on its own line.
- FR-31. Autosave **[P]**:
  - After every change the form's values are kept in the browser's `localStorage` under the
    key `scadbike.values`, valid or not. Nothing is sent to a server.
  - They are put back at page load, before the engine is ready, if their keys match the
    inputs and each value has the right type (number, text, or one of the choices). That is
    a format check, not validation: problems, if any, show once the engine is ready. Values
    that fail the format check are dropped, with a note, and the defaults are used.
  - Values typed while the engine loads are never replaced by the restore, because the
    restore happens at page load, before any typing is possible.
  - "Reset to defaults" is the one item of the top bar's "Menu ▾" (after "? Guide"). The menu
    closes on choosing the item, on a click outside it, and on Escape. Reset overwrites the
    stored values with the defaults; before the engine is ready, its update is sent once the
    engine is ready.
  - A restored number is shown to two decimals unless that would change its value, in which
    case it is shown in full, so the core still reports a value with more than two decimals.
  - Notes show one line each in a status strip under the top bar, hidden until they apply:
    - "Autosave is off in this browser": shown when any storage call throws, with the error
      as its tooltip; hidden again after a later successful write. The page writes once at
      every load, so a storage failure shows at load.
    - "Saved values were unreadable; defaults restored": shown at load when stored values fail
      the format check; hidden on Reset and after a design file loads.
  - If storage is unavailable or full, the page keeps working.
- FR-32. Engine pin and loading **[P]**:
  - The engine files are pinned by sha256 in `web/engine.lock.json`, together with the
    upstream URLs they come from. The build verifies each file against the lock; an
    unpinned engine is never used. The engine is never committed to the repository. The
    engine is served from the same origin as the page, so the page does no runtime
    verification.
  - The form is usable at once. The drawing pane shows a progress bar (bytes received of
    total) when the total is known, and is indeterminate otherwise, until the engine is ready.
  - If the engine fails to load, the pane says so plainly ("could not load"), with a Retry
    button; it never hangs. Failures are: a worker crash, an out-of-memory error, a non-2xx
    fetch of any engine or package file, a device that cannot run the engine, and a load
    that has not reached ready within a timeout (default 180 s).
  - A traceback from the bridge is shown as "Internal error" with a details toggle, never
    swallowed.
- FR-33. Guide, footer, layout and browsers **[U]** / **[P]**:
  - Breakpoints (viewport width in CSS px): desktop above 1000; narrow desktop above 700 up
    to 1000; phone 700 and below.
  - A "? Guide" button in the top bar opens and closes a guide panel ("Guide", with a close
    button). Its text lives in one HTML file (`guide.html`); until it loads the panel reads
    "Loading the guide…", and if it cannot load the panel says so, with the cause, in red.
    The guide opens with one line ("Six steps from the first input to a printed drawing.
    Lengths are in mm and angles in degrees.") and six numbered steps, each with a "Show me"
    button whose target is a CSS selector in the guide file:
    1. Layout and name: the Layout group.
    2. Geometry: the Geometry group.
    3. Front end: the Front end group.
    4. Rear triangle and Tubes: both groups.
    5. Check the numbers and drawing: the drawing pane and the numbers.
    6. Download and print the PDF: the PDF button. Page 1 is an overview, not to scale; print
       pages 2 and 3 at 100 % and check the 100 mm ruler.
  - "Show me" clears any earlier highlight, opens each target group, highlights every target
    for 3 s (an amber outline with a soft halo), scrolls the first into view and focuses it.
    On a narrow desktop or a phone it first closes the guide; on a desktop the guide stays
    open. One step is highlighted at a time. A target that is invalid or matches nothing
    leaves no highlight and shows "Internal error" with the cause (FR-30).
  - Opening the guide focuses it. Escape closes it when the focus is inside it (on a phone,
    where it is a dialog, Escape always closes it); an Escape that closes the open Menu
    closes only the menu. Closing by Escape or the close button returns the focus to
    "? Guide".
  - The footer shows "SCAD-Bike <version>"; "Engine: PythonSCAD <x.y.z>, Python <x.y.z>" once
    the engine is ready; and "engine files of <date>, sha256 <first 12 hex digits of the
    engine's .wasm>" (the full hash on hover), all from `version.json` except the running
    engine's versions. It links, each in a new tab, the repository ("Source"), the licence
    ("Licence: GPL-2.0-or-later"), the PythonSCAD source of the exact engine served, at its
    release tag ("PythonSCAD source (GPL-2.0)", from `version.json`) and the mitre-template
    generator of section 2 ("Mitre templates"). If
    `version.json` is missing or incomplete the footer says "The versions could not load:"
    with the cause, in red.
  - Desktop layout: the top bar (Load JSON, Save JSON, PDF, STL, "? Guide", "Menu ▾"), the
    notes strip when it has a note, inputs on the left in collapsible groups, the drawing
    pane (tabs, drawing, problems, numbers) on the right, the footer below. The open guide is
    a column at the far right and the drawing pane narrows for it.
  - Narrow desktop: as desktop, but the open guide lies over the right of the drawing pane
    at its full height, so the drawing keeps its width.
  - Phone: one column with no sideways scrolling, in the order top bar, notes, drawing pane
    (drawing, problems, numbers), form, footer. The open guide fills the screen as a modal
    dialog, and Tab stays inside it.
  - Chromium and Firefox on desktop are supported and tested. Phones are best effort; if the
    engine cannot run on a device, the page says so. A WebKit smoke test runs where WebKit
    can run and is skipped, with the reason, where it cannot.
- FR-34. Build and self-hosting **[P]**:
  - The engine is an upstream PythonSCAD release: `web/engine.lock.json` records its release
    tag and commit (v1.2.2, b83ea38696778eac4768783e3f97bf143df3a03a), the URL and sha256 of
    that release's published WebAssembly zip, and the sha256 of each of the three engine
    files (`pythonscad.js`, `pythonscad.wasm`, `pythonscad.data`) inside it **[P]**.
  - `tools/build_web.py` takes the engine files from a local folder named by an environment
    variable (`SCADBIKE_ENGINE_DIR`), or downloads the release zip, verifies it, and takes
    the three files from it. It verifies each file's sha256 against the lock and, on any
    mismatch, refuses and writes nothing. `version.json` carries the tag and commit.
  - It writes `dist/web/` (git-ignored), which holds: the page's HTML, JS and CSS; the
    vendored three.js; `params.json`; `version.json`; the package manifest and copies of the
    `.py` files of `scadbike`, `scadbike_3d` and `scadbike_web`; the verified engine files;
    and `.gz` siblings of the large files, every output file of 100 KB or more (`.br` too when
    available).
  - The page is a static site served by any HTTPS static server with the right MIME types
    (including `application/wasm`) and pre-compressed files; a generic container is provided
    (`deploy/`). The container runs as a non-root user. Host-specific deployment files are
    not part of the repository.
  - Caching: every file, the engine included, is served `Cache-Control: no-cache`, so a
    browser revalidates on each visit (a small "not modified" reply unless the file
    changed) and a rebuild or a new engine shows at once **[U]**.

## 7. Testing **[U]** (method agreed) / **[P]** (detail)

- **Temporary files** **[U]**: tests write their temporary files under the repository's
  git-ignored `tmp/` (pytest's `--basetemp=tmp/pytest`, run from the repository root),
  never under the system's `/tmp`.
- **Reference frames** **[U]**: published manufacturer geometry charts that give both
  builder numbers and stack/reach, plus hand-worked examples for a diamond and a Hellenic
  frame (no published Hellenic chart is available). Stored with their sources in
  `specs/reference-frames.md`.
- **Core**: pytest on Python 3.12, 3.13 and 3.14. Solved numbers match the reference frames within
  their published precision. Every FR-5 invalid case has a test.
- **Web** **[P]**: end-to-end tests in real browsers against the built page.
  - Chromium and Firefox on desktop are required; WebKit and phone viewports are best effort.
  - The tests type real keys in the built page.
  - Any browser dialog fails a test (there must be no trust prompt).
  - Downloads are compared with the desktop outputs: the PDF and JSON byte for byte; the STL
    by `check_stl` plus a volume within 0.5 mm³ and a bounding box matching the native STL
    to 0.001 mm, because the triangulation may differ.
  - The engine-failure path (FR-32) is exercised.
  - The same suite can run against a deployed copy.
- **PDF**: parse the file: page sizes per FR-21, ruler length per FR-22, required dimension
  labels present. Render to PNG and inspect visually, zooming on dimensions and the title block.
- **STL**: header and triangle checks; bounding box matches the solved frame.
- **Command line**: end-to-end runs on the reference designs, including invalid ones.
- **App, end to end** **[U]** (more than smoke tests): the real PythonSCAD AppImage on a
  virtual display, driven by real keyboard and mouse events. Every panel parameter is
  changed at least once through the panel and the numbers panel checked against the core;
  both layouts; F6 render writes both outputs, which are then checked as above; an invalid
  input shows its message and writes nothing. Screenshots checked. This replaces Playwright,
  which does not apply to a Qt desktop app.
  How the tests read the app **[P]**: with `SCADBIKE_TEST_LOG=1` only, the numbers
  dock also writes `scadbike-numbers.log` (JSON) in the design folder: the dock text, a dock
  and widget census, and each Customizer field's screen rectangle and shown text. It is
  never written otherwise (unit-tested). The console is read as a person copies it (click,
  Ctrl+A, Ctrl+C, X clipboard). File > Save is pressed as Ctrl+S, Quit as Ctrl+Q.

## 8. Later phases (recorded, not in first release)

1. BikeCAD export (firm requirement, separate tool acceptable). **[U]**
2. Cut list (may be a companion). **[U]**
3. Curved fork blades. **[U]**
4. Cargo and other layouts. **[U]**
5. Tube catalogue. **[U]**
6. Fit-first input mode: a **firm** future feature. **[U]** Known design points for it:
   - In fit mode head tube length (or fork length) is derived, not input, because stack
     plus the front-end inputs would otherwise over-constrain the frame (builder check).
   - Carrying a frame across when switching modes cannot write into the parameter panel
     (driving Qt widgets from Qt callbacks crashes the app, section 3); it needs another
     route, such as the saved design file.
   - Preparation in the first release **[P]**: the solver is one function from a complete
     set of named inputs to the solved tube graph, and the derived numbers already include
     every fit-mode input, so a fit-mode solver is an addition beside it.
7. Bent stays, front view. **[P]**

## 9. Risks

- R1. PythonSCAD is a smaller fork; a breaking change could strand the app layer.
  Mitigation: pure core, command line, pinned minimum version.
- R2. Saving and output paths inside the app are verified (section 3), but F6 detection
  (FR-12a) relies on undocumented `export()` behaviour that a PythonSCAD release could
  change. Mitigation: an app end-to-end test that fails if F5 writes outputs or F6 does not.
- R3. Windows and macOS untested.
- R4. BikeCAD conventions not yet examined; 5.2 definitions may need adjusting, and the
  BikeCAD tool will need a mapping.
- R5. App end-to-end tests driven by real events may be slow or flaky; keep the core and
  command line carrying most of the proof.
