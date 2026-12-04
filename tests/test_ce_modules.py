"""The list of modules of the official Community source, and the class it gives."""

import json
import re
import subprocess
import sys

import pytest

from edition_readiness.cli import data_path
from edition_readiness.core import AuditError, load_ce_modules, parse_ce_modules
from edition_readiness.core.modules import apply_ce_modules, classify
from edition_readiness.report import build_document, render_html

from .conftest import VERSIONS, admin_execute, by_name
from .fixtures.demo_db import NOT_OFFICIAL_LOOK_ALIKE, OFFICIAL_OTHER_AUTHOR

COMMIT = "0123456789abcdef0123456789abcdef01234567"
ENTRY = {"branch": "17.0", "commit": COMMIT, "fetched": "2026-01-01", "modules": ["base", "sale"]}
BRANDING = {"brand": "Demo", "website": "https://example.test", "email": ""}
OFFICIAL_NAMES = sorted(OFFICIAL_OTHER_AUTHOR)


def _text(**versions):
    return json.dumps({"source": "https://example.test/repo", "versions": versions})


# -- the data ------------------------------------------------------------------------


def test_bundled_list(ce_modules):
    assert sorted(ce_modules) == ["16.0", "17.0", "18.0", "19.0", "20.0"]
    for series, entry in ce_modules.items():
        assert entry["source"] == "https://github.com/odoo/odoo"
        assert entry["branch"] == series
        assert re.fullmatch(r"[0-9a-f]{40}", entry["commit"])
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["fetched"])
        assert len(entry["modules"]) > 500
        assert {"base", "web", "mail", "sale", "account", "stock", "project", "l10n_it"} <= (
            entry["modules"]
        )


def test_bundled_list_is_sorted_and_without_duplicates():
    with open(data_path("ce_modules.json"), encoding="utf-8") as handle:
        data = json.load(handle)
    for series, entry in data["versions"].items():
        assert entry["modules"] == sorted(set(entry["modules"])), series


def test_bundled_list_knows_what_the_exceptions_say(ce_modules, license_exceptions):
    """A module declaring OEEL-1 that is Community must be in the Community source."""
    for module, series in license_exceptions:
        assert module in ce_modules[series]["modules"], (module, series)
    assert "account_payment_term" not in ce_modules["16.0"]["modules"]
    assert "account_payment_term" in ce_modules["17.0"]["modules"]


def test_no_enterprise_application_is_listed_as_community(ce_modules):
    from edition_readiness.cli import data_path as path
    from edition_readiness.core import load_mapping

    enterprise = {module for module, _version in load_mapping(path("ee_ce_map.csv"))}
    for series, entry in ce_modules.items():
        assert not enterprise & entry["modules"], series


# -- the loader ----------------------------------------------------------------------


def test_parse_and_byte_order_mark(tmp_path):
    path = tmp_path / "list.json"
    path.write_text(_text(**{"17.0": ENTRY}), encoding="utf-8-sig")
    entry = load_ce_modules(str(path))["17.0"]
    assert entry["modules"] == frozenset({"base", "sale"})
    assert (entry["source"], entry["branch"], entry["commit"]) == (
        "https://example.test/repo",
        "17.0",
        COMMIT,
    )


def test_a_list_without_versions_recognises_nothing():
    assert parse_ce_modules('{"versions": {}}') == {}


@pytest.mark.parametrize(
    "text, message",
    [
        ("not json", "not valid JSON"),
        ("[]", "versions"),
        ('{"versions": []}', "versions"),
        (_text(**{"17": ENTRY}), "must look like 17.0"),
        (_text(**{"17.0": dict(ENTRY, modules=[])}), "non-empty list"),
        (_text(**{"17.0": dict(ENTRY, modules=["base", "base"])}), "listed twice"),
        (_text(**{"17.0": dict(ENTRY, modules=["Base"])}), "not a module name"),
        (_text(**{"17.0": dict(ENTRY, modules=["../x"])}), "not a module name"),
        (_text(**{"17.0": dict(ENTRY, commit="abc")}), "40 hexadecimal"),
    ],
)
def test_invalid_lists_are_rejected(text, message):
    with pytest.raises(AuditError, match=message):
        parse_ce_modules(text)


def test_missing_file(tmp_path):
    with pytest.raises(AuditError, match="Cannot read official module list"):
        load_ce_modules(str(tmp_path / "absent.json"))


# -- the classes -----------------------------------------------------------------------


def _module(license_name, author, name="x"):
    return {"license": license_name, "category": classify(license_name, author), "name": name}


def test_a_listed_name_is_community_whatever_the_author_says():
    modules = {
        "l10n_ar": _module("LGPL-3", "ADHOC SA"),  # author of a localisation
        "l10n_xx": _module("LGPL-3", "OCA, Odoo Community Association (OCA)"),  # name clash
        "l10n_yy": _module("OPL-1", "Demo Co"),
        "l10n_zz": _module("LGPL-3", None),
        "base": _module("LGPL-3", "Odoo S.A."),  # already Community
    }
    names = {"l10n_ar", "l10n_xx", "l10n_yy", "l10n_zz", "base"}
    assert apply_ce_modules(modules, names) == ["l10n_ar", "l10n_xx", "l10n_yy", "l10n_zz"]
    assert {m["category"] for m in modules.values()} == {"odoo_community"}


def test_a_licensed_enterprise_module_is_not_recognised_by_name():
    modules = {"account_payment_term": _module("OEEL-1", "Odoo S.A.")}
    assert apply_ce_modules(modules, {"account_payment_term"}) == []
    assert modules["account_payment_term"]["category"] == "enterprise"


def test_names_outside_the_list_follow_the_other_rules():
    modules = {
        "theme_by_odoo": _module("LGPL-3", "Odoo S.A."),  # the author is a fallback
        "oca_module": _module("AGPL-3", "Someone, Odoo Community Association (OCA)"),
        "vendor_module": _module("OPL-1", "Demo Co"),
        "custom_module": _module("LGPL-3", "Odoo SA"),  # no dots: not Odoo S.A.
    }
    assert apply_ce_modules(modules, {"base"}) == []
    assert {n: m["category"] for n, m in modules.items()} == {
        "theme_by_odoo": "odoo_community",
        "oca_module": "oca",
        "vendor_module": "third_party_proprietary",
        "custom_module": "custom_or_other",
    }


# -- a Community database --------------------------------------------------------------


def _categories(result):
    return {m.module: m.category for m in result.modules}


def test_official_localisations_are_not_custom(version, community_dsns, scan):
    result = scan(community_dsns[version])
    categories = _categories(result)
    for name in OFFICIAL_NAMES:
        assert categories[name] == "odoo_community", name
    # The look-alike is not in the official source: "Odoo SA" is not "Odoo S.A.".
    assert categories[NOT_OFFICIAL_LOOK_ALIKE[0]] == "custom_or_other"
    assert categories["demo_term_extra"] == "custom_or_other"
    # The look-alike, a custom module on a licensed one, and a custom module with a
    # French-only title: nothing else.
    assert result.overview.modules_by_category["custom_or_other"] == 3


def test_the_report_says_what_was_recognised(version, community_dsns, scan, ce_modules):
    result = scan(community_dsns[version])
    listing = result.ce_module_list
    entry = ce_modules[version]
    assert listing == {
        "available": True,
        "series": version,
        "source": entry["source"],
        "branch": entry["branch"],
        "commit": entry["commit"],
        "fetched": entry["fetched"],
        "listed_modules": len(entry["modules"]),
        "recognised_by_name": OFFICIAL_NAMES,
    }
    document = build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    page = render_html(document, "none", BRANDING)
    summary = page[page.index('id="scan-details"') : page.index('id="method"')]
    assert "Recognised as Odoo Community by name, although their author is not Odoo S.A.: " in (
        summary
    )
    assert ", ".join(OFFICIAL_NAMES) in summary
    assert "commit %s" % entry["commit"][:10] in summary and entry["fetched"] in summary
    assert "List of official Community modules" in summary


def test_without_the_list_localisations_look_custom_again(version, community_dsns, scan):
    result = scan(community_dsns[version], official={})
    categories = _categories(result)
    assert {categories[name] for name in OFFICIAL_NAMES} == {"custom_or_other"}
    assert result.overview.modules_by_category["custom_or_other"] == 3 + len(OFFICIAL_NAMES)
    assert result.ce_module_list["available"] is False
    assert result.ce_module_list["recognised_by_name"] == []
    document = build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    assert "none for this version" in render_html(document, "none", BRANDING)


def test_a_version_the_list_does_not_cover_uses_the_author(scratch_dsn, scan, ce_modules):
    admin_execute(
        scratch_dsn, "UPDATE ir_module_module SET latest_version = '15.0.1.3' WHERE name = 'base'"
    )
    result = scan(scratch_dsn)
    assert result.ce_module_list["available"] is False
    assert result.ce_module_list["series"] == "15.0"


def test_the_list_never_changes_what_is_enterprise(version, demo_dsns, scan):
    with_list = scan(demo_dsns[version])
    without = scan(demo_dsns[version], official={})
    assert with_list.summary.to_dict() == without.summary.to_dict()
    assert with_list.overview.edition == without.overview.edition == "enterprise"


# -- the command line ------------------------------------------------------------------


def _cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "edition_readiness.cli", "scan", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_command_line_can_replace_the_list(community_dsns, tmp_path):
    empty = tmp_path / "none.json"
    empty.write_text('{"versions": {}}', encoding="utf-8")
    json_path = tmp_path / "r.json"
    completed = _cli(
        "--dsn", community_dsns["17.0"], "--json", str(json_path), "--ce-modules", str(empty)
    )
    assert completed.returncode == 0, completed.stderr
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["ce_module_list"]["available"] is False


def test_command_line_rejects_a_bad_list(community_dsns, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    completed = _cli(
        "--dsn",
        community_dsns["17.0"],
        "--json",
        str(tmp_path / "r.json"),
        "--ce-modules",
        str(bad),
    )
    assert completed.returncode == 1
    assert "not valid JSON" in completed.stderr and "Traceback" not in completed.stderr


def test_the_list_cannot_be_left_out_by_accident(weights, license_exceptions):
    from edition_readiness.core import run_audit

    with pytest.raises(TypeError, match="ce_modules"):
        run_audit(None, {}, weights, license_exceptions=license_exceptions)


def test_every_demo_version_has_a_list_entry(ce_modules):
    assert set(VERSIONS) <= set(ce_modules)
    assert by_name  # imported for the helpers above
