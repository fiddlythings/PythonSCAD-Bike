# Copyright (C) 2026 Reagen Ward
# SPDX-License-Identifier: GPL-2.0-or-later

"""Project setup tests."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import scadbike

ROOT = Path(__file__).resolve().parent.parent


def test_version():
    """PRD 4: the pure-Python core package exists and reports its version."""
    assert scadbike.__version__ == "0.1.0"


def _imports(tree: ast.AST, in_function: bool = False):
    """(top-level module name, inside a function?) for every absolute import."""
    for node in ast.iter_child_nodes(tree):
        nested = in_function or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0], in_function
        elif isinstance(node, ast.ImportFrom) and not node.level:
            yield (node.module or "").split(".")[0], in_function
        yield from _imports(node, nested)


def test_core_has_no_forbidden_imports():
    """PRD 3: the core imports only the standard library and itself. The one exception
    (FR-14): scadbike/cli.py may import scadbike_3d lazily, inside a function,
    so `import scadbike` never needs pythonscad."""
    allowed = set(sys.stdlib_module_names) | {"scadbike"}
    files = sorted((ROOT / "scadbike").rglob("*.py"))
    assert files, "no core sources found"
    offenders = []
    for path in files:
        is_cli = path == ROOT / "scadbike" / "cli.py"
        for name, in_function in _imports(ast.parse(path.read_text())):
            if name in allowed or (is_cli and in_function and name == "scadbike_3d"):
                continue
            offenders.append(f"{path.relative_to(ROOT)}: {name}")
    assert not offenders, offenders


def test_import_guard_catches_module_level_3d_import():
    """PRD 3: the guard's exception is narrow: a module-level scadbike_3d import is
    reported, an import inside a function is not."""
    top = list(_imports(ast.parse("import scadbike_3d.solids")))
    inner = list(_imports(ast.parse("def f():\n    from scadbike_3d import solids")))
    assert top == [("scadbike_3d", False)]
    assert inner == [("scadbike_3d", True)]


@pytest.mark.parametrize("module", ["scadbike_3d", "scadbike_3d.stl", "scadbike.cli"])
def test_importing_leaves_pythonscad_unloaded(module):
    """FR-14, PRD 3: importing the 3D package, its STL check or the CLI does not load
    pythonscad (checked in a fresh interpreter, at run time, not only in the source)."""
    code = f"import sys, {module}; sys.exit('pythonscad' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_3d_package_imports_pythonscad_only_in_solids():
    """FR-14: only scadbike_3d/solids.py imports pythonscad, so the CLI can check for the
    module before importing solids."""
    offenders = [
        str(path.relative_to(ROOT))
        for path in sorted((ROOT / "scadbike_3d").rglob("*.py"))
        if path.name != "solids.py"
        and any(name == "pythonscad" for name, _ in _imports(ast.parse(path.read_text())))
    ]
    assert not offenders, offenders
