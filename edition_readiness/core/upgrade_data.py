"""Bundled data for the upgrade readiness part, and the rules that read it.

Two files, both written by ``tools/make_upgrade_data.py`` from public sources, with the
branch, the commit and the date of what was read:

* ``oca_modules.json``: for each version, the modules of the OCA repositories that can be
  installed (``installable`` is not false in their manifest);
* ``openupgrade_renames.json``: for each version, the modules that OpenUpgrade records as
  renamed or merged when migrating to that version from the previous major version.

Only module names are kept. Together with the list of official Community modules
(:mod:`.ce_modules`) they say, for a module installed in version A, where it stands in
version B. Nothing here uses the network.
"""

import json
import re

from .errors import AuditError

_SERIES = re.compile(r"\d+\.\d+")
_MAJOR = re.compile(r"(\d+)\.0")
_NAME = re.compile(r"[a-z0-9_]+")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def series_key(series):
    """Sort key for ``"17.0"``: numeric, so that ``"9.0"`` comes before ``"10.0"``."""
    return tuple(int(part) for part in series.split("."))


def major_of(series):
    """The major version of a series such as ``"17.0"``; None for any other, like ``"16.2"``."""
    match = _MAJOR.fullmatch(series or "")
    return int(match.group(1)) if match else None


def series_after(series):
    """The next major version: ``"16.0"`` gives ``"17.0"``."""
    return "%d.0" % (major_of(series) + 1)


def steps_between(source, target):
    """The major versions to pass through: ``("16.0", "18.0")`` gives ``["17.0", "18.0"]``."""
    return ["%d.0" % number for number in range(major_of(source) + 1, major_of(target) + 1)]


def _fail(what, message):
    raise AuditError("%s: %s" % (what, message))


def _load(text, what):
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except ValueError as exc:
        _fail(what, "not valid JSON (%s)." % exc)
    if not isinstance(data, dict) or not isinstance(data.get("versions"), dict):
        _fail(what, 'a JSON object with a "versions" object is expected.')
    return data


def _check_series(series, what):
    if not _SERIES.fullmatch(series):
        _fail(what, "version %r must look like 17.0." % series)


def _check_commit(entry, what, series):
    commit = str(entry.get("commit") or "")
    if commit and not _COMMIT.fullmatch(commit):
        _fail(what, "version %s: the commit must be 40 hexadecimal digits." % series)
    return commit


def parse_oca_modules(text):
    """Parse ``oca_modules.json`` into ``{series: entry}``.

    An entry has ``source``, ``branch``, ``fetched``, ``commits`` (``{repository: commit}``)
    and ``modules`` (``{module: (repositories...)}``, sorted). A file without versions is
    valid and finds nothing.
    """
    what = "OCA module list"
    data = _load(text, what)
    source = str(data.get("source") or "")
    result = {}
    for series, entry in data["versions"].items():
        _check_series(series, what)
        repos = entry.get("repos") if isinstance(entry, dict) else None
        if not isinstance(repos, dict):
            _fail(what, 'version %s needs a "repos" object.' % series)
        commits, modules = {}, {}
        for repository, content in repos.items():
            if not _REPOSITORY.fullmatch(repository) or not isinstance(content, dict):
                _fail(what, "version %s: %r is not a repository." % (series, repository))
            commits[repository] = _check_commit(content, what, series)
            names = content.get("modules")
            if not isinstance(names, list):
                _fail(what, "version %s: %s needs a list of modules." % (series, repository))
            for name in names:
                if not isinstance(name, str) or not _NAME.fullmatch(name):
                    _fail(what, "version %s: %r is not a module name." % (series, name))
                modules.setdefault(name, []).append(repository)
        result[series] = {
            "source": source,
            "branch": str(entry.get("branch") or ""),
            "fetched": str(entry.get("fetched") or ""),
            "commits": commits,
            "modules": {name: tuple(sorted(found)) for name, found in modules.items()},
        }
    return result


def _pairs(mapping, what, series, key):
    if not isinstance(mapping, dict):
        _fail(what, "version %s needs %s as an object." % (series, key))
    for old, new in mapping.items():
        if not (isinstance(old, str) and isinstance(new, str)):
            _fail(what, "version %s: %s has an entry that is not a pair of names." % (series, key))
        if not (_NAME.fullmatch(old) and _NAME.fullmatch(new)):
            _fail(what, "version %s: %s: %r or %r is not a module name." % (series, key, old, new))
    return dict(mapping)


def parse_openupgrade_renames(text):
    """Parse ``openupgrade_renames.json`` into ``{series: entry}``.

    An entry has ``source``, ``branch``, ``commit``, ``commit_date``, ``fetched``,
    ``renamed`` and ``merged`` (each ``{old name: new name}``), for the migration to that
    version from the previous major version.
    """
    what = "OpenUpgrade renames"
    data = _load(text, what)
    source = str(data.get("source") or "")
    result = {}
    for series, entry in data["versions"].items():
        _check_series(series, what)
        if not isinstance(entry, dict):
            _fail(what, "version %s needs an object." % series)
        result[series] = {
            "source": source,
            "branch": str(entry.get("branch") or ""),
            "commit": _check_commit(entry, what, series),
            "commit_date": str(entry.get("commit_date") or ""),
            "fetched": str(entry.get("fetched") or ""),
            "renamed": _pairs(entry.get("renamed_modules"), what, series, "renamed_modules"),
            "merged": _pairs(entry.get("merged_modules"), what, series, "merged_modules"),
        }
    return result


def _load_file(path, parse, what):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            return parse(handle.read())
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError("Cannot read %s %s: %s" % (what, path, exc)) from exc


def load_oca_modules(path):
    return _load_file(path, parse_oca_modules, "OCA module list")


def load_openupgrade_renames(path):
    return _load_file(path, parse_openupgrade_renames, "OpenUpgrade renames")


class UpgradeData:
    """What the upgrade part knows: the OCA modules and the OpenUpgrade renames.

    The list of official Community modules is passed to the audit separately, as it is
    for the edition part.
    """

    def __init__(self, oca, renames):
        self.oca = oca
        self.renames = renames

    def missing(self, source, target, ce_modules):
        """What is missing to go from ``source`` to ``target``, as short phrases."""
        missing = []
        for series in (source, target):
            if series not in ce_modules:
                missing.append("the list of official Community modules for %s" % series)
        if target not in self.oca:
            missing.append("the OCA modules for %s" % target)
        for series in steps_between(source, target):
            if series not in self.renames:
                missing.append("the OpenUpgrade renames and merges for %s" % series)
        return missing

    def targets(self, source, ce_modules):
        """The versions after ``source`` that the data covers completely, oldest first."""
        if major_of(source) is None:
            return []
        known = [
            series
            for series in set(ce_modules) | set(self.oca) | set(self.renames)
            if major_of(series) is not None and major_of(series) > major_of(source)
        ]
        return sorted((s for s in known if not self.missing(source, s, ce_modules)), key=series_key)
