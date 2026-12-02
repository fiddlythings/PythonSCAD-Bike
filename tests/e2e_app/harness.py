# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Drive the real PythonSCAD app like a person (PRD 7 "App, end to end").

`AppSession` starts Xvfb on a free display and the PythonSCAD AppImage
($SCADBIKE_PYTHONSCAD_APPIMAGE) with `--trust-python frame.py` in a copy of the repo,
with HOME and XDG_CONFIG_HOME in a fresh folder. Input is real X events (XTEST key
presses, clicks and wheel turns), so the app sees what it would see from a person.

What the app shows is read from the test log the dock writes when SCADBIKE_TEST_LOG=1
(scadbike_app/dock.py): the "Frame numbers" text, a widget census, and each Customizer
field's screen rectangle and shown text. The console is read the way a person copies it:
click in it, Ctrl+A, Ctrl+C, then read the X clipboard.

Rules kept here: only the documented `--trust-python` flag; never the "Trust Design"
button; no .pythonscadrc; nothing is driven from inside the design.
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from Xlib import X, display
from Xlib.error import ConnectionClosedError
from Xlib.ext import xtest

APPIMAGE_ENV = "SCADBIKE_PYTHONSCAD_APPIMAGE"
REPO = Path(__file__).resolve().parents[2]
SOURCES = ("frame.py", "scadbike", "scadbike_3d", "scadbike_app")
LOG_NAME = "scadbike-numbers.log"  # scadbike_app.dock.TEST_LOG_NAME
SCREEN = (1600, 1000)
SETTLE = 0.8  # s without a newer run before a run's log is taken as final
WHEEL_PIXELS = 60  # one wheel notch: 3 lines x 20 px (QScrollArea single step, logged)
KEY_PAUSE = 0.05


def copy_design(folder: Path) -> Path:
    """A fresh copy of frame.py and its packages in `folder` (created)."""
    folder.mkdir(parents=True)
    for name in SOURCES:
        source = REPO / name
        if source.is_dir():
            shutil.copytree(source, folder / name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(source, folder / name)
    return folder


def label(name: str) -> str:
    """The Customizer shows a parameter's name with "_" as a space."""
    return name.replace("_", " ")


WARNING = "Warning: "  # starts each design warning line of the dock (FR-5)


def split_dock(text: str) -> tuple[list[str], list[str]]:
    """The numbers dock's lines: its numbers (or problems), then its design warning lines
    (FR-5), which come last."""
    lines = text.splitlines()
    first = next((i for i, line in enumerate(lines) if line.startswith(WARNING)), len(lines))
    warnings = lines[first:]
    assert all(line.startswith(WARNING) for line in warnings), f"not last: {text!r}"
    return lines[:first], warnings


def parse_numbers(text: str) -> dict[str, float]:
    """"<label> (<unit>): <value>" lines of the numbers dock -> {"<label> (<unit>)": value}.
    The warning lines after them are not numbers: see warning_lines."""
    out = {}
    for line in split_dock(text)[0]:
        key, _, value = line.rpartition(": ")
        out[key] = float(value)
    return out


def warning_lines(text: str) -> list[str]:
    """The numbers dock's design warning lines (FR-5)."""
    return split_dock(text)[1]


class AppError(AssertionError):
    """The app did not do what a step waited for."""


class ClipboardMissed(AppError):
    """No clipboard text this time (empty or no reply); worth trying again."""


class AppSession:
    """Context manager: Xvfb + the app on `folder/frame.py`; real input; log reading."""

    def __init__(self, folder: Path, shots: Path, home: Path | None = None):
        appimage = os.environ.get(APPIMAGE_ENV)
        if not appimage or not os.access(appimage, os.X_OK):
            raise AppError(f"{APPIMAGE_ENV} must name the PythonSCAD AppImage (got {appimage!r})")
        self.appimage = appimage
        self.folder = Path(folder)
        self.shots = Path(shots)
        self.home = Path(home) if home else self.folder.parent / (self.folder.name + "-home")
        self.log = self.folder / LOG_NAME
        self.xvfb = self.app = self.d = None
        self.shot_count = 0

    # --- start and stop ---------------------------------------------------------------

    def __enter__(self):
        try:
            self._start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def _start(self):
        self.shots.mkdir(parents=True, exist_ok=True)
        if self.home.exists():
            shutil.rmtree(self.home)
        (self.home / ".config").mkdir(parents=True)
        self.log.unlink(missing_ok=True)
        read, write = os.pipe()
        self.xvfb = subprocess.Popen(
            ["Xvfb", "-displayfd", str(write), "-screen", "0", f"{SCREEN[0]}x{SCREEN[1]}x24",
             "-nolisten", "tcp"], pass_fds=(write,), stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
        os.close(write)
        with os.fdopen(read) as pipe:
            number = pipe.readline().strip()
        if not number:
            raise AppError("Xvfb did not report a display number")
        self.display = f":{number}"
        self.d = display.Display(self.display)
        env = dict(os.environ, DISPLAY=self.display, HOME=str(self.home),
                   XDG_CONFIG_HOME=str(self.home / ".config"), SCADBIKE_TEST_LOG="1")
        # Kept open for the app's lifetime; closed in close().
        self.app_output = open(self.folder.parent / (self.folder.name + "-app.log"), "wb")  # noqa: SIM115
        self.app = subprocess.Popen([self.appimage, "--trust-python", "frame.py"],
                                    cwd=self.folder, env=env, stdout=self.app_output,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        self.window = self._wait_main_window(timeout=60)
        self.focus_main()
        # The app loads the design but does not run it until asked: F5, as a person would.
        for _ in range(3):
            stamp = 0
            self.key("F5")
            try:
                return self.wait_run(after=stamp, timeout=30)
            except AppError:
                continue
        raise AppError("the design never ran after F5")

    def _wait_main_window(self, timeout: float):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_alive()
            windows = self._viewable()
            if windows:
                big = max(windows, key=lambda w: w.get_geometry().width)
                if big.get_geometry().width > 800:
                    time.sleep(1.0)  # let Qt finish its first layout
                    return big
            time.sleep(0.2)
        raise AppError("the app's main window did not appear")

    def _viewable(self):
        root = self.d.screen().root
        return [w for w in root.query_tree().children
                if w.get_attributes().map_state == X.IsViewable]

    def _check_alive(self):
        if self.app is not None and self.app.poll() is not None:
            raise AppError(f"the app exited with code {self.app.returncode}")

    def quit(self, timeout: float = 30):
        """File > Quit (Ctrl+Q) and wait for the app to exit by itself."""
        self.combo("Control_L+q")
        try:
            self.app.wait(timeout)
        except subprocess.TimeoutExpired:
            self.screenshot("quit-timeout")
            raise AppError("the app did not quit on Ctrl+Q") from None
        # self.app is kept: close() still kills whatever is left in its process group.

    def close(self):
        """Always stop the app's process group and Xvfb, whatever state they are in: each
        step runs even if an earlier one raises."""
        try:
            _stop(self.app)
        finally:
            self.app = None
            try:
                if self.d is not None:
                    with contextlib.suppress(ConnectionClosedError, OSError):  # server gone
                        self.d.close()
                    self.d = None
            finally:
                try:
                    _stop(self.xvfb)
                finally:
                    self.xvfb = None
                    if getattr(self, "app_output", None):
                        self.app_output.close()

    # --- input --------------------------------------------------------------------------

    def focus_main(self):
        self.window.set_input_focus(X.RevertToParent, X.CurrentTime)
        self.d.sync()

    def _keycode(self, keysym: int) -> tuple[int, bool]:
        code = self.d.keysym_to_keycode(keysym)
        if not code:
            raise AppError(f"no key for keysym {keysym:#x}")
        return code, self.d.keycode_to_keysym(code, 0) != keysym

    def _press(self, codes: list[int]):
        for code in codes:
            xtest.fake_input(self.d, X.KeyPress, code)
        for code in reversed(codes):
            xtest.fake_input(self.d, X.KeyRelease, code)
        self.d.sync()
        time.sleep(KEY_PAUSE)

    def key(self, name: str):
        """One key by X keysym name, e.g. "F5", "Return", "Down"."""
        from Xlib import XK
        keysym = XK.string_to_keysym(name)
        if not keysym:
            raise AppError(f"unknown key name {name!r}")
        self._check_alive()
        self._press([self._keycode(keysym)[0]])

    def combo(self, keys: str):
        """Keys held together, e.g. "Control_L+s"."""
        from Xlib import XK
        self._check_alive()
        self._press([self._keycode(XK.string_to_keysym(k))[0] for k in keys.split("+")])

    def type_text(self, text: str):
        """Type printable ASCII as key presses (Shift where the character needs it)."""
        shift = self._keycode(0xFFE1)[0]  # Shift_L
        self._check_alive()
        for ch in text:
            if not (" " <= ch <= "~"):
                raise AppError(f"cannot type {ch!r}")
            code, shifted = self._keycode(ord(ch))  # Latin-1 keysyms equal code points
            self._press([shift, code] if shifted else [code])

    def move(self, x: int, y: int):
        xtest.fake_input(self.d, X.MotionNotify, x=int(x), y=int(y))
        self.d.sync()
        time.sleep(0.05)

    def click(self, x: int, y: int):
        self._check_alive()
        self.move(x, y)
        xtest.fake_input(self.d, X.ButtonPress, 1)
        xtest.fake_input(self.d, X.ButtonRelease, 1)
        self.d.sync()
        time.sleep(0.2)

    def wheel(self, x: int, y: int, notches: int):
        """Turn the mouse wheel over (x, y): positive scrolls down."""
        self._check_alive()
        self.move(x, y)
        button = 5 if notches > 0 else 4
        for _ in range(abs(notches)):
            xtest.fake_input(self.d, X.ButtonPress, button)
            xtest.fake_input(self.d, X.ButtonRelease, button)
            self.d.sync()
            time.sleep(0.03)

    def screenshot(self, name: str) -> Path:
        self.shot_count += 1
        path = self.shots / f"{self.shot_count:02d}-{name}.png"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-video_size",
                        f"{SCREEN[0]}x{SCREEN[1]}", "-i", self.display, "-frames:v", "1",
                        str(path)], check=True, timeout=30)
        return path

    # --- reading what the app shows -----------------------------------------------------

    def census(self) -> dict | None:
        """The newest test log, or None before the first run."""
        try:
            return json.loads(self.log.read_text())
        except FileNotFoundError:
            return None

    def stamp(self) -> int:
        c = self.census()
        return c["stamp"] if c else 0

    def wait_run(self, after: int, until=lambda c: True, timeout: float = 60) -> dict:
        """Wait for a run (a test log newer than stamp `after`) whose log satisfies `until`
        and after which no newer run follows for SETTLE seconds; return its log."""
        deadline = time.monotonic() + timeout
        seen, since = None, 0.0
        while time.monotonic() < deadline:
            self._check_alive()
            c = self.census()
            if c and c["stamp"] > after and until(c):
                if seen != c["stamp"]:
                    seen, since = c["stamp"], time.monotonic()
                elif time.monotonic() - since >= SETTLE:
                    return c
            else:
                seen = None
            time.sleep(0.1)
        shot = self.screenshot("timeout")
        c = self.census()
        raise AppError(f"no matching run within {timeout}s; last log stamp "
                       f"{c and c['stamp']} (after {after}); dock text "
                       f"{c and c['text']!r}; screenshot {shot}")

    def wait_for_log(self, pattern: str, timeout: float = 60, after: int = 0) -> dict:
        """Wait for a run whose dock text matches the regular expression `pattern`."""
        import re
        return self.wait_run(after, lambda c: re.search(pattern, c["text"]) is not None,
                             timeout)

    def wait_file(self, path: Path, timeout: float = 30) -> Path:
        """Wait for a file to appear (written by the app)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_alive()
            if path.is_file():
                return path
            time.sleep(0.2)
        raise AppError(f"{path} did not appear; screenshot {self.screenshot('no-file')}")

    def numbers(self) -> dict[str, float]:
        """The numbers dock, as {"<label> (<unit>)": value}."""
        return parse_numbers(self.census()["text"])

    def rerun(self) -> dict:
        """F5 and the log of that run."""
        before = self.stamp()
        self.key("F5")
        return self.wait_run(before)

    def console_text(self) -> str:
        """The whole console, copied as a person would: click, Ctrl+A, Ctrl+C."""
        x, y, w, h = self.census()["console"]
        self.click(x + w // 2, y + h // 2)
        self.combo("Control_L+a")
        self.combo("Control_L+c")
        time.sleep(0.2)
        try:
            return self._clipboard()
        finally:
            self.focus_main()  # keys after this go to the main window, not the console

    def _clipboard(self, timeout: float = 5) -> str:
        win = self.d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        try:
            prop = self.d.intern_atom("SCADBIKE_CLIP")
            win.convert_selection(self.d.intern_atom("CLIPBOARD"),
                                  self.d.intern_atom("UTF8_STRING"), prop, X.CurrentTime)
            self.d.flush()
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if not self.d.pending_events():
                    time.sleep(0.05)
                    continue
                event = self.d.next_event()
                if event.type != X.SelectionNotify:
                    continue
                if event.property == X.NONE:
                    raise ClipboardMissed("the clipboard is empty")
                reply = win.get_full_property(prop, X.AnyPropertyType)
                if reply.property_type == self.d.intern_atom("INCR"):
                    raise AppError("console text too large for one clipboard transfer")
                return reply.value.decode("utf-8")
            raise ClipboardMissed("no clipboard reply")
        finally:
            win.destroy()
            self.d.sync()

    def wait_console(self, until, timeout: float = 120) -> str:
        """Poll the console until `until(text)` holds; return the text. A missed clipboard
        read is retried until the timeout, then reported with the last error."""
        deadline = time.monotonic() + timeout
        text, missed = "", None
        while time.monotonic() < deadline:
            try:
                text, missed = self.console_text(), None
            except ClipboardMissed as err:
                missed = err
            else:
                if until(text):
                    return text
            time.sleep(0.5)
        shot = self.screenshot("console-timeout")
        raise AppError(f"console never matched; last run's lines: "
                       f"{last_run_lines(text)!r}; last clipboard error: {missed}; "
                       f"screenshot {shot}")

    # --- the Customizer -----------------------------------------------------------------

    def field(self, name: str, census: dict | None = None) -> dict:
        fields = (census or self.census())["fields"] or {}
        if fields.get(label(name), {}).get("rect") is None:
            raise AppError(f"no Customizer field {label(name)!r}; have {sorted(fields)}")
        return fields[label(name)]

    def show_field(self, name: str) -> dict:
        """Scroll the Customizer with the mouse wheel (over its scroll bar) until the
        field is wholly in view; return the field as a fresh run (F5) logged it. A run logs
        positions before the app lays its docks out again, so the log of a run that changed
        the numbers dock's text (valid to invalid widens the docks) can be stale; a rerun
        with the same values changes nothing and logs the positions as shown."""
        for _ in range(6):
            c = self.rerun()
            _, y, _, h = self.field(name, c)["rect"]
            _, vy, _, vh = c["scroll"]["viewport"]
            if vy <= y and y + h <= vy + vh:
                return self.field(name, c)
            notches = round((y + h / 2 - (vy + vh / 2)) / WHEEL_PIXELS)
            bx, by, bw, bh = c["scroll"]["bar"]
            self.wheel(bx + bw // 2, by + bh // 2, notches or (1 if y > vy else -1))
        raise AppError(f"could not scroll {name} into view")

    def _commit(self, name: str, x: int, y: int, text: str, shown: str) -> dict:
        before = self.stamp()
        self.click(x, y)
        self.combo("Control_L+a")
        self.type_text(text)
        self.key("Return")
        return self.wait_run(before, lambda c: self.field(name, c)["text"] == shown)

    def set_number(self, name: str, value: float) -> dict:
        """Type a number into a parameter's spin box and press Return."""
        x, y, w, h = self.show_field(name)["rect"]
        text = f"{value:.2f}"
        return self._commit(name, x + w // 2, y + h // 2, text, text)

    def set_text(self, name: str, text: str) -> dict:
        """Type into a parameter's text box and press Return."""
        x, y, w, h = self.show_field(name)["rect"]
        return self._commit(name, x + w // 2, y + h // 2, text, text)

    def choose(self, name: str, options: list[str], shown: str) -> dict:
        """Open a parameter's drop-down with a click, move to `shown` with the arrow
        keys and press Return."""
        x, y, w, h = self.show_field(name)["rect"]
        now = self.field(name)["text"]
        steps = options.index(shown) - options.index(now)
        before = self.stamp()
        self.click(x + w // 2, y + h // 2)
        time.sleep(0.3)  # the pop-up list opens
        for _ in range(abs(steps)):
            self.key("Down" if steps > 0 else "Up")
        self.key("Return")
        return self.wait_run(before, lambda c: self.field(name, c)["text"] == shown)

    def choose_set(self, set_name: str) -> dict:
        """Pick a parameter set in the preset box: click its arrow to open the list, move
        with the arrow keys, Return. Automatic Preview re-runs the design with the set's
        values; F5 only if no run follows within 10 s."""
        c = self.census()
        items, now = c["preset"]["items"], c["preset"]["text"]
        if set_name not in items:
            raise AppError(f"no parameter set {set_name!r}; have {items}")
        x, y, w, h = c["preset"]["rect"]
        before = self.stamp()
        self.click(x + w - 8, y + h // 2)  # the arrow (the box is editable once a set is chosen)
        time.sleep(0.3)  # the pop-up list opens
        steps = items.index(set_name) - items.index(now)
        for _ in range(abs(steps)):
            self.key("Down" if steps > 0 else "Up")
        self.key("Return")
        chosen = lambda c: c["preset"]["text"] == set_name
        try:  # with Automatic Preview the app re-runs on its own
            return self.wait_run(before, chosen, timeout=10)
        except AppError:
            before = self.stamp()
            self.key("F5")
            return self.wait_run(before, chosen)


def _stop(proc):
    """Stop a process's whole group (its own session: the AppImage starts children), even
    when the leader has already exited (after quit()); reap the leader."""
    if proc is None:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)  # start_new_session: group id == leader's pid
        except ProcessLookupError:
            break  # nothing left in the group
        time.sleep(0.5)
        try:
            os.killpg(proc.pid, 0)
        except ProcessLookupError:
            break  # the whole group is gone
    proc.wait(10)


def last_run_lines(console: str) -> list[str]:
    """The console lines printed by the latest run of the design."""
    marker = "Running Python"
    start = console.rfind(marker)
    if start < 0:
        return []
    return [ln.strip() for ln in console[start:].splitlines()[1:] if ln.strip()]
