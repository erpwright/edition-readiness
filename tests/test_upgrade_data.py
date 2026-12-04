"""The data behind the upgrade readiness part: parsers, the bundled files and what they cover."""

import json
import re

import pytest

from edition_readiness.cli import data_path
from edition_readiness.core import (
    AuditError,
    UpgradeData,
    load_oca_modules,
    load_openupgrade_renames,
    parse_ce_modules,
    parse_oca_modules,
    parse_openupgrade_renames,
)
from edition_readiness.core.upgrade_data import major_of, series_after, steps_between

COMMIT = "0123456789abcdef0123456789abcdef01234567"
DATE = "2026-01-01T00:00:00+00:00"


def oca_text(**versions):
    return json.dumps(
        {
            "source": "https://example.test/oca",
            "versions": {
                series: {"branch": series, "fetched": "2026-01-01", "repos": repos}
                for series, repos in versions.items()
            },
        }
    )


def renames_text(**versions):
    return json.dumps(
        {
            "source": "https://example.test/openupgrade",
            "versions": {
                series: {
                    "branch": series,
                    "commit": COMMIT,
                    "commit_date": DATE,
                    "fetched": "2026-01-01",
                    "renamed_modules": changes.get("renamed", {}),
                    "merged_modules": changes.get("merged", {}),
                }
                for series, changes in versions.items()
            },
        }
    )


def ce_text(*series):
    return json.dumps(
        {
            "source": "https://example.test/odoo",
            "versions": {
                s: {"branch": s, "commit": COMMIT, "fetched": "2026-01-01", "modules": ["base"]}
                for s in series
            },
        }
    )


# -- versions ------------------------------------------------------------------------


def test_major_versions():
    assert major_of("17.0") == 17
    assert major_of("16.2") is None and major_of("") is None and major_of(None) is None
    assert series_after("19.0") == "20.0"
    assert steps_between("16.0", "18.0") == ["17.0", "18.0"]
    assert steps_between("17.0", "18.0") == ["18.0"]
    assert steps_between("17.0", "17.0") == []


# -- the OCA list ---------------------------------------------------------------------


def test_parse_oca_modules():
    text = oca_text(
        **{
            "17.0": {
                "web": {"commit": COMMIT, "modules": ["web_responsive", "web_x"]},
                "server-ux": {"commit": COMMIT, "modules": ["web_x"]},
            }
        }
    )
    entry = parse_oca_modules(chr(0xFEFF) + text)["17.0"]
    assert entry["modules"] == {"web_responsive": ("web",), "web_x": ("server-ux", "web")}
    assert entry["commits"] == {"web": COMMIT, "server-ux": COMMIT}
    assert (entry["source"], entry["branch"], entry["fetched"]) == (
        "https://example.test/oca",
        "17.0",
        "2026-01-01",
    )


def test_an_oca_list_without_versions_finds_nothing():
    assert parse_oca_modules('{"versions": {}}') == {}


@pytest.mark.parametrize(
    "text, message",
    [
        ("nope", "not valid JSON"),
        ("[]", "versions"),
        ('{"versions": []}', "versions"),
        (oca_text(**{"17": {}}), "must look like 17.0"),
        ('{"versions": {"17.0": []}}', '"repos" object'),
        (oca_text(**{"17.0": {"../x": {"modules": []}}}), "not a repository"),
        (oca_text(**{"17.0": {"web": []}}), "not a repository"),
        (oca_text(**{"17.0": {"web": {"commit": "abc", "modules": []}}}), "40 hexadecimal"),
        (oca_text(**{"17.0": {"web": {"commit": COMMIT, "modules": "x"}}}), "list of modules"),
        (oca_text(**{"17.0": {"web": {"commit": COMMIT, "modules": ["Bad Name"]}}}), "module name"),
    ],
)
def test_a_bad_oca_list_is_refused(text, message):
    with pytest.raises(AuditError, match=message):
        parse_oca_modules(text)


# -- the renames ----------------------------------------------------------------------


def test_parse_openupgrade_renames():
    text = renames_text(**{"17.0": {"renamed": {"a": "b"}, "merged": {"c": "d"}}})
    entry = parse_openupgrade_renames(text)["17.0"]
    assert entry["renamed"] == {"a": "b"} and entry["merged"] == {"c": "d"}
    assert (entry["commit"], entry["commit_date"], entry["fetched"]) == (COMMIT, DATE, "2026-01-01")
    assert entry["source"] == "https://example.test/openupgrade"


@pytest.mark.parametrize(
    "text, message",
    [
        ("nope", "not valid JSON"),
        ('{"versions": []}', "versions"),
        (renames_text(**{"17": {}}), "must look like 17.0"),
        ('{"versions": {"17.0": []}}', "needs an object"),
        ('{"versions": {"17.0": {"renamed_modules": {}}}}', "merged_modules as an object"),
        (renames_text(**{"17.0": {"renamed": {"A": "b"}}}), "not a module name"),
        (
            '{"versions": {"17.0": {"renamed_modules": {"a": 1}, "merged_modules": {}}}}',
            "not a pair of names",
        ),
    ],
)
def test_bad_renames_are_refused(text, message):
    with pytest.raises(AuditError, match=message):
        parse_openupgrade_renames(text)


def test_files_that_cannot_be_read(tmp_path):
    for load in (load_oca_modules, load_openupgrade_renames):
        with pytest.raises(AuditError, match="Cannot read"):
            load(str(tmp_path / "absent.json"))


# -- what the data covers --------------------------------------------------------------


def _data(oca, renames):
    return UpgradeData(
        parse_oca_modules(
            oca_text(**{s: {"web": {"commit": COMMIT, "modules": ["a"]}} for s in oca})
        ),
        parse_openupgrade_renames(renames_text(**{s: {} for s in renames})),
    )


def test_what_is_missing_for_an_upgrade():
    data = _data(["17.0", "18.0"], ["17.0"])
    ce = parse_ce_modules(ce_text("16.0", "17.0", "18.0"))
    assert data.missing("16.0", "17.0", ce) == []
    assert data.missing("16.0", "18.0", ce) == ["the OpenUpgrade renames and merges for 18.0"]
    assert data.missing("16.0", "19.0", ce) == [
        "the list of official Community modules for 19.0",
        "the OCA modules for 19.0",
        "the OpenUpgrade renames and merges for 18.0",
        "the OpenUpgrade renames and merges for 19.0",
    ]
    assert data.missing("15.0", "17.0", ce) == [
        "the list of official Community modules for 15.0",
        "the OpenUpgrade renames and merges for 16.0",
    ]


def test_the_targets_are_the_versions_the_data_covers_completely():
    data = _data(["17.0", "18.0", "19.0"], ["17.0", "18.0"])
    ce = parse_ce_modules(ce_text("16.0", "17.0", "18.0", "19.0"))
    assert data.targets("16.0", ce) == ["17.0", "18.0"]
    assert data.targets("17.0", ce) == ["18.0"]
    assert data.targets("18.0", ce) == []
    assert data.targets("16.2", ce) == []


# -- the bundled files --------------------------------------------------------------------


@pytest.fixture(scope="module")
def oca():
    return load_oca_modules(data_path("oca_modules.json"))


@pytest.fixture(scope="module")
def renames():
    return load_openupgrade_renames(data_path("openupgrade_renames.json"))


def test_bundled_oca_list(oca):
    assert sorted(oca) == ["16.0", "17.0", "18.0", "19.0", "20.0"]
    for series, entry in oca.items():
        assert entry["source"] == "https://github.com/OCA"
        assert entry["branch"] == series
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["fetched"])
        assert all(re.fullmatch(r"[0-9a-f]{40}", c) for c in entry["commits"].values()), series
        assert len(entry["commits"]) > 30, series
    for series in ("16.0", "17.0", "18.0", "19.0"):
        assert len(oca[series]["modules"]) > 1000, series
        assert {"web_responsive", "partner_firstname", "account_move_name_sequence"} & set(
            oca[series]["modules"]
        )


def test_bundled_oca_list_holds_only_modules_of_oca_repositories(oca):
    for entry in oca.values():
        assert "OCB" not in entry["commits"] and "OpenUpgrade" not in entry["commits"]
        assert "base" not in entry["modules"] and "sale" not in entry["modules"]


def test_bundled_oca_list_is_sorted_and_without_duplicates():
    with open(data_path("oca_modules.json"), encoding="utf-8") as handle:
        data = json.load(handle)
    for series, entry in data["versions"].items():
        assert list(entry["repos"]) == sorted(entry["repos"]), series
        for repository, content in entry["repos"].items():
            modules = content["modules"]
            assert modules and modules == sorted(set(modules)), (series, repository)


def test_bundled_renames(renames):
    assert sorted(renames) == ["17.0", "18.0", "19.0", "20.0"]
    for series, entry in renames.items():
        assert entry["source"] == "https://github.com/OCA/OpenUpgrade"
        assert entry["branch"] == series
        assert re.fullmatch(r"[0-9a-f]{40}", entry["commit"])
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T[\d:]{8}\+00:00", entry["commit_date"])
        assert entry["renamed"] and entry["merged"]
        assert all(old != new for old, new in {**entry["renamed"], **entry["merged"]}.items())
    # Facts that OpenUpgrade records and that the upgrade section relies on.
    assert renames["17.0"]["renamed"]["note"] == "project_todo"
    assert renames["17.0"]["merged"]["website_sale_digital"] == "website_sale"
    assert renames["19.0"]["merged"]["web_editor"] == "html_editor"


def test_the_bundled_data_covers_the_next_version_of_16_and_17(oca, renames, ce_modules):
    data = UpgradeData(oca, renames)
    assert data.targets("16.0", ce_modules) == ["17.0", "18.0", "19.0", "20.0"]
    assert data.targets("17.0", ce_modules) == ["18.0", "19.0", "20.0"]
    assert data.targets("19.0", ce_modules) == ["20.0"]
    assert data.targets("20.0", ce_modules) == []


def test_the_bundled_data_agree_with_each_other(oca, renames, ce_modules):
    """Every official module of a version is accounted for on the next one.

    A list that was cut short, or taken from the wrong branch, would show here as modules
    that are neither on the next version nor renamed, merged or dropped.
    """
    from edition_readiness.core import parse_weights, upgrade

    with open(data_path("effort_weights.json"), encoding="utf-8") as handle:
        weights = parse_weights(json.load(handle))
    data = UpgradeData(oca, renames)
    for source, target in (("16.0", "17.0"), ("17.0", "18.0"), ("18.0", "19.0"), ("19.0", "20.0")):
        names = sorted(ce_modules[source]["modules"])
        modules = {name: {"title": "", "category": "odoo_community"} for name in names}
        result = upgrade.analyse(
            modules, set(names), source, target, target, ce_modules, data, weights
        )
        groups = {}
        for module in result.modules:
            groups.setdefault(module.group, []).append(module.module)
        assert set(groups) <= {"core", "renamed", "merged", "removed"}, (source, groups.keys())
        assert len(groups["core"]) > 0.85 * len(names), (source, target)
        assert result.status == "ready", source
        # The one note allowed: a young OCA branch holds few modules (20.0 at the time).
        assert all("OCA branch" in note for note in result.notes), (source, result.notes)
    # The best known renames and merges of the first step.
    first = upgrade.analyse(
        {"note": {"title": "", "category": "odoo_community"}},
        {"note"},
        "16.0",
        "17.0",
        "17.0",
        ce_modules,
        data,
        weights,
    )
    assert [(m.group, m.target_module) for m in first.modules] == [("renamed", "project_todo")]
