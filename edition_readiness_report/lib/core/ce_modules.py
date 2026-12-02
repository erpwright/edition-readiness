"""Names of the modules in the official Community source, per version.

A module of the official source is Odoo Community whatever its manifest says about
the author: many localisations name another one. The list is taken from the
manifests of the public repository, with the branch, the commit and the date, so
that it can be checked and renewed.
"""

import json
import re

from .errors import AuditError

_SERIES = re.compile(r"\d+\.\d+")
_NAME = re.compile(r"[a-z0-9_]+")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def _fail(message):
    raise AuditError("Official module list: %s" % message)


def parse_ce_modules(text):
    """Parse the JSON text into ``{series: entry}``.

    An entry has ``source``, ``branch``, ``commit``, ``fetched`` and ``modules``, a
    frozenset of names. A list without versions is valid and recognises nothing.
    """
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except ValueError as exc:
        _fail("not valid JSON (%s)." % exc)
    if not isinstance(data, dict) or not isinstance(data.get("versions"), dict):
        _fail('a JSON object with a "versions" object is expected.')
    source = str(data.get("source") or "")
    result = {}
    for series, entry in data["versions"].items():
        if not _SERIES.fullmatch(series):
            _fail("version %r must look like 17.0." % series)
        modules = entry.get("modules") if isinstance(entry, dict) else None
        if not isinstance(modules, list) or not modules:
            _fail("version %s needs a non-empty list of modules." % series)
        names = set()
        for name in modules:
            if not isinstance(name, str) or not _NAME.fullmatch(name):
                _fail("version %s: %r is not a module name." % (series, name))
            if name in names:
                _fail("version %s: %s is listed twice." % (series, name))
            names.add(name)
        commit = str(entry.get("commit") or "")
        if commit and not _COMMIT.fullmatch(commit):
            _fail("version %s: the commit must be 40 hexadecimal digits." % series)
        result[series] = {
            "source": source,
            "branch": str(entry.get("branch") or ""),
            "commit": commit,
            "fetched": str(entry.get("fetched") or ""),
            "modules": frozenset(names),
        }
    return result


def load_ce_modules(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            return parse_ce_modules(handle.read())
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError("Cannot read official module list %s: %s" % (path, exc)) from exc
