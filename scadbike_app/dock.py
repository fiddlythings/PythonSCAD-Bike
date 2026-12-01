"""The read-only "Frame numbers" dock (FR-5, FR-6, FR-7) and showing the Customizer (FR-15f).

Qt is touched only from the design's own run, never from a Qt callback: the app crashes
with a GIL error otherwise (PRD 3). The text is built by `numbers_text`, which is pure.

Test log (for the app end-to-end tests only): with the environment variable
SCADBIKE_TEST_LOG=1, `show_numbers` also writes what a person would see, as JSON, to
`scadbike-numbers.log` in the design folder: the dock text, a census of the docks and of
the dock's widgets, each Customizer field's screen rectangle and shown text, and where the
preset box, the Customizer's scroll bar and the console are on screen. The tests
drive the app with real key and mouse events and read this log; it changes nothing in
the app. Without the variable nothing is written.
"""

import json
import os
import time
from pathlib import Path

from scadbike.drawing.sheet import NUMBER_LABELS, title_numbers
from scadbike.model import Frame
from scadbike.validate import Problem

DOCK_NAME = "scadbike_numbers"
DOCK_TITLE = "Frame numbers"
CUSTOMIZER_NAME = "parameterDock"  # the app's own parameter panel
INVALID_HEADING = "Invalid input, no files written:"
TEST_LOG_ENV = "SCADBIKE_TEST_LOG"
TEST_LOG_NAME = "scadbike-numbers.log"
CONSOLE_NAME = "console"  # the app's console text box (test log only)

# Every PRD 5.3 number is a length in mm, except the top tube slope in degrees.
_DEGREE_LABELS = {NUMBER_LABELS["top_tube_slope"]: "TT slope (deg)"}


def numbers_text(frame: Frame | None, problems: list[Problem]) -> str:
    """One line per derived number, "<label> (<unit>): <value to 0.1>", in the title block's
    order; or, with problems, a heading and one line per problem message."""
    if problems:
        return "\n".join([INVALID_HEADING] + [f"- {p.message}" for p in problems])
    return "\n".join(f"{_DEGREE_LABELS.get(label, f'{label} (mm)')}: {value:.1f}"
                     for label, value in title_numbers(frame.numbers).items())


def _main_window():
    from PyQt6 import QtWidgets, sip
    from pythonscad import mainwindow_ptr
    return sip.wrapinstance(mainwindow_ptr(), QtWidgets.QMainWindow)


def test_log_path(folder: Path, environ=os.environ) -> Path | None:
    """Where the test log goes; None (the normal case) unless SCADBIKE_TEST_LOG=1."""
    return Path(folder) / TEST_LOG_NAME if environ.get(TEST_LOG_ENV) == "1" else None


def show_numbers(frame: Frame | None, problems: list[Problem], folder: Path) -> None:
    """Find or create the dock and set its one read-only label (FR-7). `folder` is the
    design folder; it is used only for the test log."""
    from PyQt6 import QtCore, QtWidgets
    window = _main_window()
    dock = window.findChild(QtWidgets.QDockWidget, DOCK_NAME)
    if dock is None:
        dock = QtWidgets.QDockWidget(DOCK_TITLE, window)
        dock.setObjectName(DOCK_NAME)
        label = QtWidgets.QLabel()
        label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.NoTextInteraction)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.AlignmentFlag.AlignLeft)
        label.setWordWrap(True)
        dock.setWidget(label)
        window.addDockWidget(QtCore.Qt.DockWidgetArea.RightDockWidgetArea, dock)
    dock.widget().setText(numbers_text(frame, problems))
    dock.show()
    log = test_log_path(folder)
    if log is not None:
        _write_test_log(log, window, dock)


def _rect(widget) -> list[int]:
    """Screen rectangle [x, y, width, height]."""
    top_left = widget.mapToGlobal(widget.rect().topLeft())
    return [top_left.x(), top_left.y(), widget.width(), widget.height()]


def _classes(widget) -> list[str]:
    """The widget's Python class and every Qt class it derives from, most derived first."""
    names, meta = [type(widget).__name__], widget.metaObject()
    while meta is not None:
        names.append(meta.className())
        meta = meta.superClass()
    return names


def _field(label, qt, direct) -> dict:
    """The input widget in a label's parameter row; rect and text None if there is none."""
    description = label.parentWidget()
    row = description.parentWidget() if description is not None else None
    inputs = (qt.QAbstractSpinBox, qt.QLineEdit, qt.QComboBox, qt.QCheckBox)
    widgets = row.findChildren(qt.QWidget, options=direct) if row is not None else []
    widget = next((w for w in widgets if isinstance(w, inputs)), None)
    if widget is None:
        return {"rect": None, "text": None}
    text = widget.currentText() if isinstance(widget, qt.QComboBox) else widget.text()
    return {"rect": _rect(widget), "text": text}


def census(window, dock, qt, direct) -> dict:
    """What the test log records. `qt` is PyQt6.QtWidgets (or a fake), `direct` the
    find-direct-children option. A widget the app does not have is recorded as None, so
    the log never stops the design's run."""
    customizer = window.findChild(qt.QDockWidget, CUSTOMIZER_NAME)
    scroll = customizer.findChild(qt.QScrollArea) if customizer is not None else None
    bar = scroll.verticalScrollBar() if scroll is not None else None
    preset = (customizer.findChild(qt.QComboBox, "comboBoxPreset")
              if customizer is not None else None)
    console = window.findChild(qt.QPlainTextEdit, CONSOLE_NAME)
    content = dock.widget()
    return {
        "stamp": time.time_ns(),
        "text": content.text(),
        "docks": len(window.findChildren(qt.QDockWidget, DOCK_NAME)),
        "dock_widgets": [_classes(w) for w in [content, *content.findChildren(qt.QWidget)]],
        "label_interaction": content.textInteractionFlags().value,
        "fields": None if customizer is None else {
            label.text(): _field(label, qt, direct)
            for label in customizer.findChildren(qt.QLabel, "labelParameter")},
        "preset": None if preset is None else {
            "rect": _rect(preset), "text": preset.currentText(),
            "items": [preset.itemText(i) for i in range(preset.count())]},
        "scroll": None if bar is None else {
            "viewport": _rect(scroll.viewport()), "bar": _rect(bar),
            "value": bar.value(), "maximum": bar.maximum()},
        "console": None if console is None else _rect(console),
    }


def _write_test_log(path: Path, window, dock) -> None:
    from PyQt6 import QtCore, QtWidgets
    log = census(window, dock, QtWidgets, QtCore.Qt.FindChildOption.FindDirectChildrenOnly)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(log, indent=1))
    os.replace(partial, path)


def show_customizer() -> None:
    """Show the app's parameter panel, which the app hides by default (FR-15f)."""
    from PyQt6 import QtWidgets
    customizer = _main_window().findChild(QtWidgets.QDockWidget, CUSTOMIZER_NAME)
    if customizer is None:
        raise RuntimeError(f"PythonSCAD has no dock named {CUSTOMIZER_NAME!r}")
    customizer.show()
