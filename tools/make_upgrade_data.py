"""Build the data files behind the upgrade readiness section from public GitHub sources.

A development helper, not part of the package. The tool itself never uses the network; this
script does, through the GitHub CLI (``gh``, logged in: ``gh auth login``). It reads files
as data: a manifest is read with ``ast.literal_eval`` and a Python file with ``ast.parse``,
and nothing is ever imported or executed. Only module names are kept.

Two commands, one file each, both under ``edition_readiness/data/``:

    python -I tools/make_upgrade_data.py oca --version 18.0 --version 19.0 --merge
    python -I tools/make_upgrade_data.py openupgrade --version 18.0 --version 19.0 --merge

``oca`` writes ``oca_modules.json``: for each version and each repository of the GitHub
organisation OCA that has the branch, the commit of the branch and the names of the modules
whose manifest does not set ``installable`` to a false value. A module is a directory at the
root of the repository with a ``__manifest__.py``. Archived repositories are skipped, and so
are OCB (the fork of the core) and OpenUpgrade (the migration tools), and any repository
without such directories.

``openupgrade`` writes ``openupgrade_renames.json``: for each version, the modules that
OpenUpgrade records as renamed and merged when migrating to that version from the previous
major version (``renamed_modules`` and ``merged_modules`` in
``openupgrade_scripts/apriori.py``), with the branch, the commit and the date.

``--merge`` keeps the versions of the existing file that are not given with ``--version``,
so that a version can be renewed or added alone and a long run can be done in steps.
``--fetched`` sets the date written to the file (default: today). Reading a whole version of
OCA takes a few minutes and a few dozen GraphQL requests (limit: 5000 points per hour).
"""

import argparse
import ast
import datetime
import json
import os
import re
import subprocess
import sys
import time

ORGANISATION = "OCA"
OCA_SOURCE = "https://github.com/OCA"
OPENUPGRADE_REPOSITORY = "OCA/OpenUpgrade"
OPENUPGRADE_SOURCE = "https://github.com/OCA/OpenUpgrade"
APRIORI_PATH = "openupgrade_scripts/apriori.py"
APRIORI_NAMES = ("renamed_modules", "merged_modules")
DEFAULT_OCA_VERSIONS = ("16.0", "17.0", "18.0", "19.0", "20.0")
DEFAULT_OPENUPGRADE_VERSIONS = ("17.0", "18.0", "19.0", "20.0")
DATA_DIRECTORY = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "edition_readiness", "data"
)
# Repositories that are not collections of modules to install: the tools of the migration
# itself (its two modules are no function of the database) and the fork of the core.
NOT_ADDON_REPOSITORIES = frozenset({"OpenUpgrade", "OCB"})
# Directories at the root of a repository that are never modules.
NOT_MODULES = frozenset({"setup", "docs", "scripts", "test-requirements.txt"})
MODULE_NAME = re.compile(r"[a-z0-9_]+")
COMMIT = re.compile(r"[0-9a-f]{40}")
MANIFESTS_PER_QUERY = 80
REPOSITORIES_PER_QUERY = 25


class FetchError(Exception):
    pass


def series_key(series):
    """Sort key for ``"17.0"``: numeric, so that ``"9.0"`` comes before ``"10.0"``."""
    return tuple(int(part) for part in series.split("."))


def iso_date(text):
    """Write UTC as ``+00:00``, the way the other data files do."""
    return text[:-1] + "+00:00" if text.endswith("Z") else text


# -- GitHub -----------------------------------------------------------------------------


class GitHub:
    """The few calls that are needed, made with ``gh api``. Tests replace this class."""

    def __init__(self, runner=subprocess.run, sleep=time.sleep, attempts=4):
        self._runner = runner
        self._sleep = sleep
        self._attempts = attempts

    def _call(self, arguments, body=None):
        command = ["gh", "api", *arguments]
        for attempt in range(1, self._attempts + 1):
            try:
                done = self._runner(
                    command, input=body, capture_output=True, text=True, encoding="utf-8"
                )
            except OSError as exc:
                raise FetchError("The GitHub CLI (gh) is needed: %s" % exc) from exc
            if done.returncode == 0:
                return done.stdout
            message = (done.stderr or done.stdout or "").strip()
            transient = re.search(r"\b(50[0-9]|timeout|timed out|rate limit)\b", message, re.I)
            if not transient or attempt == self._attempts:
                raise FetchError("gh api %s failed: %s" % (" ".join(arguments[:2]), message))
            self._sleep(10 * attempt)
        raise AssertionError("unreachable")

    def rest(self, path, raw=False):
        """JSON of a REST endpoint, or its raw text with ``raw=True``."""
        arguments = [path]
        if raw:
            arguments = ["-H", "Accept: application/vnd.github.raw", path]
        text = self._call(arguments)
        return text if raw else json.loads(text)

    def graphql(self, query):
        """The ``data`` of a GraphQL query. A query with null results is not an error."""
        body = json.dumps({"query": query})
        answer = json.loads(self._call(["graphql", "--input", "-"], body))
        if answer.get("data") is None:
            raise FetchError("GraphQL returned no data: %s" % answer.get("errors"))
        return answer["data"]

    def repositories(self):
        """Names of the public repositories of the organisation that are not archived."""
        names = []
        page = 1
        while True:
            items = self.rest(
                "orgs/%s/repos?per_page=100&type=public&page=%d" % (ORGANISATION, page)
            )
            names += [
                item["name"]
                for item in items
                if not item.get("archived") and item["name"] not in NOT_ADDON_REPOSITORIES
            ]
            if len(items) < 100:
                return sorted(names)
            page += 1


# -- manifests -----------------------------------------------------------------------------


def read_manifest(text):
    """The manifest as a dictionary, read as data; None when it is not one."""
    try:
        manifest = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return manifest if isinstance(manifest, dict) else None


def is_installable(manifest):
    return bool(manifest.get("installable", True))


def module_directories(entries):
    """Names of the directories that may be modules, from the entries of a root tree."""
    return sorted(
        entry["name"]
        for entry in entries
        if entry.get("type") == "tree"
        and not entry["name"].startswith(".")
        and entry["name"] not in NOT_MODULES
        and MODULE_NAME.fullmatch(entry["name"])
    )


def _chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _quote(text):
    return json.dumps(text)


def branch_heads(github, repositories, branch):
    """``{repository: (commit, [directory names])}`` for the repositories that have the branch."""
    found = {}
    for names in _chunks(repositories, REPOSITORIES_PER_QUERY):
        parts = []
        for index, name in enumerate(names):
            parts.append(
                "r%d: repository(owner: %s, name: %s) { ref(qualifiedName: %s) { target { oid "
                "... on Commit { tree { entries { name type } } } } } }"
                % (index, _quote(ORGANISATION), _quote(name), _quote("refs/heads/" + branch))
            )
        data = github.graphql("query { %s }" % " ".join(parts))
        for index, name in enumerate(names):
            repository = data.get("r%d" % index) or {}
            target = (repository.get("ref") or {}).get("target") or {}
            if target.get("oid"):
                entries = (target.get("tree") or {}).get("entries") or []
                found[name] = (target["oid"], module_directories(entries))
    return found


def read_manifests(github, heads):
    """``{(repository, directory): manifest text or None}`` for every candidate directory."""
    requests = [
        (name, directory, commit)
        for name, (commit, directories) in sorted(heads.items())
        for directory in directories
    ]
    texts = {}
    for chunk in _chunks(requests, MANIFESTS_PER_QUERY):
        parts = []
        for index, (name, directory, commit) in enumerate(chunk):
            expression = "%s:%s/__manifest__.py" % (commit, directory)
            parts.append(
                "m%d: repository(owner: %s, name: %s) { object(expression: %s) "
                "{ ... on Blob { text } } }"
                % (index, _quote(ORGANISATION), _quote(name), _quote(expression))
            )
        data = github.graphql("query { %s }" % " ".join(parts))
        for index, (name, directory, _commit) in enumerate(chunk):
            blob = ((data.get("m%d" % index) or {}).get("object")) or {}
            texts[(name, directory)] = blob.get("text")
    return texts


def oca_version(github, repositories, branch, fetched, log=None):
    """The entry of one version for ``oca_modules.json``, and a report for the log."""
    log = log or (lambda message: None)
    heads = branch_heads(github, repositories, branch)
    log("%s: %d repositories have the branch" % (branch, len(heads)))
    texts = read_manifests(github, heads)
    repos = {}
    unreadable, not_installable = [], 0
    for name, (commit, directories) in sorted(heads.items()):
        modules = []
        for directory in directories:
            text = texts.get((name, directory))
            if text is None:
                continue  # no manifest: not a module
            manifest = read_manifest(text)
            if manifest is None:
                unreadable.append("%s/%s" % (name, directory))
            elif is_installable(manifest):
                modules.append(directory)
            else:
                not_installable += 1
        if modules:
            repos[name] = {"commit": commit, "modules": sorted(modules)}
    total = sum(len(entry["modules"]) for entry in repos.values())
    log(
        "%s: %d repositories with modules, %d installable modules, %d not installable"
        % (branch, len(repos), total, not_installable)
    )
    if unreadable:
        log(
            "%s: manifests that are not a plain literal, left out: %s"
            % (branch, ", ".join(unreadable))
        )
    names = [module for entry in repos.values() for module in entry["modules"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        log("%s: names found in more than one repository: %s" % (branch, ", ".join(twice)))
    return {"branch": branch, "fetched": fetched, "repos": repos}


# -- OpenUpgrade -----------------------------------------------------------------------------


def parse_apriori(text):
    """``{"renamed_modules": {...}, "merged_modules": {...}}`` read from the source, not run."""
    found = {}
    try:
        body = ast.parse(text).body
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        raise FetchError("%s cannot be read: %s" % (APRIORI_PATH, exc)) from exc
    for node in body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in APRIORI_NAMES
        ):
            try:
                found[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError, MemoryError, RecursionError) as exc:
                raise FetchError(
                    "%s is not a plain literal in %s" % (node.targets[0].id, APRIORI_PATH)
                ) from exc
    for key in APRIORI_NAMES:
        mapping = found.get(key)
        if not isinstance(mapping, dict):
            raise FetchError("%s is missing from %s" % (key, APRIORI_PATH))
        for old, new in mapping.items():
            if not (isinstance(old, str) and isinstance(new, str)):
                raise FetchError("%s: %r -> %r is not a pair of names" % (key, old, new))
            if not (MODULE_NAME.fullmatch(old) and MODULE_NAME.fullmatch(new)) or old == new:
                raise FetchError("%s: %r -> %r is not a change of name" % (key, old, new))
    return {key: dict(sorted(found[key].items())) for key in APRIORI_NAMES}


def openupgrade_version(github, branch, fetched):
    head = github.rest("repos/%s/commits/%s" % (OPENUPGRADE_REPOSITORY, branch))
    commit = head["sha"]
    text = github.rest(
        "repos/%s/contents/%s?ref=%s" % (OPENUPGRADE_REPOSITORY, APRIORI_PATH, commit), raw=True
    )
    entry = {
        "branch": branch,
        "commit": commit,
        "commit_date": iso_date(head["commit"]["committer"]["date"]),
        "fetched": fetched,
    }
    entry.update(parse_apriori(text))
    return entry


# -- writing ---------------------------------------------------------------------------------


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def dump_oca(document):
    """JSON text with one line for each repository: short enough to read and to compare."""
    lines = ["{"]
    for key in ("source", "directories"):
        lines.append(" %s: %s," % (_compact(key), _compact(document[key])))
    lines.append(' "versions": {')
    versions = []
    for series, entry in document["versions"].items():
        head = [
            '  %s: {"branch": %s, "fetched": %s, "repos": {'
            % (_compact(series), _compact(entry["branch"]), _compact(entry["fetched"]))
        ]
        repos = [
            "   %s: %s"
            % (_compact(name), _compact({"commit": repo["commit"], "modules": repo["modules"]}))
            for name, repo in entry["repos"].items()
        ]
        versions.append("\n".join(head + [",\n".join(repos), "  }}"]))
    lines.append(",\n".join(versions))
    lines.append(" }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def dump_openupgrade(document):
    return json.dumps(document, indent=1, ensure_ascii=False) + "\n"


def _existing(path, merge):
    if not merge or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle).get("versions") or {}


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def build_oca(github, versions, fetched, existing=None, log=None):
    repositories = github.repositories()
    if log:
        log("%d repositories of %s are not archived" % (len(repositories), ORGANISATION))
    result = dict(existing or {})
    for series in versions:
        result[series] = oca_version(github, repositories, series, fetched, log)
    return {
        "source": OCA_SOURCE,
        "directories": ["<repository>/<module>/__manifest__.py"],
        "versions": {s: result[s] for s in sorted(result, key=series_key)},
    }


def build_openupgrade(github, versions, fetched, existing=None):
    result = dict(existing or {})
    for series in versions:
        result[series] = openupgrade_version(github, series, fetched)
    return {
        "source": OPENUPGRADE_SOURCE,
        "file": APRIORI_PATH,
        "versions": {s: result[s] for s in sorted(result, key=series_key)},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("oca", "openupgrade"))
    parser.add_argument(
        "--version", action="append", metavar="SERIES", help="for example 18.0 (repeat)"
    )
    parser.add_argument("--fetched", default=datetime.date.today().isoformat())
    parser.add_argument("--merge", action="store_true", help="keep the other versions of the file")
    parser.add_argument("--out", help="the file to write (default: the one in the data folder)")
    arguments = parser.parse_args(argv)

    github = GitHub()

    def log(message):
        print(message, file=sys.stderr, flush=True)

    oca = arguments.command == "oca"
    versions = arguments.version or list(
        DEFAULT_OCA_VERSIONS if oca else DEFAULT_OPENUPGRADE_VERSIONS
    )
    for series in versions:
        if not re.fullmatch(r"\d+\.\d+", series):
            parser.error("%r must look like 18.0" % series)
    name = "oca_modules.json" if oca else "openupgrade_renames.json"
    out = arguments.out or os.path.join(DATA_DIRECTORY, name)
    existing = _existing(out, arguments.merge)
    try:
        if oca:
            document = build_oca(github, versions, arguments.fetched, existing, log)
            text = dump_oca(document)
        else:
            document = build_openupgrade(github, versions, arguments.fetched, existing)
            text = dump_openupgrade(document)
    except FetchError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    _write(out, text)
    log("written: %s" % os.path.abspath(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
