"""Command line interface. The only third-party dependency is psycopg2."""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

import psycopg2

from . import TOOL_NAME, __version__
from .core import (
    AuditError,
    AuditOptions,
    UpgradeData,
    load_ce_modules,
    load_license_exceptions,
    load_mapping,
    load_oca_modules,
    load_openupgrade_renames,
    load_weights,
    run_audit,
)
from .report import BRANDING_MODES, build_document, render_html, to_json

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DEFAULT_TIMEOUT_SECONDS = 60
_PG_VARIABLES = ("PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER", "PGSERVICE")


def data_path(name):
    return os.path.join(DATA_DIR, name)


def connect(dsn, timeout_seconds=DEFAULT_TIMEOUT_SECONDS):
    """Open the read-only connection used for the scan.

    These ``options`` replace any ``options`` given in the DSN or in PGOPTIONS.
    Autocommit keeps transactions short and stops one timed-out count from
    aborting the statements after it.
    """
    options = "-c default_transaction_read_only=on -c statement_timeout=%d" % max(
        1, int(timeout_seconds * 1000)
    )
    connection = psycopg2.connect(dsn or "", options=options, application_name=TOOL_NAME)
    connection.set_session(readonly=True, autocommit=True)
    return connection


def _positive_seconds(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of seconds") from None
    if not 0 < value <= 86400:
        raise argparse.ArgumentTypeError("must be above 0 and at most 86400 seconds")
    return value


def _target_version(text):
    """``18`` and ``18.0`` both mean ``18.0``."""
    match = re.fullmatch(r"(\d+)(?:\.0)?", text.strip())
    if not match:
        raise argparse.ArgumentTypeError("must look like 18.0")
    return "%s.0" % match.group(1)


def build_parser():
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description="Edition and upgrade readiness report for Odoo 16/17 databases. "
        "Runs locally, only reads, and sends nothing anywhere.",
    )
    parser.add_argument("--version", action="version", version="%s %s" % (TOOL_NAME, __version__))
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    scan = commands.add_parser("scan", help="scan a database and write a report")
    scan.add_argument(
        "--dsn",
        help="PostgreSQL connection string or URI. Without it, the PG* environment "
        "variables are used. Prefer PGPASSWORD or a password file to a password here.",
    )
    scan.add_argument("--out", metavar="FILE.html", help="write the HTML report here")
    scan.add_argument("--json", dest="json_path", metavar="FILE.json", help="write JSON here")
    scan.add_argument("--mapping", metavar="FILE.csv", help="replace the built-in mapping table")
    scan.add_argument("--weights", metavar="FILE.json", help="replace the built-in effort weights")
    scan.add_argument(
        "--ce-modules",
        metavar="FILE.json",
        help="replace the built-in list of modules of the official Community source",
    )
    scan.add_argument(
        "--license-exceptions",
        metavar="FILE.csv",
        help="replace the built-in list of Community modules that declare licence OEEL-1",
    )
    scan.add_argument(
        "--oca-modules",
        metavar="FILE.json",
        help="replace the built-in list of OCA modules per version (upgrade readiness)",
    )
    scan.add_argument(
        "--openupgrade-renames",
        metavar="FILE.json",
        help="replace the built-in list of modules that OpenUpgrade renames or merges",
    )
    upgrade = scan.add_mutually_exclusive_group()
    upgrade.add_argument(
        "--target",
        type=_target_version,
        metavar="VERSION",
        help="Odoo version to check the installed modules against, for example 18.0 "
        "(default: the next major version after the database's)",
    )
    upgrade.add_argument(
        "--no-upgrade",
        action="store_true",
        help="leave the upgrade readiness part out of the report",
    )
    scan.add_argument(
        "--timeout",
        type=_positive_seconds,
        default=DEFAULT_TIMEOUT_SECONDS,
        metavar="SECONDS",
        help="statement timeout (default: %(default)s)",
    )
    scan.add_argument(
        "--estimate-counts",
        action="store_true",
        help="use planner estimates instead of counting rows",
    )
    scan.add_argument("--title", help="title of the report")
    scan.add_argument(
        "--branding",
        choices=BRANDING_MODES,
        default="full",
        help="full: with a 'Next steps' section; minimal: author line only; none "
        "(default: %(default)s)",
    )
    return parser


def _write(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _fail(message):
    print("%s: error: %s" % (TOOL_NAME, message), file=sys.stderr)
    return 1


_GROUP_WORDS = (
    ("renamed", "renamed"),
    ("merged", "merged"),
    ("removed", "dropped from the core"),
    ("oca_available", "on OCA"),
    ("oca_missing", "OCA module not on the target branch"),
    ("port", "to port"),
)


def _print_upgrade(upgrade, switched_off):
    if switched_off:
        return
    for note in upgrade.notes:
        print("Note: %s" % note)
    if upgrade.status != "ready":
        return
    summary = upgrade.summary
    groups = summary["by_group"]
    detail = ", ".join("%d %s" % (groups[key], words) for key, words in _GROUP_WORDS if groups[key])
    print(
        "Upgrade readiness, %s to %s: %d of %d modules are in the core of %s as they are%s"
        % (
            upgrade.source,
            upgrade.target,
            groups["core"],
            summary["classified_modules"],
            upgrade.target,
            " | %s" % detail if detail else "",
        )
    )
    if summary["effort_low_h"] is not None:
        print(
            "Indicative upgrade effort: %g-%g h (sample weights, not a quote)"
            % (summary["effort_low_h"], summary["effort_high_h"])
        )


def scan(args):
    try:
        mapping = load_mapping(args.mapping or data_path("ee_ce_map.csv"))
        weights = load_weights(args.weights or data_path("effort_weights.json"))
        license_exceptions = load_license_exceptions(
            args.license_exceptions or data_path("ce_license_exceptions.csv")
        )
        ce_modules = load_ce_modules(args.ce_modules or data_path("ce_modules.json"))
        upgrade_data = None
        if not args.no_upgrade:
            upgrade_data = UpgradeData(
                load_oca_modules(args.oca_modules or data_path("oca_modules.json")),
                load_openupgrade_renames(
                    args.openupgrade_renames or data_path("openupgrade_renames.json")
                ),
            )
    except AuditError as exc:
        return _fail(str(exc))
    with open(data_path("branding.json"), encoding="utf-8") as handle:
        branding = json.load(handle)

    try:
        connection = connect(args.dsn, args.timeout)
    except psycopg2.Error as exc:
        return _fail("could not connect: %s" % str(exc).strip())
    try:
        with connection.cursor() as cursor:
            result = run_audit(
                cursor,
                mapping,
                weights,
                AuditOptions(estimate_counts=args.estimate_counts),
                license_exceptions=license_exceptions,
                ce_modules=ce_modules,
                upgrade_data=upgrade_data,
                target=args.target,
            )
    except AuditError as exc:
        return _fail(str(exc))
    except psycopg2.Error as exc:
        return _fail("database error: %s" % str(exc).strip())
    finally:
        connection.close()

    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    document = build_document(result, TOOL_NAME, __version__, generated_at, args.title)
    try:
        if args.out:
            _write(args.out, render_html(document, args.branding, branding))
        if args.json_path:
            _write(args.json_path, to_json(document))
    except OSError as exc:
        return _fail("could not write the report: %s" % exc)

    summary = result.summary
    print("Version: %s | edition: %s" % (result.overview.series, result.overview.edition))
    unverified = ""
    if summary.enterprise_applications_unverified:
        unverified = " (%d more not verified)" % summary.enterprise_applications_unverified
    print(
        "Enterprise applications with data: %d of %d%s (any stored data: %d) | "
        "Enterprise modules: %d | dependent modules: %d"
        % (
            summary.enterprise_applications_with_data,
            summary.enterprise_applications,
            unverified,
            summary.enterprise_applications_with_stored_data,
            summary.enterprise_modules,
            summary.dependent_modules,
        )
    )
    if summary.effort_low_h is None:
        print("Effort estimate: not applicable (no Enterprise module installed)")
    else:
        print(
            "Indicative effort: %g-%g h (fixed price is set after the audit)"
            % (summary.effort_low_h, summary.effort_high_h)
        )
    if result.reclassified_modules:
        print(
            "Treated as Community although licensed OEEL-1: %s"
            % ", ".join(m.module for m in result.reclassified_modules)
        )
    _print_upgrade(result.upgrade, args.no_upgrade)
    for warning in result.warnings:
        print("Note: %s" % warning)
    for label, path in (("HTML report", args.out), ("JSON data", args.json_path)):
        if path:
            print("%s: %s" % (label, os.path.abspath(path)))
    return 0


def main(argv=None):
    # A console that cannot show a character must not abort the run.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.out and not args.json_path:
        parser.error("give at least one of --out and --json")
    if not args.dsn and not any(os.environ.get(name) for name in _PG_VARIABLES):
        parser.error("give --dsn, or set the PG* environment variables")
    return scan(args)


if __name__ == "__main__":
    sys.exit(main())
