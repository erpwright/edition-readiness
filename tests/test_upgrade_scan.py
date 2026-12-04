"""The upgrade readiness part on the made-up databases, in the result, the JSON and the report.

The data is small and made up here, so that these tests do not depend on what the bundled
lists of OCA modules and renames hold on the day. The list of official Community modules
and the weights are the bundled ones, as in the other snapshots.
"""

import json
import os
import pathlib
import subprocess
import sys

import pytest

from edition_readiness.core import (
    AuditError,
    UpgradeData,
    parse_oca_modules,
    parse_openupgrade_renames,
)
from edition_readiness.report import build_document, render_html, to_json

from .conftest import RecordingCursor, by_name

COMMIT = "0123456789abcdef0123456789abcdef01234567"
BRANDING = {"brand": "Demo", "website": "https://example.test", "email": ""}
GENERATED = "2026-01-01T00:00:00+00:00"
SNAPSHOTS = pathlib.Path(__file__).parent / "snapshots"
SERIES = ("17.0", "18.0", "19.0")


@pytest.fixture(scope="module")
def data():
    oca = {
        "source": "https://example.test/oca",
        "versions": {
            series: {
                "branch": series,
                "fetched": "2026-01-01",
                "repos": {
                    "web": {"commit": COMMIT, "modules": ["web_responsive"]},
                    "tools": {"commit": COMMIT, "modules": ["tool_%s" % series[:2]]},
                },
            }
            for series in SERIES
        },
    }
    renames = {
        "source": "https://example.test/openupgrade",
        "versions": {
            series: {
                "branch": series,
                "commit": COMMIT,
                "commit_date": GENERATED,
                "fetched": "2026-01-01",
                "renamed_modules": {"demo_partner_codes": "demo_partner_ref"}
                if series == "17.0"
                else {},
                "merged_modules": {"demo_term_extra": "account"} if series == "18.0" else {},
            }
            for series in SERIES
        },
    }
    return UpgradeData(
        parse_oca_modules(json.dumps(oca)), parse_openupgrade_renames(json.dumps(renames))
    )


def _document(result):
    return build_document(result, "edition-readiness", "0", GENERATED)


def _groups(result):
    return {m.module: m.group for m in result.upgrade.modules}


# -- on a Community database -------------------------------------------------------------


def test_a_community_database(version, community_dsns, scan, data):
    result = scan(community_dsns[version], upgrade_data=data)
    upgrade = result.upgrade
    target = "%d.0" % (int(version[:2]) + 1)
    assert (upgrade.status, upgrade.source, upgrade.target) == ("ready", version, target)
    assert upgrade.steps == [target] and upgrade.requested_target == ""
    groups = _groups(result)
    assert groups["web_responsive"] == "oca_available"
    assert groups["demo_connector_pro"] == "port"
    assert groups["l10n_demo_custom"] == "port"
    assert groups["base"] == groups["account"] == groups["mail"] == "core"
    if version == "16.0":
        assert groups["demo_partner_codes"] == "renamed"
        assert by_name(upgrade.modules, "module")["demo_partner_codes"].target_module == (
            "demo_partner_ref"
        )
    summary = upgrade.summary
    assert summary["installed_modules"] == result.overview.installed_modules
    assert sum(summary["by_group"].values()) == summary["installed_modules"]
    assert summary["enterprise_modules"] == 0 and summary["by_group"]["enterprise"] == 0
    # No Enterprise module: nothing to estimate for the move, a figure for the upgrade.
    assert result.summary.effort_low_h is None and result.effort["applicable"] is False
    assert upgrade.effort["applicable"] is True
    assert 0 < summary["effort_low_h"] <= summary["effort_high_h"]


def test_the_upgrade_part_is_not_run_without_data(community_dsns, scan):
    upgrade = scan(community_dsns["17.0"]).upgrade
    assert upgrade.status == "not_run" and upgrade.modules == []


# -- on an Enterprise database -------------------------------------------------------------


def test_an_enterprise_database(version, demo_dsns, scan, data):
    result = scan(demo_dsns[version], upgrade_data=data)
    upgrade = result.upgrade
    assert upgrade.status == "ready"
    assert upgrade.summary["enterprise_modules"] == result.summary.enterprise_modules > 0
    groups = _groups(result)
    assert {name for name, group in groups.items() if group == "enterprise"} == {
        m.module for m in result.modules if m.category == "enterprise"
    }
    assert upgrade.effort["note"].startswith("Leaves out the")


def test_the_edition_part_does_not_change(version, demo_dsns, scan, data):
    without = scan(demo_dsns[version])
    with_upgrade = scan(demo_dsns[version], upgrade_data=data)
    for field in (
        "overview",
        "summary",
        "modules",
        "enterprise_applications",
        "removed_models",
        "removed_fields",
        "studio",
        "effort",
        "warnings",
    ):
        assert getattr(without, field) == getattr(with_upgrade, field), field


def test_the_upgrade_part_sends_nothing_more_to_the_database(demo_dsns, scan, data):
    plain, with_upgrade = {}, {}
    scan(demo_dsns["17.0"], wrap=lambda c: plain.setdefault("cursor", RecordingCursor(c)))
    scan(
        demo_dsns["17.0"],
        wrap=lambda c: with_upgrade.setdefault("cursor", RecordingCursor(c)),
        upgrade_data=data,
    )
    assert plain["cursor"].statements == with_upgrade["cursor"].statements


# -- the target -----------------------------------------------------------------------------


def test_a_later_target(community_dsns, scan, data):
    result = scan(community_dsns["17.0"], upgrade_data=data, target="19.0")
    upgrade = result.upgrade
    assert (upgrade.target, upgrade.steps, upgrade.requested_target) == (
        "19.0",
        ["18.0", "19.0"],
        "19.0",
    )
    found = by_name(upgrade.modules, "module")
    assert found["demo_term_extra"].group == "merged"
    assert [(s.version, s.change) for s in found["demo_term_extra"].steps] == [("18.0", "merged")]
    assert any("2 version steps" in line["basis"] for line in upgrade.effort["lines"])


def test_a_target_that_cannot_be_used_fails_before_the_audit(demo_dsns, scan, data):
    normal, failing = {}, {}
    scan(demo_dsns["17.0"], wrap=lambda c: normal.setdefault("cursor", RecordingCursor(c)))
    with pytest.raises(AuditError, match="must be later"):
        scan(
            demo_dsns["17.0"],
            upgrade_data=data,
            target="17.0",
            wrap=lambda c: failing.setdefault("cursor", RecordingCursor(c)),
        )
    assert len(failing["cursor"].statements) < len(normal["cursor"].statements) / 2
    with pytest.raises(AuditError, match="lacks"):
        scan(demo_dsns["17.0"], upgrade_data=data, target="20.0")


def test_a_version_without_a_next_version_in_the_data(scratch_dsn, scan, data):
    from tests.conftest import admin_execute

    admin_execute(
        scratch_dsn, "UPDATE ir_module_module SET latest_version = '19.0.1.3' WHERE name = 'base'"
    )
    upgrade = scan(scratch_dsn, upgrade_data=data).upgrade
    assert upgrade.status == "no_data" and "from 19.0 to 20.0" in upgrade.notes[0]


# -- the JSON ---------------------------------------------------------------------------------


def test_the_json_block(community_dsns, scan, data):
    result = scan(community_dsns["16.0"], upgrade_data=data)
    block = json.loads(to_json(_document(result)))["upgrade"]
    assert set(block) == {
        "status",
        "source",
        "target",
        "requested_target",
        "steps",
        "notes",
        "sources",
        "summary",
        "modules",
        "effort",
    }
    assert set(block["modules"][0]) == {
        "module",
        "title",
        "origin",
        "group",
        "target_module",
        "steps",
        "oca_repositories",
        "source_oca_repositories",
        "effort_group",
        "note",
    }
    assert set(block["sources"]) == {"community", "oca", "openupgrade"}
    assert block["sources"]["openupgrade"]["versions"][0]["commit"] == COMMIT


def test_the_json_snapshot_of_the_upgrade_block(demo_dsns, scan, data):
    """After an intended change: UPDATE_SNAPSHOTS=1 pytest tests/test_upgrade_scan.py"""
    result = scan(demo_dsns["16.0"], upgrade_data=data)
    actual = json.loads(to_json(_document(result)))["upgrade"]
    path = SNAPSHOTS / "upgrade_v16.json"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        path.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8", newline="\n")
    assert path.exists(), "no snapshot; run once with UPDATE_SNAPSHOTS=1"
    assert actual == json.loads(path.read_text(encoding="utf-8"))


# -- the report ------------------------------------------------------------------------------


def _page(result, branding="none"):
    return render_html(_document(result), branding, BRANDING)


def test_the_report_has_a_section_a_line_and_a_data_appendix(community_dsns, scan, data):
    page = _page(scan(community_dsns["16.0"], upgrade_data=data))
    assert 'id="upgrade"' in page and '<li><a href="#upgrade">Upgrade readiness</a></li>' in page
    assert 'class="upgrade-glance"' in page and "Upgrade to Odoo 17.0." in page
    glance = page[page.index('id="summary"') : page.index('id="charts"')]
    assert "upgrade-glance" in glance and "Indicative effort" in glance
    section = page[page.index('id="upgrade"') : page.index('id="appendix"')]
    for text in (
        "Custom and third-party modules to port",
        "Modules to take from OCA",
        "Core Community",
        "Renamed modules",
        "Effort to port",
        "demo_partner_ref",
        "OCA/web",
    ):
        assert text in section, text
    appendix = page[page.index('id="upgrade-data"') :]
    assert "Official Community modules, 17.0" in appendix and "OpenUpgrade, to 17.0" in appendix
    assert COMMIT[:10] in appendix and "Core modules on 17.0" in appendix
    assert "Upgrade readiness looks every installed module up by name" in appendix
    assert "<dt>OpenUpgrade</dt>" in appendix


def test_the_report_without_the_part_is_what_it_was(community_dsns, scan):
    page = _page(scan(community_dsns["16.0"]))
    for text in ('class="upgrade-glance"', 'id="upgrade"', "Upgrade readiness", "OpenUpgrade"):
        assert text not in page, text


def test_a_report_made_before_the_block_existed_still_renders(community_dsns, scan, data):
    document = _document(scan(community_dsns["16.0"], upgrade_data=data))
    del document["upgrade"]
    assert 'id="upgrade"' not in render_html(document, "none", BRANDING)


def test_the_enterprise_report_mentions_what_it_leaves_out(demo_dsns, scan, data):
    page = _page(scan(demo_dsns["17.0"], upgrade_data=data))
    section = page[page.index('id="upgrade"') : page.index('id="appendix"')]
    assert "left out: they are covered by the Enterprise sections" in section
    assert "Enterprise modules are not counted here" in page or "not counted here" in page


def test_a_report_without_a_next_version_says_why(scratch_dsn, scan, data):
    from tests.conftest import admin_execute

    admin_execute(
        scratch_dsn, "UPDATE ir_module_module SET latest_version = '19.0.1.3' WHERE name = 'base'"
    )
    page = _page(scan(scratch_dsn, upgrade_data=data))
    section = page[page.index('id="upgrade"') : page.index('id="appendix"')]
    assert "from 19.0 to 20.0" in section and 'class="upgrade-glance"' not in page


def test_what_the_report_prints_is_escaped(community_dsns, scan, data):
    document = _document(scan(community_dsns["16.0"], upgrade_data=data))
    evil = "<script>alert(1)</script>"
    for module in document["upgrade"]["modules"]:
        module["title"], module["note"] = evil, evil
        module["target_module"] = evil
    document["upgrade"]["notes"].append(evil)
    page = render_html(document, "none", BRANDING)
    assert evil not in page and "<script" not in page
    assert "&lt;script&gt;" in page


def test_the_report_stays_self_contained(community_dsns, scan, data):
    page = _page(scan(community_dsns["16.0"], upgrade_data=data))
    assert "<script" not in page and "http://" not in page.replace("https://example.test", "")
    for forbidden in ('src="', "@import", "url("):
        assert forbidden not in page, forbidden


# -- the command line -------------------------------------------------------------------------


def _cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "edition_readiness.cli", "scan", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_the_command_line_runs_the_part_by_default(version, community_dsns, tmp_path):
    json_path = tmp_path / "r.json"
    completed = _cli("--dsn", community_dsns[version], "--json", str(json_path))
    assert completed.returncode == 0, completed.stderr
    target = "%d.0" % (int(version[:2]) + 1)
    assert "Upgrade readiness, %s to %s:" % (version, target) in completed.stdout
    assert "Indicative upgrade effort:" in completed.stdout
    upgrade = json.loads(json_path.read_text(encoding="utf-8"))["upgrade"]
    assert (upgrade["status"], upgrade["target"]) == ("ready", target)


def test_the_command_line_takes_a_target(community_dsns, tmp_path):
    html_path = tmp_path / "r.html"
    completed = _cli("--dsn", community_dsns["16.0"], "--out", str(html_path), "--target", "18")
    assert completed.returncode == 0, completed.stderr
    assert "Upgrade readiness, 16.0 to 18.0:" in completed.stdout
    assert "Upgrade to Odoo 18.0." in html_path.read_text(encoding="utf-8")


def test_the_command_line_can_leave_the_part_out(community_dsns, tmp_path):
    json_path = tmp_path / "r.json"
    completed = _cli("--dsn", community_dsns["16.0"], "--json", str(json_path), "--no-upgrade")
    assert completed.returncode == 0, completed.stderr
    assert "Upgrade readiness" not in completed.stdout and "Note:" not in completed.stdout
    assert json.loads(json_path.read_text(encoding="utf-8"))["upgrade"]["status"] == "not_run"


@pytest.mark.parametrize(
    "arguments, code, message",
    [
        (("--target", "abc"), 2, "must look like 18.0"),
        (("--target", "18.1"), 2, "must look like 18.0"),
        (("--target", "18", "--no-upgrade"), 2, "not allowed with"),
    ],
)
def test_bad_target_arguments(arguments, code, message):
    completed = _cli("--dsn", "dbname=x", "--out", "x.html", *arguments)
    assert completed.returncode == code, completed.stderr
    assert message in completed.stderr and "Traceback" not in completed.stderr


@pytest.mark.parametrize(
    "target, message",
    [("16.0", "must be later than the version of the database, 16.0"), ("25.0", "lacks")],
)
def test_a_target_the_data_cannot_serve_stops_the_scan(community_dsns, tmp_path, target, message):
    out = tmp_path / "r.html"
    completed = _cli("--dsn", community_dsns["16.0"], "--out", str(out), "--target", target)
    assert completed.returncode == 1
    assert message in completed.stderr and "Traceback" not in completed.stderr
    assert not out.exists()


def test_the_command_line_can_replace_the_data(community_dsns, tmp_path):
    empty = tmp_path / "none.json"
    empty.write_text('{"versions": {}}', encoding="utf-8")
    completed = _cli(
        "--dsn",
        community_dsns["16.0"],
        "--json",
        str(tmp_path / "r.json"),
        "--oca-modules",
        str(empty),
    )
    assert completed.returncode == 0, completed.stderr
    assert "Note: The data does not cover an upgrade from 16.0 to 17.0" in completed.stdout
    assert "the OCA modules for 17.0" in completed.stdout
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    completed = _cli(
        "--dsn",
        community_dsns["16.0"],
        "--json",
        str(tmp_path / "r.json"),
        "--openupgrade-renames",
        str(bad),
    )
    assert completed.returncode == 1
    assert "not valid JSON" in completed.stderr and "Traceback" not in completed.stderr
