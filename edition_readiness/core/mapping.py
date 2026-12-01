"""The table of community alternatives for Enterprise applications."""

import csv
import io

from .errors import AuditError

COLUMNS = (
    "ee_module",
    "versions",
    "functional_area",
    "alternatives",
    "coverage",
    "data_migration",
    "effort_low_h",
    "effort_high_h",
    "gaps",
    "reviewed",
)
COVERAGE = ("full", "partial", "none")
DATA_MIGRATION = ("none", "light", "heavy")
ALTERNATIVE_SOURCES = ("core", "oca", "third_party")
NO_MAPPING_TEXT = "No mapping yet — manual review"


def split_list(value):
    """The non-empty parts of a ";" separated cell."""
    return [part.strip() for part in (value or "").split(";") if part.strip()]


def _choice(value, allowed, column, line):
    value = (value or "").strip().lower()
    if value not in allowed:
        raise AuditError(
            "Mapping line %d: %s must be one of %s." % (line, column, ", ".join(allowed))
        )
    return value


def _hours(row, column, line):
    try:
        value = float((row.get(column) or "").strip())
    except ValueError as exc:
        raise AuditError("Mapping line %d: %s must be a number." % (line, column)) from exc
    if not 0 <= value < float("inf"):
        raise AuditError("Mapping line %d: %s must be zero or more." % (line, column))
    return value


def _alternative(text, line):
    source, _separator, reference = text.partition(":")
    if source not in ALTERNATIVE_SOURCES or not reference:
        raise AuditError(
            "Mapping line %d: each alternative must look like core:<module>, "
            "oca:<repo>/<module> or third_party:<module>." % line
        )
    return {"source": source, "reference": reference}


def parse_mapping(text):
    """Parse the CSV text into ``{(ee_module, version): entry}``."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise AuditError("Mapping file lacks column(s): %s." % ", ".join(missing))
    entries = {}
    for row in reader:
        line = reader.line_num
        module = (row.get("ee_module") or "").strip()
        versions = split_list(row.get("versions"))
        if not module or not versions:
            raise AuditError("Mapping line %d: ee_module and versions are required." % line)
        low = _hours(row, "effort_low_h", line)
        high = _hours(row, "effort_high_h", line)
        if low > high:
            raise AuditError("Mapping line %d: effort_low_h exceeds effort_high_h." % line)
        entry = {
            "functional_area": (row.get("functional_area") or "").strip(),
            "alternatives": [_alternative(a, line) for a in split_list(row.get("alternatives"))],
            "coverage": _choice(row.get("coverage"), COVERAGE, "coverage", line),
            "data_migration": _choice(
                row.get("data_migration"), DATA_MIGRATION, "data_migration", line
            ),
            "effort_low_h": low,
            "effort_high_h": high,
            "gaps": (row.get("gaps") or "").strip(),
            "reviewed": _choice(row.get("reviewed"), ("yes", "no"), "reviewed", line) == "yes",
        }
        for version in versions:
            if (module, version) in entries:
                raise AuditError(
                    "Mapping line %d: %s %s is listed twice." % (line, module, version)
                )
            entries[(module, version)] = entry
    return entries


def load_mapping(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return parse_mapping(handle.read())
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError("Cannot read mapping file %s: %s" % (path, exc)) from exc


def lookup(mapping, module, series):
    """The entry for a module on a version series such as ``"17.0"``, or None."""
    entry = mapping.get((module, series))
    return None if entry is None else dict(entry)
