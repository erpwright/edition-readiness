"""Build edition_readiness/data/ce_modules.json from checkouts of the public source.

A development helper, not part of the package, and it uses no network: it reads
checkouts that you made yourself. Manifests are read as data (``ast.literal_eval``)
and never executed. Only the manifest files are needed, so a sparse checkout is enough:

    git clone --filter=blob:none --no-checkout --depth 1 --branch 17.0 \\
        https://github.com/odoo/odoo.git odoo-17.0
    cd odoo-17.0
    git sparse-checkout set --no-cone "/addons/*/__manifest__.py" "/odoo/addons/*/__manifest__.py"
    git checkout

Then, with one checkout per version:

    python -I tools/make_ce_modules.py --version 16.0=../odoo-16.0 --version 17.0=../odoo-17.0

Modules whose manifest declares licence OEEL-1 are listed on standard error: compare
them with edition_readiness/data/ce_license_exceptions.csv.

To add a version and keep the others as they are (same commit, same date), give only the
new ones and add ``--merge``:

    python -I tools/make_ce_modules.py --merge --version 18.0=../odoo-18.0
"""

import argparse
import ast
import datetime
import json
import os
import subprocess
import sys

SOURCE = "https://github.com/odoo/odoo"
ROOTS = ("addons", "odoo/addons")


def read_checkout(directory):
    """``(names, licensed)``: module names, and the module names licensed OEEL-1."""
    names, licensed = [], []
    for root in ROOTS:
        folder = os.path.join(directory, *root.split("/"))
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name, "__manifest__.py")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as handle:
                manifest = ast.literal_eval(handle.read())
            if name in names:
                raise SystemExit("%s is found twice in %s" % (name, directory))
            names.append(name)
            if manifest.get("license") == "OEEL-1":
                licensed.append(name)
    return sorted(names), licensed


def git(directory, *arguments):
    completed = subprocess.run(
        ["git", "-C", directory, *arguments], capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def iso_date(text):
    """Write UTC as ``+00:00`` whatever the version of git: some write it as ``Z``."""
    return text[:-1] + "+00:00" if text.endswith("Z") else text


def series_key(series):
    """Sort key for ``"17.0"``: numeric, so that ``"9.0"`` comes before ``"10.0"``."""
    return tuple(int(part) for part in series.split("."))


def build(versions, fetched, existing=None):
    """The document for ``versions``; entries of ``existing`` for other versions are kept."""
    result = dict(((existing or {}).get("versions")) or {})
    for series, directory in versions:
        names, licensed = read_checkout(directory)
        print(
            "%s: %d modules; licensed OEEL-1: %s" % (series, len(names), ", ".join(licensed)),
            file=sys.stderr,
        )
        result[series] = {
            "branch": git(directory, "rev-parse", "--abbrev-ref", "HEAD") or series,
            "commit": git(directory, "rev-parse", "HEAD"),
            "commit_date": iso_date(git(directory, "log", "-1", "--format=%cI")),
            "fetched": fetched,
            "modules": names,
        }
    return {
        "source": SOURCE,
        "directories": ["%s/<module>/__manifest__.py" % root for root in ROOTS],
        "versions": {series: result[series] for series in sorted(result, key=series_key)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--version",
        action="append",
        required=True,
        metavar="SERIES=DIR",
        help="a version and its checkout, for example 17.0=../odoo-17.0 (repeat)",
    )
    parser.add_argument("--fetched", default=datetime.date.today().isoformat())
    parser.add_argument(
        "--merge",
        action="store_true",
        help="keep the versions of the existing file that are not given with --version",
    )
    parser.add_argument(
        "--out",
        default=os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..",
            "edition_readiness",
            "data",
            "ce_modules.json",
        ),
    )
    arguments = parser.parse_args()
    versions = [tuple(item.split("=", 1)) for item in arguments.version]
    existing = None
    if arguments.merge:
        with open(arguments.out, encoding="utf-8") as handle:
            existing = json.load(handle)
    document = build(versions, arguments.fetched, existing)
    with open(arguments.out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
    print("written: %s" % os.path.abspath(arguments.out), file=sys.stderr)


if __name__ == "__main__":
    main()
