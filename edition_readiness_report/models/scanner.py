"""Runs the audit core on a database cursor and builds the report.

This file imports nothing from Odoo, so the same code serves the model and the tests.
It reads the module's own data files only: no network, no configuration parameter.
"""

import json
import os
from collections import namedtuple
from datetime import datetime, timezone

from ..lib.core import (
    AuditOptions,
    load_ce_modules,
    load_license_exceptions,
    load_mapping,
    load_weights,
    run_audit,
)
from ..lib.report import build_document, render_html, to_json

TOOL_NAME = "edition_readiness_report"
# One line of author, no "Next steps", no invitation to a service.
BRANDING_MODE = "minimal"
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "data")

ScanOutput = namedtuple("ScanOutput", "result document html json_text")


def data_path(name):
    return os.path.join(DATA_DIR, name)


def load_data():
    """The tables the audit needs, from the copies inside the module."""
    with open(data_path("branding.json"), encoding="utf-8") as handle:
        branding = json.load(handle)
    return {
        "mapping": load_mapping(data_path("ee_ce_map.csv")),
        "weights": load_weights(data_path("effort_weights.json")),
        "license_exceptions": load_license_exceptions(data_path("ce_license_exceptions.csv")),
        "ce_modules": load_ce_modules(data_path("ce_modules.json")),
        # Only the author's name is passed on: "minimal" shows no address or link.
        "branding": {"brand": branding["brand"]},
    }


def scan(cursor, tool_version, isolate=None, generated_at=None):
    """Audit the database behind ``cursor``; return a :class:`ScanOutput`.

    ``cursor`` runs only SELECT statements. ``isolate`` is a callable returning a context
    manager that confines a failed statement (a savepoint), see ``core.db.Database``.
    """
    data = load_data()
    result = run_audit(
        cursor,
        data["mapping"],
        data["weights"],
        AuditOptions(),
        isolate=isolate,
        license_exceptions=data["license_exceptions"],
        ce_modules=data["ce_modules"],
    )
    if generated_at is None:
        generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    document = build_document(result, TOOL_NAME, tool_version, generated_at)
    return ScanOutput(
        result, document, render_html(document, BRANDING_MODE, data["branding"]), to_json(document)
    )
