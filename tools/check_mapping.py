"""Check that the alternatives of the mapping table exist on GitHub and can be installed.

A development helper, not part of the package: it is not installed, and it is not in the
wheel or the source distribution. The tool itself never uses the network; this script does,
and only to read public pages of GitHub.

For every ``core:<module>`` and ``oca:<repo>/<module>`` alternative of a row, on every
version of that row, it checks that the module has a ``__manifest__.py`` on the branch of
the same name (16.0, 17.0) of ``odoo/odoo`` or ``OCA/<repo>``, and that the manifest does
not turn ``installable`` off (a manifest without the key is installable, as in Odoo).
Manifests are read as data (``ast.literal_eval``), never executed. Alternatives of another
kind (``third_party:``) are counted, not checked.

    python -I tools/check_mapping.py
    python -I tools/check_mapping.py --csv other.csv --json-out result.json

It runs without a token. If ``GITHUB_TOKEN`` is set, it is sent (to raw.githubusercontent.com
only) to raise the rate limit.

Exit status: 0 if every alternative passes; 1 if one is missing or not installable; 2 if
none failed but some could not be checked (network, rate limit, unreadable manifest).
"""

import argparse
import ast
import concurrent.futures
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_CSV = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..",
    "edition_readiness",
    "data",
    "ee_ce_map.csv",
)
RAW_HOST = "https://raw.githubusercontent.com/"
MANIFEST_URL = RAW_HOST + "%s/%s/%s/%s/__manifest__.py"
TREE_URL = "https://github.com/%s/%s/tree/%s"
CORE_DIRECTORIES = ("addons", "odoo/addons")
USER_AGENT = "edition-readiness-check-mapping"
# Statuses that prove an alternative is wrong, against the ones that only say "unknown".
FAILED = (
    "not_installable",
    "missing_manifest",
    "missing_folder",
    "missing_branch",
    "bad_reference",
)


def fetch(url, timeout=20, token=None, attempts=3):
    """``(HTTP status, text)``; the status is 0 when the server cannot be reached."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if token and url.startswith(RAW_HOST):
        # Not kept if the request is redirected somewhere else.
        request.add_unredirected_header("Authorization", "token " + token)
    status, text = 0, ""
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status, text = exc.code, ""
        except (urllib.error.URLError, OSError) as exc:
            status, text = 0, str(getattr(exc, "reason", exc))
        if status not in (0, 429) and status < 500:
            break
        if attempt + 1 < attempts:
            time.sleep(1 + attempt)  # a pause before trying again
    return status, text


def collect(csv_text):
    """``(checks, usages, ignored, rows_without)`` from the text of the mapping table.

    ``checks`` are the distinct ``(source, reference, branch)`` to look up; ``usages`` say
    which ``(ee_module, version)`` rows rely on each; ``ignored`` counts the alternatives of
    another kind; ``rows_without`` lists the rows that have no alternative at all.
    """
    checks, usages, ignored, rows_without = set(), [], 0, []
    for row in csv.DictReader(csv_text.lstrip("﻿").splitlines()):
        module = (row.get("ee_module") or "").strip()
        versions = [v.strip() for v in (row.get("versions") or "").split(";") if v.strip()]
        alternatives = [a.strip() for a in (row.get("alternatives") or "").split(";") if a.strip()]
        if not alternatives:
            rows_without.append((module, ";".join(versions)))
        for alternative in alternatives:
            source, _separator, reference = alternative.partition(":")
            if source not in ("core", "oca"):
                ignored += len(versions)
                continue
            for version in versions:
                checks.add((source, reference, version))
                usages.append((module, version, source, reference))
    return sorted(checks), usages, ignored, rows_without


def _locations(source, reference):
    """``(owner, repository, [directory, ...])`` where the module should be, or None."""
    if source == "core":
        return "odoo", "odoo", ["%s/%s" % (root, reference) for root in CORE_DIRECTORIES]
    repository, _separator, module = reference.partition("/")
    if not repository or not module or "/" in module:
        return None
    return "OCA", repository, [module]


def check_module(source, reference, branch, get):
    """Look one alternative up on one branch. ``get(url)`` returns ``(status, text)``."""
    result = {
        "source": source,
        "reference": reference,
        "branch": branch,
        "status": "",
        "installable": None,
        "version": "",
        "url": "",
        "note": "",
    }
    where = _locations(source, reference)
    if where is None:
        result.update(status="bad_reference", note="expected oca:<repo>/<module>")
        return result
    owner, repository, directories = where
    for directory in directories:
        url = MANIFEST_URL % (owner, repository, branch, directory)
        status, text = get(url)
        if status == 404:
            continue
        result["url"] = url
        if status != 200:
            result.update(status="unreadable", note="HTTP %d %s" % (status, text[:80]))
            return result
        try:
            manifest = ast.literal_eval(text)
            if not isinstance(manifest, dict):
                raise ValueError("not a dictionary")
        except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
            result.update(status="unreadable", note="manifest not readable as data: %s" % exc)
            return result
        installable = manifest.get("installable", True)
        result.update(
            status="ok" if installable else "not_installable",
            installable=bool(installable),
            version=str(manifest.get("version", "")),
        )
        return result
    # No manifest in any place: say whether the branch, the folder or only the manifest is missing.
    for directory in directories:
        status, _text = get(
            "https://github.com/%s/%s/tree/%s/%s" % (owner, repository, branch, directory)
        )
        if status == 200:
            result.update(status="missing_manifest", note="%s has no __manifest__.py" % directory)
            return result
        if status != 404:
            result.update(status="unreadable", note="HTTP %d on the folder page" % status)
            return result
    status, _text = get(TREE_URL % (owner, repository, branch))
    if status == 404:
        result.update(
            status="missing_branch", note="no branch %s in %s/%s" % (branch, owner, repository)
        )
    elif status == 200:
        result.update(
            status="missing_folder", note="no %s on the branch" % " or ".join(directories)
        )
    else:
        result.update(status="unreadable", note="HTTP %d on the branch page" % status)
    return result


def run(csv_text, get, workers=8):
    """Check every alternative of the table: ``(results, usages, ignored, rows_without)``."""
    checks, usages, ignored, rows_without = collect(csv_text)
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(check_module, *check, get): check for check in checks}
        for future in concurrent.futures.as_completed(futures):
            results[futures[future]] = future.result()
    return results, usages, ignored, rows_without


def _label(result):
    if result["status"] == "ok":
        return "OK %s" % result["version"]
    return "%s (%s)" % (result["status"].upper(), result["note"])


def report(results, usages, ignored, rows_without, out):
    """Print the outcome. Returns the exit status."""
    for source, reference, branch in sorted(results, key=lambda k: (k[0], k[1], k[2])):
        result = results[(source, reference, branch)]
        print(
            "  %-5s %-8s %s:%s -> %s"
            % (branch, result["status"], source, reference, _label(result)),
            file=out,
        )
    failed = [r for r in results.values() if r["status"] in FAILED]
    unknown = [r for r in results.values() if r["status"] not in FAILED + ("ok",)]
    for title, group in (("FAILED", failed), ("COULD NOT BE CHECKED", unknown)):
        if not group:
            continue
        print("\n%s:" % title, file=out)
        for result in sorted(group, key=lambda r: (r["source"], r["reference"], r["branch"])):
            key = (result["source"], result["reference"])
            rows = sorted(
                {
                    "%s %s" % (m, v)
                    for m, v, s, r in usages
                    if (s, r) == key and v == result["branch"]
                }
            )
            print(
                "  - %s:%s on %s: %s (used by %s)"
                % (key[0], key[1], result["branch"], result["status"], ", ".join(rows)),
                file=out,
            )
    modules = {(source, reference) for source, reference, _branch in results}
    print(
        "\n%d modules on %d (module, branch) lookups, used %d times by the table: "
        "%d ok, %d failed, %d could not be checked."
        % (
            len(modules),
            len(results),
            len(usages),
            len(results) - len(failed) - len(unknown),
            len(failed),
            len(unknown),
        ),
        file=out,
    )
    print(
        "Not checked: %d alternatives of another kind; %d rows without any alternative."
        % (ignored, len(rows_without)),
        file=out,
    )
    return 1 if failed else 2 if unknown else 0


def main(argv=None, get=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--csv", default=DEFAULT_CSV, help="the mapping table (default: the built-in one)"
    )
    parser.add_argument("--json-out", help="also write the results to this JSON file")
    parser.add_argument("--workers", type=int, default=8, help="requests in parallel (8)")
    parser.add_argument("--timeout", type=int, default=20, help="seconds per request (20)")
    arguments = parser.parse_args(argv)
    try:
        with open(arguments.csv, encoding="utf-8-sig", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        print("cannot read %s: %s" % (arguments.csv, exc), file=sys.stderr)
        return 1
    if get is None:
        token = os.environ.get("GITHUB_TOKEN") or None

        def get(url):
            return fetch(url, arguments.timeout, token)

        print("GitHub token: %s" % ("used" if token else "none (not needed)"), file=sys.stderr)
    results, usages, ignored, rows_without = run(text, get, arguments.workers)
    status = report(results, usages, ignored, rows_without, sys.stdout)
    if arguments.json_out:
        payload = {
            "csv": os.path.abspath(arguments.csv),
            "results": [results[key] for key in sorted(results)],
        }
        with open(arguments.json_out, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=1, ensure_ascii=False)
            handle.write("\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
