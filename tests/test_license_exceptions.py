"""Community modules whose manifest declares the Enterprise licence."""

import csv
import json
import re
import subprocess
import sys

import pytest

from edition_readiness.cli import connect, data_path
from edition_readiness.core import (
    AuditError,
    load_license_exceptions,
    parse_license_exceptions,
    run_audit,
)
from edition_readiness.core.effort import DISCLAIMER, NOT_APPLICABLE
from edition_readiness.core.license_exceptions import COLUMNS
from edition_readiness.core.modules import apply_license_exceptions, classify
from edition_readiness.report import build_document, render_html, to_json

from .conftest import VERSIONS, admin_execute, by_name

# Written out here on purpose, independently of the bundled file.
EXPECTED = {
    "16.0": ["l10n_it_edi_website_sale"],
    "17.0": ["account_payment_term", "l10n_it_edi_website_sale"],
}
BRANDING = {"brand": "Demo", "website": "https://example.test", "email": ""}
HEADER = ",".join(COLUMNS) + "\n"
ROW = "demo_module,16.0;17.0,A reason,Some evidence,2026-01-01\n"
HOURS = re.compile(r"\d(?:\.\d+)?\s*(?:h\b|hours?\b)")


# -- the table -------------------------------------------------------------------


def test_bundled_table(license_exceptions):
    assert set(license_exceptions) == {
        (module, version) for version, modules in EXPECTED.items() for module in modules
    }
    for entry in license_exceptions.values():
        assert entry["reason"] and entry["evidence"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["checked"])
    with open(data_path("ce_license_exceptions.csv"), encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            assert "build " in row["evidence"] and "branch" in row["evidence"], row["module"]


def test_parse_and_byte_order_mark(tmp_path):
    path = tmp_path / "exceptions.csv"
    path.write_text(HEADER + ROW, encoding="utf-8-sig")
    assert load_license_exceptions(str(path))[("demo_module", "17.0")] == {
        "reason": "A reason",
        "evidence": "Some evidence",
        "checked": "2026-01-01",
    }


def test_a_header_alone_lists_no_exception():
    assert parse_license_exceptions(HEADER) == {}


@pytest.mark.parametrize(
    "text, message",
    [
        ("module,versions\ndemo,17.0\n", "lacks column"),
        (HEADER + ROW + ROW, "listed twice"),
        (HEADER + ROW.replace("demo_module", ""), "module must not be empty"),
        (HEADER + ROW.replace("A reason", ""), "reason must not be empty"),
        (HEADER + ROW.replace("Some evidence", ""), "evidence must not be empty"),
        (HEADER + ROW.replace("16.0;17.0", "17"), "versions must look like"),
        (HEADER + ROW.replace("16.0;17.0", ";"), "versions must look like"),
    ],
)
def test_invalid_tables_are_rejected(text, message):
    with pytest.raises(AuditError, match=message):
        parse_license_exceptions(text)


def test_missing_file(tmp_path):
    with pytest.raises(AuditError, match="Cannot read licence exception file"):
        load_license_exceptions(str(tmp_path / "absent.csv"))


# -- classification ----------------------------------------------------------------


def _module(license_name="OEEL-1", author="Odoo S.A."):
    return {
        "license": license_name,
        "category": classify(license_name, author),
        "by_odoo": "Odoo S.A." in author,
    }


@pytest.mark.parametrize("version", VERSIONS)
def test_listed_modules_are_reclassified_per_version(version, license_exceptions):
    names = ("account_payment_term", "l10n_it_edi_website_sale", "some_enterprise_module")
    modules = {name: _module() for name in names}
    reclassified = apply_license_exceptions(modules, version, license_exceptions)
    assert sorted(reclassified) == EXPECTED[version]
    for name in names:
        expected = "odoo_community" if name in EXPECTED[version] else "enterprise"
        assert modules[name]["category"] == expected, name


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize(
    "module, series_shift",
    [
        (_module(author="Demo Co"), None),  # not authored by Odoo S.A.
        (_module(license_name="LGPL-3", author="Demo Co"), None),  # not licensed OEEL-1
        (_module(license_name="OPL-1", author="Demo Co"), None),
        (_module(), "18.0"),  # a version the table does not list
        (_module(), ""),  # unknown version
    ],
)
def test_every_condition_is_required(version, module, series_shift, license_exceptions):
    series = version if series_shift is None else series_shift
    modules = {"l10n_it_edi_website_sale": dict(module)}
    assert apply_license_exceptions(modules, series, license_exceptions) == {}
    assert modules["l10n_it_edi_website_sale"]["category"] == module["category"]


def test_the_name_must_match_exactly(license_exceptions):
    modules = {"account_payment_term_extra": _module()}
    assert apply_license_exceptions(modules, "17.0", license_exceptions) == {}


def test_exceptions_cannot_be_left_out_by_accident(weights):
    with pytest.raises(TypeError, match="license_exceptions"):
        run_audit(None, {}, weights)


# -- a Community database ------------------------------------------------------------


def test_community_database_with_licensed_community_modules(version, community_dsns, scan):
    result = scan(community_dsns[version])
    overview, summary = result.overview, result.summary
    assert overview.edition == "community"
    assert overview.enterprise_license_installed is True  # a fact about the manifests
    assert overview.web_enterprise_installed is False
    assert (summary.enterprise_modules, summary.enterprise_applications) == (0, 0)
    assert result.enterprise_applications == []
    assert result.enterprise_technical_modules == []
    # The custom module built on a reclassified module does not depend on Enterprise.
    assert "demo_term_extra" in by_name(result.modules)
    assert result.dependent_modules == []
    assert result.removed_models == [] and result.models_without_table == []
    assert result.removed_fields == []
    assert result.warnings == []
    # Manual customizations are still listed.
    assert [f["field"] for f in result.studio["fields"]] == ["x_legacy_code"]
    assert result.studio["high_risk_items"] == 0


def test_community_database_has_no_effort_figure(version, community_dsns, scan):
    result = scan(community_dsns[version])
    assert result.summary.effort_low_h is None and result.summary.effort_high_h is None
    assert result.effort == {
        "applicable": False,
        "note": NOT_APPLICABLE,
        "lines": [],
        "total_low_h": None,
        "total_high_h": None,
        "disclaimer": "",
    }


def test_reclassified_modules_are_named_with_reason_and_evidence(version, community_dsns, scan):
    result = scan(community_dsns[version])
    assert [m.module for m in result.reclassified_modules] == EXPECTED[version]
    for module in result.reclassified_modules:
        assert module.declared_license == "OEEL-1"
        assert module.treated_as == "odoo_community"
        assert module.reason and module.evidence and module.checked
        listed = by_name(result.modules)[module.module]
        assert (listed.category, listed.license) == ("odoo_community", "OEEL-1")


def test_without_the_exceptions_the_false_positive_returns(version, community_dsns, scan):
    """Shows that the demo data reproduces the problem, and that the table fixes it."""
    result = scan(community_dsns[version], exceptions={})
    assert result.overview.edition == "unclear"
    assert result.summary.enterprise_modules == len(EXPECTED[version])
    assert [d.module for d in result.dependent_modules] == ["demo_term_extra"]
    assert result.removed_fields
    assert result.summary.effort_low_h > 0


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ir_module_module SET author = 'Demo Co' WHERE name = 'account_payment_term'",
        "UPDATE ir_module_module SET author = NULL WHERE name = 'account_payment_term'",
    ],
)
def test_same_name_by_another_author_stays_enterprise(admin_dsn, scan, statement):
    from .fixtures.demo_db import build_demo_database, drop_database

    dsn = build_demo_database(admin_dsn, "17.0", "er_test_ce_scratch", "community")
    try:
        admin_execute(dsn, statement)
        result = scan(dsn)
    finally:
        drop_database(admin_dsn, "er_test_ce_scratch")
    assert result.overview.edition == "unclear"
    assert [m.module for m in result.reclassified_modules] == ["l10n_it_edi_website_sale"]
    assert result.summary.enterprise_modules == 1
    warning = next(w for w in result.warnings if "do not match the list" in w)
    assert "account_payment_term" in warning


# -- an Enterprise database ------------------------------------------------------------


def test_enterprise_demo_figures_ignore_the_reclassified_modules(version, result):
    assert result.overview.edition == "enterprise"
    assert [m.module for m in result.reclassified_modules] == EXPECTED[version]
    assert result.summary.enterprise_modules == 11
    assert result.summary.enterprise_applications_with_data == 3
    assert result.summary.enterprise_applications == 5
    technical = {t.module for t in result.enterprise_technical_modules}
    assert not technical & set(EXPECTED[version])
    removed = {f.field for f in result.removed_fields}
    assert not removed & {"demo_days_offset", "demo_it_checkout_code"}
    assert (result.summary.effort_low_h, result.summary.effort_high_h) == (62.75, 181.75)


def test_enterprise_demo_without_the_exceptions_is_inflated(version, demo_dsns, scan):
    result = scan(demo_dsns[version], exceptions={})
    extra = len(EXPECTED[version])
    assert result.summary.enterprise_modules == 11 + extra
    assert result.summary.removed_fields_with_data == 4 + extra
    assert result.summary.effort_low_h == 62.75 + 0.25 * extra


# -- reports and command line ----------------------------------------------------------


def _document(result):
    return build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")


def _section(page, anchor, following):
    return page[page.index('id="%s"' % anchor) : page.index('id="%s"' % following)]


@pytest.mark.parametrize("mode", ["full", "minimal", "none"])
def test_community_report_shows_no_hours(version, community_dsns, scan, mode):
    result = scan(community_dsns[version])
    page = render_html(_document(result), mode, BRANDING)
    summary = _section(page, "summary", "charts")
    card = '<div class="label">Indicative effort</div><div class="value">Not applicable</div>'
    assert card in summary
    assert "no effort to estimate" in summary
    assert 'id="effort"' not in page and "<table" not in summary
    assert NOT_APPLICABLE not in page
    assert DISCLAIMER not in page
    assert "fixed price" not in page
    body = page[page.index("</style>") :]
    assert not HOURS.search(body), HOURS.search(body)
    data = json.loads(to_json(_document(result)))
    assert data["effort"]["total_low_h"] is None
    assert data["summary"]["effort_high_h"] is None


def test_report_lists_reclassified_modules(version, community_dsns, scan):
    result = scan(community_dsns[version])
    page = render_html(_document(result), "none", BRANDING)
    summary = page[page.index('id="appendix"') :]
    assert "OEEL-1 modules treated as Community" in summary
    assert "yes, only in modules treated as Community (listed below)" in summary
    assert "not a statement about licence terms" in summary
    plain = summary.replace("<wbr>", "")
    for module in result.reclassified_modules:
        assert "<code>%s</code>" % module.module in plain
        assert module.reason in plain and module.checked in plain
    assert "addons/l10n_it_edi_website_sale/__manifest__.py" in plain
    data = json.loads(to_json(_document(result)))
    assert [m["module"] for m in data["reclassified_modules"]] == EXPECTED[version]


def test_enterprise_report_keeps_the_estimate_and_lists_them_too(result):
    page = render_html(_document(result), "full", BRANDING)
    assert "OEEL-1 modules treated as Community" in page
    assert DISCLAIMER in page and "turns the indicative effort into a fixed price" in page


def test_no_such_table_when_nothing_is_reclassified(demo_dsns, scan):
    result = scan(demo_dsns["17.0"], exceptions={})
    assert "OEEL-1 modules treated as Community" not in render_html(_document(result), "none")


def _cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "edition_readiness.cli", "scan", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_command_line_on_a_community_database(version, community_dsns, tmp_path):
    # The upgrade part has estimate of its own (see test_upgrade.py); this is about the edition.
    completed = _cli(
        "--dsn", community_dsns[version], "--json", str(tmp_path / "r.json"), "--no-upgrade"
    )
    assert completed.returncode == 0, completed.stderr
    assert "edition: community" in completed.stdout
    assert "Effort estimate: not applicable" in completed.stdout
    assert not HOURS.search(completed.stdout)
    expected = "Treated as Community although licensed OEEL-1: %s" % ", ".join(EXPECTED[version])
    assert expected in completed.stdout


def test_command_line_can_replace_the_table(community_dsns, tmp_path):
    empty = tmp_path / "none.csv"
    empty.write_text(HEADER, encoding="utf-8")
    json_path = tmp_path / "r.json"
    completed = _cli(
        "--dsn",
        community_dsns["17.0"],
        "--json",
        str(json_path),
        "--license-exceptions",
        str(empty),
    )
    assert completed.returncode == 0, completed.stderr
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["overview"]["edition"] == "unclear" and data["reclassified_modules"] == []


def test_command_line_rejects_a_bad_table(community_dsns, tmp_path):
    completed = _cli(
        "--dsn",
        community_dsns["17.0"],
        "--json",
        str(tmp_path / "r.json"),
        "--license-exceptions",
        str(tmp_path / "absent.csv"),
    )
    assert completed.returncode == 1
    assert "Cannot read licence exception file" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_read_only_connection_is_enough(
    community_dsns, mapping, weights, license_exceptions, ce_modules
):
    connection = connect(community_dsns["17.0"])
    try:
        result = run_audit(
            connection.cursor(),
            mapping,
            weights,
            license_exceptions=license_exceptions,
            ce_modules=ce_modules,
        )
    finally:
        connection.close()
    assert result.overview.edition == "community"
