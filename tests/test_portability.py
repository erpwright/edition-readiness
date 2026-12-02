"""core/ and report/ will be embedded in an Odoo module: self-contained, Python 3.8."""

import ast
import pathlib
import shutil
import subprocess
import sys

import pytest

import edition_readiness

PACKAGE = pathlib.Path(edition_readiness.__file__).parent
EMBEDDED = ("core", "report")
FILES = sorted(path for name in EMBEDDED for path in (PACKAGE / name).glob("*.py"))
BUILTIN_GENERICS = {"list", "dict", "set", "tuple", "frozenset", "type"}
NEWER_METHODS = {"removeprefix", "removesuffix"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: "%s/%s" % (p.parent.name, p.name))
def test_python_38_syntax_and_idioms(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 8))
    for node in ast.walk(tree):
        assert type(node).__name__ != "Match", "match statement"
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            assert node.value.id not in BUILTIN_GENERICS, "builtin generic at line %d" % (
                node.lineno
            )
        if isinstance(node, ast.Attribute):
            assert node.attr not in NEWER_METHODS, "needs Python 3.9, line %d" % node.lineno
        annotations = []
        if isinstance(node, ast.AnnAssign):
            annotations.append(node.annotation)
        elif isinstance(node, ast.arg) and node.annotation:
            annotations.append(node.annotation)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            annotations.append(node.returns)
        for annotation in annotations:
            assert not any(isinstance(n, ast.BinOp) for n in ast.walk(annotation)), "X | Y"


@pytest.mark.parametrize("name", EMBEDDED)
def test_package_works_when_copied_on_its_own(tmp_path, name):
    """Import a copy with nothing else of this project, and no site-packages, available."""
    shutil.copytree(PACKAGE / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    code = "import sys; sys.path.insert(0, %r); import %s" % (str(tmp_path), name)
    completed = subprocess.run(
        [sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True
    )
    assert completed.returncode == 0, completed.stderr


def test_no_invisible_characters_in_the_source():
    """A byte order mark or a zero-width space in code is invisible in review."""
    invisible = {chr(0xFEFF), chr(0xA0)} | {chr(c) for c in range(0x200B, 0x2010)}
    for path in sorted(PACKAGE.rglob("*.py")):
        found = invisible & set(path.read_text(encoding="utf-8"))
        assert not found, "%s: %s" % (path.name, sorted(hex(ord(c)) for c in found))
