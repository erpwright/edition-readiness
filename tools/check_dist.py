#!/usr/bin/env python3
"""Check what the wheel and the source distribution contain, before anything is uploaded.

    python -m build
    python tools/check_dist.py dist/*
    python tools/check_dist.py dist/* --tag v0.1.0     # also: the tag matches the files

Every file must be on a short list of what a release may carry (the package, its data
files, the licences, the metadata), so that a test fixture, a private note, a generated
report or a development helper never ships by accident. It also requires what must be
there. Exit status 0: all good; 1: a problem. Development only; standard library only.
"""

import argparse
import posixpath
import re
import sys
import tarfile
import zipfile

PACKAGE = "edition_readiness"
DATA_FILES = (
    "branding.json",
    "ce_license_exceptions.csv",
    "ce_modules.json",
    "ee_ce_map.csv",
    "effort_weights.json",
    "oca_modules.json",
    "openupgrade_renames.json",
)
LICENCES = ("LICENSE", "LICENSE.GPL-3")
# The largest file a release should carry (the list of OCA modules is about 350 KB).
MAX_BYTES = 500_000

# What a wheel or an sdist may hold, by path (an sdist's top folder is removed first).
ALLOWED = {
    "wheel": (
        re.compile(rf"^{PACKAGE}/([\w]+/)*[\w]+\.py$"),
        re.compile(rf"^{PACKAGE}/data/[\w.-]+\.(csv|json)$"),
        re.compile(
            r"^[\w.-]+\.dist-info/(METADATA|WHEEL|RECORD|entry_points\.txt|top_level\.txt)$"
        ),
        re.compile(r"^[\w.-]+\.dist-info/licenses/(LICENSE|LICENSE\.GPL-3)$"),
    ),
    "sdist": (
        re.compile(rf"^{PACKAGE}/([\w]+/)*[\w]+\.py$"),
        re.compile(rf"^{PACKAGE}/data/[\w.-]+\.(csv|json)$"),
        re.compile(
            r"^(PKG-INFO|pyproject\.toml|README\.md|CHANGELOG\.md|MANIFEST\.in|setup\.cfg)$"
        ),
        re.compile(r"^(LICENSE|LICENSE\.GPL-3)$"),
        re.compile(rf"^{PACKAGE}\.egg-info/(PKG-INFO|SOURCES\.txt|dependency_links\.txt)$"),
        re.compile(rf"^{PACKAGE}\.egg-info/(entry_points|requires|top_level)\.txt$"),
    ),
}


def problems(kind, members):
    """What is wrong with a distribution. ``members`` is ``{path: size}``, paths below the top."""
    found = []
    for path, size in sorted(members.items()):
        if not any(rule.match(path) for rule in ALLOWED[kind]):
            found.append(f"not on the list of what a release may carry: {path}")
        elif size > MAX_BYTES:
            found.append(f"larger than {MAX_BYTES} bytes ({size}): {path}")
    needed = [f"{PACKAGE}/__init__.py", f"{PACKAGE}/cli.py"]
    needed += [f"{PACKAGE}/data/{name}" for name in DATA_FILES]
    if kind == "wheel":
        needed += [f"{PACKAGE}/core/__init__.py", f"{PACKAGE}/report/__init__.py"]
        folders = {posixpath.dirname(p) for p in members if p.endswith(".dist-info/METADATA")}
        if not folders:
            found.append("missing: the .dist-info folder")
        for folder in folders:
            needed.append(f"{folder}/entry_points.txt")
            needed += [f"{folder}/licenses/{name}" for name in LICENCES]
    else:
        needed += ["pyproject.toml", "README.md", "CHANGELOG.md", "PKG-INFO", *LICENCES]
    found += [f"missing: {path}" for path in needed if path not in members]
    return found


def read_members(path):
    """``(kind, version, {path below the top: size})`` of a ``.whl`` or ``.tar.gz`` file."""
    base = posixpath.basename(path.replace("\\", "/"))
    if base.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            members = {i.filename: i.file_size for i in archive.infolist() if not i.is_dir()}
        return "wheel", base.split("-")[1], members
    if base.endswith(".tar.gz"):
        with tarfile.open(path) as archive:
            files = [m for m in archive.getmembers() if m.isfile()]
        top = files[0].name.split("/")[0] + "/"
        members = {m.name[len(top) :]: m.size for m in files if m.name.startswith(top)}
        return "sdist", base[: -len(".tar.gz")].rsplit("-", 1)[1], members
    raise ValueError(f"neither a wheel nor a source distribution: {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="+", help="the files of dist/")
    parser.add_argument("--tag", help="a release tag such as v0.1.0; the version must match it")
    parser.add_argument("--list", action="store_true", help="also list every file")
    args = parser.parse_args(argv)

    failed = False
    kinds = []
    for path in args.files:
        kind, version, members = read_members(path)
        kinds.append(kind)
        print(f"{path}: {kind}, version {version}, {len(members)} files")
        if args.list:
            for name, size in sorted(members.items()):
                print(f"    {size:>8}  {name}")
        issues = problems(kind, members)
        if args.tag and version != args.tag.lstrip("v"):
            issues.append(f"version {version} does not match the tag {args.tag}")
        for issue in issues:
            print(f"  PROBLEM: {issue}")
        failed = failed or bool(issues)
    if sorted(kinds) != ["sdist", "wheel"]:
        print("PROBLEM: expected exactly one wheel and one source distribution")
        failed = True
    print("FAILED" if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
