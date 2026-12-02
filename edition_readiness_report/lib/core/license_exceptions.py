"""Community modules whose manifest declares the Enterprise licence.

Some modules that are part of the Community edition declare licence OEEL-1. The
table lists them, with the evidence, so that they are not mistaken for
Enterprise modules.
"""

import csv
import io
import re

from .errors import AuditError
from .mapping import split_list

COLUMNS = ("module", "versions", "reason", "evidence", "checked")
_REQUIRED = ("module", "versions", "reason", "evidence")
_SERIES = re.compile(r"\d+\.\d+")


def parse_license_exceptions(text):
    """Parse the CSV text into ``{(module, version): entry}``.

    A file with only the header is valid and lists no exception.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise AuditError("Licence exception file lacks column(s): %s." % ", ".join(missing))
    entries = {}
    for row in reader:
        line = reader.line_num
        values = {column: (row.get(column) or "").strip() for column in COLUMNS}
        empty = [column for column in _REQUIRED if not values[column]]
        if empty:
            raise AuditError(
                "Licence exception line %d: %s must not be empty." % (line, ", ".join(empty))
            )
        versions = split_list(values["versions"])
        if not versions or not all(_SERIES.fullmatch(version) for version in versions):
            raise AuditError("Licence exception line %d: versions must look like 16.0;17.0." % line)
        for version in versions:
            key = (values["module"], version)
            if key in entries:
                raise AuditError(
                    "Licence exception line %d: %s %s is listed twice." % ((line,) + key)
                )
            entries[key] = {
                "reason": values["reason"],
                "evidence": values["evidence"],
                "checked": values["checked"],
            }
    return entries


def load_license_exceptions(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return parse_license_exceptions(handle.read())
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError("Cannot read licence exception file %s: %s" % (path, exc)) from exc
