# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Command line (FR-14, FR-15d, FR-16).

    python -m scadbike DESIGN.json [--no-stl]
        Write DESIGN.pdf (and DESIGN.stl when the pythonscad module is importable)
        beside the design. The base name is the file name minus ".scadbike.json", else
        minus ".json".

    python -m scadbike to-app DESIGN.scadbike.json FRAME.json
        Add the design to the app's parameter-set file as a new set named after
        design_name (FR-15d).

Exit codes: 0 success; 1 invalid design (incl. a PDF that cannot be built, e.g. a page
over 5000 mm), refused to-app or wrong usage (each problem on stderr as "- message";
nothing written); 2 write failure (incl. an STL that cannot be built; then nothing is
written either).
"""

import argparse
import datetime
import importlib.util
import json
import sys
from pathlib import Path

from scadbike.design_io import DesignError, decimal_problems, from_json
from scadbike.drawing.sheet import make_pdf
from scadbike.outputs import BuildError, OutputError, build_output, check_pdf, write_checked
from scadbike.validate import check

OK, INVALID, WRITE_FAILED = 0, 1, 2

STL_SKIPPED = "STL skipped: pythonscad module not available"
APP_OPEN_WARNING = ("Warning: the app must not have frame.py open. Its File > Save "
                    "rewrites frame.json from memory and would drop the new set.")
APP_FILE_VERSION = "1"  # fileFormatVersion PythonSCAD 1.2.2 writes


class Refused(Exception):
    """The command cannot go ahead; `problems` lists every reason."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"- {message}", file=sys.stderr)
        raise SystemExit(INVALID)


# --- shared ---------------------------------------------------------------------------

def design_from_text(text: str):
    """(frame, values, problems) for a design's JSON text, every problem found in one
    pass: structure and types (design_io), then FR-5 validation in the app's wording
    (scadbike.validate) when the structure is sound, and the two-decimal rule (FR-15b)
    judged from the text. frame and values are None unless there is no problem."""
    decimals = decimal_problems(text)
    try:
        values = from_json(text)
    except DesignError as err:
        return None, None, err.problems + decimals
    frame, fr5 = check(values)
    problems = [p.message for p in fr5] + decimals
    return (None, None, problems) if problems else (frame, values, [])


def read_design(path: Path):
    """(frame, values, problems) for a design file: its text through design_from_text."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        return None, None, [f"{path}: cannot read ({err})"]
    return design_from_text(text)


def output_base(design: Path) -> Path:
    """Outputs sit beside the design, named after its file (FR-14)."""
    name = design.name
    for suffix in (".scadbike.json", ".json"):
        if name.endswith(suffix) and len(name) > len(suffix):
            return design.with_name(name[: -len(suffix)])
    return design


# --- DESIGN.json -> PDF, STL ----------------------------------------------------------

def _stl_bytes(frame, values, folder: Path) -> bytes:
    """Lazy import: scadbike stays importable without pythonscad (PRD 3)."""
    from scadbike_3d.solids import stl_bytes
    return stl_bytes(frame, values, folder)


def build(design: Path, stl: bool) -> int:
    """Build the PDF (and STL) in memory, then write each through write_checked, so a
    build failure writes nothing (FR-16). A PDF that cannot be built (e.g. a page over
    FR-21's limit) is a problem with the design, exit 1; an STL that cannot be built
    (render or import failure) is a write failure, exit 2."""
    frame, values, problems = read_design(design)
    if problems:
        raise Refused(problems)
    base = output_base(design)
    pdf = base.with_name(base.name + ".pdf")
    today = datetime.date.today().isoformat()
    try:
        pdf_data = build_output("PDF", lambda: make_pdf(frame, values, today))
    except BuildError as err:
        raise Refused([str(err)]) from None
    skipped = stl and importlib.util.find_spec("pythonscad") is None
    stl_path, stl_data = base.with_name(base.name + ".stl"), None
    if stl and not skipped:
        try:
            stl_data = build_output("STL", lambda: _stl_bytes(frame, values, base.parent))
        except BuildError as err:
            raise OutputError(f"{stl_path}: {err}") from None

    write_checked(pdf, pdf_data, lambda p: check_pdf(p, 3))
    print(f"wrote {pdf}")
    if skipped:
        print(STL_SKIPPED)
    if stl_data is not None:
        from scadbike_3d.stl import check_stl  # lazy, as _stl_bytes (PRD 3)
        write_checked(stl_path, stl_data, check_stl)
        print(f"wrote {stl_path}")
    return OK


# --- to-app (FR-15d) ------------------------------------------------------------------

def app_value(x) -> str:
    """A panel value as the app saves it: text as is, floats with 17 significant digits
    (as PythonSCAD 1.2.2 saves them)."""
    return x if isinstance(x, str) else f"{float(x):.17g}"


def new_app_file() -> dict:
    """An empty parameter-set file, as the app writes it (fileFormatVersion "1")."""
    return {"fileFormatVersion": APP_FILE_VERSION, "parameterSets": {}}


def _read_app_file(path: Path) -> dict | None:
    """The parameter-set file; None if it does not exist (to-app then creates it,
    FR-15e); Refused if it exists and is not one."""
    def refuse(why):
        return Refused([f"{path.name} is not a parameter-set file: {why}"])
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as err:
        raise refuse(f"cannot read ({err})") from None
    except ValueError as err:
        raise refuse(f"not valid JSON ({err})") from None
    if not isinstance(doc, dict):
        raise refuse("expected a JSON object")
    if doc.get("fileFormatVersion") != APP_FILE_VERSION:
        raise refuse(f"fileFormatVersion is {doc.get('fileFormatVersion')!r}, "
                     f"expected {APP_FILE_VERSION!r}")
    sets = doc.get("parameterSets")
    if not isinstance(sets, dict) or not all(isinstance(s, dict) for s in sets.values()):
        raise refuse("parameterSets must map set names to objects")
    return doc


def _app_text(doc: dict) -> str:
    """The layout the app writes: 4-space indent, raw UTF-8, final newline."""
    return json.dumps(doc, indent=4, ensure_ascii=False) + "\n"


def to_app(design: Path, app_file: Path) -> int:
    _, values, problems = read_design(design)
    try:
        doc = _read_app_file(app_file)
    except Refused as err:
        doc, problems = None, problems + err.problems
    else:
        doc = new_app_file() if doc is None else doc
    if values is not None and doc is not None and values["design_name"] in doc["parameterSets"]:
        problems.append(f"design_name: a set named {values['design_name']!r} already "
                        f"exists in {app_file.name}")
    if problems:
        raise Refused(problems)

    name = values["design_name"]
    new_set = {key: app_value(values[key]) for key in sorted(values)}
    doc["parameterSets"][name] = new_set

    def written_back(tmp: Path) -> None:
        try:
            back = _read_app_file(tmp)
        except Refused as err:  # our own output is wrong: a write failure, not invalid
            raise OutputError(f"{tmp}: {'; '.join(err.problems)}") from None
        if back is None or back["parameterSets"].get(name) != new_set:
            raise OutputError(f"{tmp}: the new set did not read back")

    write_checked(app_file, _app_text(doc).encode("utf-8"), written_back)
    print(f"added set {name!r} to {app_file}")
    print(APP_OPEN_WARNING)
    return OK


# --- entry point ----------------------------------------------------------------------

def _parse(argv: list[str]) -> argparse.Namespace:
    if argv[:1] == ["to-app"]:
        parser = _Parser(prog="python -m scadbike to-app",
                         description="Add a design to the app's parameter-set file.")
        parser.add_argument("design", type=Path)
        parser.add_argument("app_file", type=Path, metavar="FRAME.json")
        args = parser.parse_args(argv[1:])
        args.command = "to-app"
    else:
        parser = _Parser(prog="python -m scadbike",
                         description="Write the PDF and STL for a design file.",
                         epilog="Also: python -m scadbike to-app DESIGN FRAME.json")
        parser.add_argument("design", type=Path)
        parser.add_argument("--no-stl", action="store_true", help="do not write the STL")
        args = parser.parse_args(argv)
        args.command = "build"
    return args


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exit_:  # usage error (1) or --help (0): return, never exit
        return exit_.code if isinstance(exit_.code, int) else INVALID
    try:
        if args.command == "to-app":
            return to_app(args.design, args.app_file)
        return build(args.design, stl=not args.no_stl)
    except Refused as err:
        for problem in err.problems:
            print(f"- {problem}", file=sys.stderr)
        return INVALID
    except (OSError, OutputError) as err:
        print(f"Write failed: {err}", file=sys.stderr)
        return WRITE_FAILED
