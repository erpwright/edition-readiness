#!/usr/bin/env python3
"""Copy the audit core and the report builders into a checkout of an Odoo module branch.

The Odoo module ``edition_readiness_report`` (branches ``16.0`` and ``17.0``) carries its
own copy of ``core/``, ``report/`` and the data files under ``lib/``, because Odoo Apps
installs a module by copying its folder: there is no ``pip install``. The copy is never
edited by hand. This script, which lives on ``main`` only, makes it:

    python tools/sync_core.py TARGET            # TARGET: root of a 16.0 or 17.0 checkout
    python tools/sync_core.py TARGET --check    # exit 1 if lib/ is not what main holds

``TARGET/edition_readiness_report/lib`` is emptied and rebuilt, so a file removed from
``main`` disappears from the module too. ``lib/SOURCE`` records the commit of ``main`` that
was copied and a digest of the copied files, so that a hand edit can be told from a sync.

Development only: the audit core itself never uses the network, and neither does this.
Python 3.8 and the standard library are enough.
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

MODULE = "edition_readiness_report"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = "edition_readiness"
CODE_PACKAGES = ("core", "report")
DATA_SUFFIXES = (".csv", ".json")
SOURCE_NAME = "SOURCE"
# What a copy of the code is made from: a change there makes the working tree "dirty".
SOURCE_PATHS = tuple("%s/%s" % (PACKAGE, name) for name in CODE_PACKAGES + ("data",))

INIT_TEXT = (
    '"""Copy of the audit core, the report builders and their data files.\n'
    "\n"
    "Written by tools/sync_core.py on the main branch of the edition-readiness repository.\n"
    "Do not edit it by hand; see the SOURCE file in this folder.\n"
    '"""\n'
)
SOURCE_HEADER = (
    "Copy of the audit core, the report builders and their data files.\n"
    "Written by tools/sync_core.py on the main branch. Do not edit by hand: change main and\n"
    "run the script again.\n"
    "\n"
    "tree_sha256 is the SHA-256 of the lines '<sha256 of the file> <path below lib/>', one\n"
    "per file of lib/ other than this one, sorted by path, each ending in a line feed.\n"
)


class SyncError(Exception):
    pass


def _git(*arguments):
    try:
        completed = subprocess.run(
            ["git", "-C", ROOT, *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        raise SyncError("git is needed to name the commit that is copied (%s)." % exc) from exc
    if completed.returncode != 0:
        raise SyncError("git %s failed: %s" % (" ".join(arguments), completed.stderr.strip()))
    return completed.stdout.strip()


def source_state():
    """``(commit, commit_date, dirty)`` of the repository that holds this script."""
    commit = _git("rev-parse", "HEAD")
    date = _git("show", "-s", "--format=%cI", "HEAD")
    dirty = bool(_git("status", "--porcelain", "--untracked-files=all", "--", *SOURCE_PATHS))
    return commit, date, dirty


def tool_version():
    path = os.path.join(ROOT, PACKAGE, "__init__.py")
    with open(path, encoding="utf-8") as handle:
        match = re.search(r'^__version__\s*=\s*"([^"]+)"', handle.read(), re.MULTILINE)
    if not match:
        raise SyncError("Cannot find __version__ in %s." % path)
    return match.group(1)


def _lf(data):
    return data.replace(b"\r\n", b"\n")


def _read(path):
    with open(path, "rb") as handle:
        return _lf(handle.read())


def source_files():
    """``{path below lib/: bytes}`` of everything lib/ holds but SOURCE."""
    files = {"__init__.py": INIT_TEXT.encode("utf-8")}
    for name in CODE_PACKAGES:
        folder = os.path.join(ROOT, PACKAGE, name)
        if not os.path.isdir(folder):
            raise SyncError("Missing %s." % folder)
        for entry in sorted(os.listdir(folder)):
            if entry.endswith(".py"):
                files["%s/%s" % (name, entry)] = _read(os.path.join(folder, entry))
    data = os.path.join(ROOT, PACKAGE, "data")
    if not os.path.isdir(data):
        raise SyncError("Missing %s." % data)
    for entry in sorted(os.listdir(data)):
        if entry.endswith(DATA_SUFFIXES):
            files["data/%s" % entry] = _read(os.path.join(data, entry))
    for name in CODE_PACKAGES:
        if "%s/__init__.py" % name not in files:
            raise SyncError("%s has no __init__.py." % name)
    if not any(path.startswith("data/") for path in files):
        raise SyncError("No data file found.")
    return files


def tree_digest(files):
    lines = "".join(
        "%s %s\n" % (hashlib.sha256(files[path]).hexdigest(), path) for path in sorted(files)
    )
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def render_source(files, commit, date, dirty):
    return (
        SOURCE_HEADER
        + "\n"
        + "source: erpwright/edition-readiness, branch main\n"
        + "commit: %s%s\n" % (commit, "+dirty" if dirty else "")
        + "commit_date: %s\n" % date
        + "tool_version: %s\n" % tool_version()
        + "tree_sha256: %s\n" % tree_digest(files)
    )


def parse_source(text):
    """The ``key: value`` lines of a SOURCE file."""
    values = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([a-z_0-9]+): (.*)", line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


def lib_folder(target):
    return os.path.join(os.path.abspath(target), MODULE, "lib")


def installed_files(folder):
    """``{path below lib/: bytes}`` of every file of ``folder`` except SOURCE, __pycache__ aside."""
    found = {}
    for current, directories, names in os.walk(folder):
        directories[:] = sorted(d for d in directories if d != "__pycache__")
        for name in names:
            if name.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(current, name)
            relative = os.path.relpath(full, folder).replace(os.sep, "/")
            if relative != SOURCE_NAME:
                found[relative] = _read(full)
    return found


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def sync(target, allow_dirty=False):
    target = os.path.abspath(target)
    if not os.path.isdir(target):
        raise SyncError("%s is not a folder." % target)
    commit, date, dirty = source_state()
    if dirty and not allow_dirty:
        raise SyncError(
            "core/, report/ or data/ has changes that are not committed. Commit them first, so "
            "that lib/SOURCE names what is copied (--allow-dirty only for a trial run)."
        )
    files = source_files()
    folder = lib_folder(target)
    if os.path.exists(folder):
        if not os.path.isfile(os.path.join(folder, SOURCE_NAME)):
            raise SyncError(
                "%s exists but was not written by this script; not touching it." % folder
            )
        shutil.rmtree(folder)
    for path, data in files.items():
        _write(os.path.join(folder, *path.split("/")), data)
    _write(
        os.path.join(folder, SOURCE_NAME), render_source(files, commit, date, dirty).encode("utf-8")
    )
    return folder, commit, dirty, len(files) + 1


def check(target):
    """The problems found, as a list of sentences; empty when lib/ is what main holds."""
    folder = lib_folder(target)
    source_path = os.path.join(folder, SOURCE_NAME)
    if not os.path.isfile(source_path):
        return ["%s does not exist: run the script without --check." % source_path]
    expected = source_files()
    actual = installed_files(folder)
    problems = []
    for path in sorted(set(expected) - set(actual)):
        problems.append("missing: %s" % path)
    for path in sorted(set(actual) - set(expected)):
        problems.append("not in main: %s" % path)
    for path in sorted(set(expected) & set(actual)):
        if expected[path] != actual[path]:
            problems.append("differs from main: %s" % path)
    with open(source_path, encoding="utf-8") as handle:
        recorded = parse_source(handle.read())
    if recorded.get("tree_sha256") != tree_digest(actual):
        problems.append("lib/SOURCE does not match the files below lib/ (edited by hand?)")
    return problems


def build_parser():
    parser = argparse.ArgumentParser(
        description="Copy core/, report/ and the data files into edition_readiness_report/lib/."
    )
    parser.add_argument("target", help="root of a checkout of the 16.0 or 17.0 branch")
    parser.add_argument(
        "--check", action="store_true", help="change nothing; exit 1 if lib/ differs from main"
    )
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="copy even though core/, report/ or data/ has uncommitted changes (trial runs)",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.check:
            problems = check(args.target)
            for problem in problems:
                print("sync_core: %s" % problem, file=sys.stderr)
            if problems:
                return 1
            print("lib/ is what main holds.")
            return 0
        folder, commit, dirty, count = sync(args.target, args.allow_dirty)
    except SyncError as exc:
        print("sync_core: error: %s" % exc, file=sys.stderr)
        return 1
    print("Copied %d files to %s" % (count, folder))
    print("Source commit: %s%s" % (commit, " (with uncommitted changes)" if dirty else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
