"""Where each installed module stands on a later version: the rules, without a database."""

import json

import pytest

from edition_readiness.core import (
    AuditError,
    UpgradeData,
    parse_ce_modules,
    parse_oca_modules,
    parse_openupgrade_renames,
    parse_weights,
    upgrade,
)
from edition_readiness.core.effort import estimate_upgrade, has_upgrade_weights

COMMIT = "0123456789abcdef0123456789abcdef01234567"
CORE_16 = ["base", "web", "sale", "note", "project", "legacy_widget", "legacy_tool", "old_account"]
CORE_17 = ["base", "web", "sale", "project", "project_todo", "account", "shiny"]
CORE_18 = ["base", "web", "sale", "project", "project_todo", "account", "shiny", "account_fresh"]


def _ce():
    return parse_ce_modules(
        json.dumps(
            {
                "source": "https://example.test/odoo",
                "versions": {
                    series: {
                        "branch": series,
                        "commit": COMMIT,
                        "fetched": "2026-01-01",
                        "modules": modules,
                    }
                    for series, modules in (("16.0", CORE_16), ("17.0", CORE_17), ("18.0", CORE_18))
                },
            }
        )
    )


def _oca(**versions):
    return parse_oca_modules(
        json.dumps(
            {
                "source": "https://example.test/oca",
                "versions": {
                    series: {
                        "branch": series,
                        "fetched": "2026-01-01",
                        "repos": {r: {"commit": COMMIT, "modules": m} for r, m in repos.items()},
                    }
                    for series, repos in versions.items()
                },
            }
        )
    )


def _renames(**versions):
    return parse_openupgrade_renames(
        json.dumps(
            {
                "source": "https://example.test/openupgrade",
                "versions": {
                    series: {
                        "branch": series,
                        "commit": COMMIT,
                        "commit_date": "2026-01-01T00:00:00+00:00",
                        "fetched": "2026-01-01",
                        "renamed_modules": changes.get("renamed", {}),
                        "merged_modules": changes.get("merged", {}),
                    }
                    for series, changes in versions.items()
                },
            }
        )
    )


@pytest.fixture
def data():
    return UpgradeData(
        _oca(
            **{
                "16.0": {"web": ["web_responsive", "web_old_oca"], "tools": ["oca_only_16"]},
                "17.0": {
                    "web": ["web_responsive", "legacy_tool", "same_name_as_oca"],
                    "tools": ["oca_renamed_new"],
                },
                "18.0": {"web": ["web_responsive"]},
            }
        ),
        _renames(
            **{
                "17.0": {
                    "renamed": {"note": "project_todo", "oca_renamed_old": "oca_renamed_new"},
                    "merged": {"old_account": "account", "merged_away": "gone_for_good"},
                },
                "18.0": {"renamed": {"account": "account_fresh"}},
            }
        ),
    )


def _info(category, title=""):
    return {"title": title, "category": category}


MODULES = {
    "base": _info("odoo_community"),
    "note": _info("odoo_community", "Notes"),
    "old_account": _info("odoo_community"),
    "legacy_widget": _info("odoo_community"),
    "legacy_tool": _info("odoo_community"),
    "shiny": _info("odoo_community"),
    "web_responsive": _info("oca"),
    "web_old_oca": _info("oca"),
    "oca_only_16": _info("oca"),
    "oca_renamed_old": _info("oca"),
    "same_name_as_oca": _info("custom_or_other"),
    "my_custom": _info("custom_or_other", "Mine"),
    "vendor_pro": _info("third_party_proprietary"),
    "merged_away": _info("custom_or_other"),
    "helpdesk": _info("enterprise"),
}


def _analyse(data, modules=MODULES, source="16.0", target="17.0", requested=None, weights=None):
    weights = weights or _weights()
    return upgrade.analyse(
        modules, set(modules), source, target, requested, _ce(), data, parse_weights(weights)
    )


def _weights(**changes):
    base = {
        "fixed_hours": {"low": 1, "high": 2},
        "ee_application_default_hours": {"low": 1, "high": 2},
        "data_volume_multipliers": [{"max_rows": None, "factor": 1}],
        "studio_item_hours": {
            key: {"low": 1, "high": 2}
            for key in ("model", "field", "view", "action_or_menu", "other")
        },
        "dependent_module_hours": {"low": 1, "high": 2},
        "removed_field_with_data_hours": {"low": 1, "high": 2},
        "upgrade_fixed_hours": {"low": 10, "high": 20},
        "upgrade_module_hours": {
            "core": {"low": 0, "high": 0},
            "renamed_or_merged": {"low": 1, "high": 2},
            "oca_available": {"low": 2, "high": 4},
            "oca_missing": {"low": 4, "high": 8},
            "removed": {"low": 8, "high": 16},
            "port": {"low": 16, "high": 32},
        },
        "upgrade_extra_version_factor": 0.5,
    }
    base.update(changes)
    return base


def _by_module(result):
    return {m.module: m for m in result.modules}


# -- the groups --------------------------------------------------------------------------


def test_every_group(data):
    found = _by_module(_analyse(data))
    groups = {name: item.group for name, item in found.items()}
    assert groups == {
        "base": "core",
        "note": "renamed",
        "old_account": "merged",
        "legacy_widget": "removed",
        "legacy_tool": "removed",
        "shiny": "core",
        "web_responsive": "oca_available",
        "web_old_oca": "oca_missing",
        "oca_only_16": "oca_missing",
        "oca_renamed_old": "renamed",
        "same_name_as_oca": "oca_available",
        "my_custom": "port",
        "vendor_pro": "port",
        "merged_away": "merged",
        "helpdesk": "enterprise",
    }


def test_a_renamed_module_follows_openupgrade(data):
    item = _by_module(_analyse(data))["note"]
    assert item.target_module == "project_todo"
    assert [(s.version, s.change, s.to) for s in item.steps] == [
        ("17.0", "renamed", "project_todo")
    ]
    assert "Renamed to project_todo" in item.note and "core module of 17.0" in item.note
    assert item.effort_group == "renamed_or_merged"


def test_a_merged_module_is_counted_with_what_it_became(data):
    found = _by_module(_analyse(data))
    assert found["old_account"].target_module == "account"
    assert found["old_account"].effort_group == "renamed_or_merged"
    # Merged into a module that is nowhere on the target version: it needs work after all.
    assert found["merged_away"].target_module == "gone_for_good"
    assert "not found in core or on OCA" in found["merged_away"].note
    assert found["merged_away"].effort_group == "port"


def test_a_renamed_oca_module_found_on_oca(data):
    item = _by_module(_analyse(data))["oca_renamed_old"]
    assert item.target_module == "oca_renamed_new"
    assert item.oca_repositories == ["tools"]
    assert "OCA/tools" in item.note and item.effort_group == "renamed_or_merged"


def test_a_module_dropped_from_the_core(data):
    found = _by_module(_analyse(data))
    assert found["legacy_widget"].effort_group == "removed"
    assert "no OCA module of this name" in found["legacy_widget"].note
    # The same name is on OCA for the target version: the cost is that of taking it.
    assert found["legacy_tool"].oca_repositories == ["web"]
    assert found["legacy_tool"].effort_group == "oca_available"
    assert "OCA/web" in found["legacy_tool"].note


def test_an_oca_module_that_is_not_on_the_target_branch(data):
    found = _by_module(_analyse(data))
    assert found["web_old_oca"].source_oca_repositories == ["web"]
    assert "On OCA/web for 16.0, not found on OCA for 17.0" in found["web_old_oca"].note
    assert found["oca_only_16"].source_oca_repositories == ["tools"]


def test_the_name_of_an_oca_module_on_a_custom_module_is_flagged(data):
    found = _by_module(_analyse(data))
    assert "check that it is the same one" in found["same_name_as_oca"].note
    assert "check that it is the same one" not in found["web_responsive"].note


def test_a_core_name_that_was_not_core_before_is_flagged(data):
    modules = dict(MODULES, shiny=_info("custom_or_other"))
    item = _by_module(_analyse(data, modules))["shiny"]
    assert item.group == "core" and "Check that it is the same one" in item.note
    assert not _by_module(_analyse(data))["base"].note


def test_third_party_proprietary_modules_get_their_own_advice(data):
    found = _by_module(_analyse(data))
    assert "publisher" in found["vendor_pro"].note
    assert "publisher" not in found["my_custom"].note


def test_enterprise_modules_are_left_to_the_edition_part(data):
    result = _analyse(data)
    item = _by_module(result)["helpdesk"]
    assert (item.group, item.effort_group, item.target_module) == ("enterprise", "", "")
    assert result.summary["enterprise_modules"] == 1
    assert result.summary["classified_modules"] == len(MODULES) - 1
    assert result.effort["note"].startswith("Leaves out the 1 Enterprise module")


def test_modules_are_sorted_by_group_then_name(data):
    result = _analyse(data)
    order = list(upgrade.GROUPS)
    keys = [(order.index(m.group), m.module) for m in result.modules]
    assert keys == sorted(keys)


def test_the_summary_adds_up(data):
    summary = _analyse(data).summary
    assert sum(summary["by_group"].values()) == summary["installed_modules"] == len(MODULES)
    assert summary["needing_attention"] == len(MODULES) - 1 - summary["by_group"]["core"]
    # Dropped without OCA (1), OCA module missing (2), custom or third party (3: with one
    # merged into nothing).
    assert summary["needing_port"] == 1 + 2 + 3


# -- several versions at once -------------------------------------------------------------


def test_the_changes_of_every_version_in_between_are_followed(data):
    modules = {"note": _info("odoo_community"), "old_account": _info("odoo_community")}
    result = _analyse(data, modules, target="18.0")
    assert result.steps == ["17.0", "18.0"]
    found = _by_module(result)
    assert [(s.version, s.to) for s in found["old_account"].steps] == [
        ("17.0", "account"),
        ("18.0", "account_fresh"),
    ]
    # Merged on the way, then the module it was merged into is renamed: still a merge.
    assert found["old_account"].group == "merged"
    assert found["old_account"].target_module == "account_fresh"
    assert found["note"].group == "renamed" and found["note"].target_module == "project_todo"


def test_the_fixed_part_and_code_work_grow_with_each_version(data):
    modules = {"my_custom": _info("custom_or_other"), "note": _info("odoo_community")}
    one = _analyse(data, modules, target="17.0").effort
    two = _analyse(data, modules, target="18.0").effort
    assert one["total_low_h"] == 10 + 16 + 1 and one["total_high_h"] == 20 + 32 + 2
    # Two steps: the fixed part twice; code work at 1.5, the rename at 1.
    assert two["total_low_h"] == 20 + 16 * 1.5 + 1
    assert two["total_high_h"] == 40 + 32 * 1.5 + 2
    basis = " ".join(line["basis"] for line in two["lines"])
    assert "× 1.5 for 2 version steps" in basis


# -- the choice of the target ---------------------------------------------------------------


def _plan(data, source="16.0", requested=None):
    return upgrade.plan(source, requested, _ce(), data)


def test_the_default_target_is_the_next_major_version(data):
    assert _plan(data) == ("17.0", None)
    assert _plan(data, "17.0") == ("18.0", None)


def test_a_target_that_is_asked_for(data):
    assert _plan(data, requested="18.0") == ("18.0", None)


@pytest.mark.parametrize(
    "requested, message",
    [
        ("16.0", "must be later than the version of the database, 16.0"),
        ("15.0", "must be later"),
        ("nonsense", "must look like 18.0"),
        ("16.2", "must look like 18.0"),
        ("19.0", "lacks the list of official Community modules for 19.0"),
    ],
)
def test_a_target_that_cannot_be_used_is_an_error(data, requested, message):
    with pytest.raises(AuditError, match=message):
        _plan(data, requested=requested)


def test_the_error_names_the_versions_that_are_covered(data):
    with pytest.raises(AuditError, match=r"Versions it covers: 17\.0, 18\.0\."):
        _plan(data, requested="19.0")


def test_without_data_the_part_is_not_run():
    target, early = upgrade.plan("16.0", None, _ce(), None)
    assert target == "" and early.status == "not_run"
    assert early.modules == [] and early.summary == {} and early.effort == {}


def test_a_database_that_is_not_on_a_major_version(data):
    target, early = upgrade.plan("16.2", None, _ce(), data)
    assert target == "" and early.status == "unsupported_source"
    assert "16.2" in early.notes[0]


def test_a_default_target_without_data_is_a_note_not_an_error(data):
    target, early = upgrade.plan("18.0", None, _ce(), data)
    assert target == "" and early.status == "no_data"
    assert "from 18.0 to 19.0" in early.notes[0] and "19.0" in early.notes[0]


# -- the sources and the notes -------------------------------------------------------------


def test_the_sources_are_named(data):
    sources = _analyse(data).sources
    assert [v["version"] for v in sources["community"]["versions"]] == ["16.0", "17.0"]
    assert sources["community"]["versions"][1]["commit"] == COMMIT
    assert [v["version"] for v in sources["oca"]["versions"]] == ["16.0", "17.0"]
    assert sources["oca"]["versions"][1]["modules"] == 4
    changes = sources["openupgrade"]["versions"]
    assert [(v["version"], v["renamed"], v["merged"]) for v in changes] == [("17.0", 2, 2)]


def test_a_young_oca_branch_is_pointed_out(data):
    oca = _oca(
        **{
            "16.0": {"web": ["a%d" % i for i in range(20)]},
            "17.0": {"web": ["a1", "a2"]},
        }
    )
    young = UpgradeData(oca, data.renames)
    notes = _analyse(young).notes
    assert notes == [
        "The OCA branch for 17.0 holds 2 modules, against 20 on the branch for 16.0: many OCA "
        "modules may not have been ported yet."
    ]
    assert _analyse(data).notes == []


def test_no_modules_still_costs_the_fixed_part(data):
    result = _analyse(data, {})
    assert result.summary["classified_modules"] == 0
    assert (result.effort["total_low_h"], result.effort["total_high_h"]) == (10, 20)


# -- the effort -----------------------------------------------------------------------------


def test_old_weights_files_still_load_and_give_no_upgrade_effort(data):
    weights = _weights()
    for key in ("upgrade_fixed_hours", "upgrade_module_hours", "upgrade_extra_version_factor"):
        del weights[key]
    assert not has_upgrade_weights(parse_weights(weights))
    effort = _analyse(data, weights=weights).effort
    assert effort["applicable"] is False and "no upgrade weights" in effort["note"]
    assert effort["total_low_h"] is None and effort["lines"] == []
    assert _analyse(data, weights=weights).summary["effort_low_h"] is None


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"upgrade_extra_version_factor": -1}, "upgrade_extra_version_factor"),
        ({"upgrade_extra_version_factor": "x"}, "upgrade_extra_version_factor"),
        ({"upgrade_fixed_hours": {"low": 5, "high": 1}}, "upgrade_fixed_hours"),
        ({"upgrade_module_hours": []}, "upgrade_module_hours"),
        ({"upgrade_module_hours": {"core": {"low": 0, "high": 0}}}, "upgrade_module_hours.renamed"),
    ],
)
def test_bad_upgrade_weights_are_refused(changes, message):
    with pytest.raises(AuditError, match=message):
        parse_weights(_weights(**changes))


def test_upgrade_weights_must_come_together():
    weights = _weights()
    del weights["upgrade_fixed_hours"]
    with pytest.raises(AuditError, match="must be given together"):
        parse_weights(weights)


def test_the_effort_lines_add_up_to_the_total():
    counts = {"renamed_or_merged": 2, "oca_available": 1, "port": 3}
    estimate = estimate_upgrade(parse_weights(_weights()), counts, 1)
    assert estimate["applicable"] is True
    assert round(sum(line["low_h"] for line in estimate["lines"]), 2) == estimate["total_low_h"]
    assert round(sum(line["high_h"] for line in estimate["lines"]), 2) == estimate["total_high_h"]
    assert estimate["total_low_h"] == 10 + 2 * 1 + 2 + 3 * 16
    assert [line["category"] for line in estimate["lines"]] == ["fixed"] + ["upgrade_modules"] * 3
    assert "Sample weights" in estimate["disclaimer"]


def test_the_bundled_weights_give_an_estimate(weights):
    assert has_upgrade_weights(weights)
    estimate = estimate_upgrade(weights, {"port": 1}, 1)
    assert 0 < estimate["total_low_h"] < estimate["total_high_h"]
    # The weights of the edition part are not touched by the upgrade ones.
    assert weights["fixed_hours"] == {"low": 16, "high": 32}
    assert weights["ee_application_default_hours"] == {"low": 8, "high": 24}
    assert weights["dependent_module_hours"] == {"low": 4, "high": 16}
