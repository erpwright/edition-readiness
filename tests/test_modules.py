"""Classification, the dependency graph and the removal set."""

import pytest

from edition_readiness.core.audit import series_of
from edition_readiness.core.db import translated_text
from edition_readiness.core.modules import (
    chain_to,
    classify,
    dependents_of,
    reachable,
    related_applications,
)

from .conftest import admin_execute, by_name

OCA = "Demo, Odoo Community Association (OCA)"


@pytest.mark.parametrize(
    "license_name, author, expected",
    [
        ("OEEL-1", "Odoo S.A.", "enterprise"),  # the licence wins over the author
        ("OEEL-1", "Anyone", "enterprise"),
        ("LGPL-3", "Odoo S.A.", "odoo_community"),
        ("LGPL-3", "Odoo S.A., " + OCA, "odoo_community"),  # order of the rules
        ("AGPL-3", OCA, "oca"),
        ("OPL-1", OCA, "oca"),
        ("OPL-1", "Demo Co", "third_party_proprietary"),
        ("LGPL-3", "Demo Co", "custom_or_other"),
        (None, None, "custom_or_other"),
    ],
)
def test_classify(license_name, author, expected):
    assert classify(license_name, author) == expected


@pytest.mark.parametrize(
    "version, expected",
    [("16.0.1.3", "16.0"), ("17.0.1.3", "17.0"), ("saas~16.3.1.3", "16.3"), ("", "")],
)
def test_series_of(version, expected):
    assert series_of(version) == expected


def test_translated_text_jsonb_prefers_english_then_first_key():
    assert translated_text({"fr_FR": "Billet", "en_US": "Ticket"}, "jsonb") == "Ticket"
    assert translated_text({"fr_FR": "Billet"}, "jsonb") == "Billet"
    assert translated_text('{"en_US": "Ticket"}', "jsonb") == "Ticket"
    assert translated_text({}, "jsonb") == ""
    assert translated_text(None, "jsonb") == ""


def test_translated_text_leaves_plain_text_columns_alone():
    # Versions before 16 store text, which may look like JSON by accident.
    assert translated_text('{"en_US": "x"}', "character varying") == '{"en_US": "x"}'
    assert translated_text("Ticket", "text") == "Ticket"


GRAPH = {
    "base": [],
    "ee_app": ["base"],
    "ee_other_app": ["base"],
    "ee_bridge": ["ee_other_app", "ee_app"],
    "ee_app_extra": ["ee_bridge"],
    "custom": ["ee_bridge"],
    "custom_of_custom": ["custom"],
    "unrelated": ["base"],
    "cycle_a": ["cycle_b"],
    "cycle_b": ["cycle_a"],
}


def test_reachable_is_transitive_and_survives_cycles():
    assert set(reachable("custom_of_custom", GRAPH)) == {
        "custom",
        "ee_bridge",
        "ee_app",
        "ee_other_app",
        "base",
    }
    assert set(reachable("cycle_a", GRAPH)) == {"cycle_b"}


def test_chain_is_a_shortest_path():
    targets = {"ee_bridge", "ee_app"}
    assert chain_to("custom_of_custom", targets, GRAPH) == [
        "custom_of_custom",
        "custom",
        "ee_bridge",
    ]
    assert chain_to("unrelated", targets, GRAPH) is None


def test_dependents_include_indirect_ones_only_when_they_reach_enterprise():
    enterprise = {"ee_app", "ee_other_app", "ee_bridge", "ee_app_extra"}
    modules = dict.fromkeys(GRAPH)
    assert sorted(dependents_of(enterprise, modules, GRAPH)) == ["custom", "custom_of_custom"]


def test_primary_application_is_nearest_then_name_prefix_then_alphabetical():
    applications = {"ee_app", "ee_other_app"}
    # Both are one step away; neither prefixes the name, so alphabetical.
    assert related_applications("ee_bridge", applications, GRAPH) == ["ee_app", "ee_other_app"]
    graph = {"zeta_bridge": ["alpha", "zeta"], "alpha": [], "zeta": []}
    assert related_applications("zeta_bridge", {"alpha", "zeta"}, graph) == ["zeta", "alpha"]
    # Distance comes before the prefix.
    graph = {"zeta_bridge": ["alpha", "middle"], "middle": ["zeta"], "alpha": [], "zeta": []}
    assert related_applications("zeta_bridge", {"alpha", "zeta"}, graph) == ["alpha", "zeta"]


def test_overview(version, result):
    overview = result.overview
    assert overview.series == version
    assert overview.base_version == version + ".1.3"
    assert overview.edition == "enterprise"
    assert overview.enterprise_license_installed is True
    assert overview.web_enterprise_installed is True
    # Version 16 has one Community module licensed OEEL-1, version 17 has two.
    licensed_community = {"16.0": 1, "17.0": 2}[version]
    assert overview.installed_modules == 23 + licensed_community
    assert overview.modules_by_category == {
        "enterprise": 11,
        "odoo_community": 7 + licensed_community,
        "oca": 1,
        "third_party_proprietary": 1,
        "custom_or_other": 3,
    }


def test_installed_states_and_bookkeeping_modules(result):
    modules = by_name(result.modules)
    assert "documents_account" in modules, "state 'to upgrade' counts as installed"
    assert "planning" not in modules, "uninstalled modules are ignored"
    assert "studio_customization" not in modules


def test_enterprise_applications_and_technical_modules(result):
    assert [a.module for a in result.enterprise_applications] == [
        "account_accountant",
        "documents",
        "helpdesk",
        "sale_subscription",
        "web_studio",
    ]
    related = {t.module: t.related_applications for t in result.enterprise_technical_modules}
    assert related == {
        "account_reports": ["account_accountant"],
        "documents_account": ["documents", "account_accountant"],
        "helpdesk_sale_subscription": ["helpdesk", "sale_subscription"],
        "stock_barcode": [],
        "web_enterprise": [],
        "web_gantt": [],
    }
    assert result.summary.enterprise_modules == 11
    assert result.summary.enterprise_technical_modules == 6


def test_applications_with_data(result):
    with_data = {a.module for a in result.enterprise_applications if a.has_data}
    assert with_data == {"documents", "helpdesk", "sale_subscription"}
    assert result.summary.enterprise_applications_with_data == 3
    # An application that only has what modules installed and default values is not one.
    stored = {a.module for a in result.enterprise_applications if a.has_stored_data}
    assert stored == with_data | {"account_accountant"}
    assert result.summary.enterprise_applications_with_stored_data == 4


def test_application_data_footprints(result):
    apps = by_name(result.enterprise_applications)
    documents = apps["documents"].data
    assert (documents.records, documents.user_records) == (458, 455)
    assert (documents.attachments, documents.messages) == (450, 60)
    assert documents.removed_fields_with_data == 2  # one of them via its bridge module
    helpdesk = apps["helpdesk"].data
    assert (helpdesk.models_with_data, helpdesk.models_with_stored_data) == (1, 3)
    assert (helpdesk.records, helpdesk.user_records) == (328, 320)
    # An application whose only data is a field on a remaining model still counts.
    subscription = apps["sale_subscription"].data
    assert subscription.removed_fields_with_data == 1
    # Installed but unused: records of its own and two columns that a default value fills.
    unused = apps["account_accountant"].data
    assert (unused.records, unused.user_records, unused.models_with_data) == (2, 0, 0)
    assert (unused.removed_fields_with_data, unused.removed_fields_with_stored_data) == (0, 2)
    assert not unused.has_data and unused.has_stored_data and not unused.unverified


def test_dependent_modules(result):
    dependents = by_name(result.dependent_modules)
    assert sorted(dependents) == ["demo_helpdesk_extra", "demo_reporting"]
    assert dependents["demo_helpdesk_extra"].direct is True
    assert dependents["demo_helpdesk_extra"].chain == ["demo_helpdesk_extra", "helpdesk"]
    assert dependents["demo_reporting"].direct is False
    assert dependents["demo_reporting"].chain == [
        "demo_reporting",
        "demo_helpdesk_extra",
        "helpdesk",
    ]


def test_translated_title_without_english(result):
    assert by_name(result.modules)["demo_partner_codes"].title.startswith("Codes partenaires")


def test_unlinked_technical_module_with_data_is_pointed_out(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "CREATE TABLE demo_gantt_layout (id serial PRIMARY KEY)",
        "INSERT INTO demo_gantt_layout SELECT generate_series(1, 3)",
        "INSERT INTO ir_model (model, name, state, transient) VALUES "
        "('demo.gantt.layout', '{\"en_US\": \"Layout\"}', 'base', false)",
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT 'web_gantt', "
        "'model_demo_gantt_layout', 'ir.model', id FROM ir_model "
        "WHERE model = 'demo.gantt.layout'",
    )
    result = scan(scratch_dsn)
    gantt = by_name(result.enterprise_technical_modules)["web_gantt"]
    assert gantt.has_data and gantt.primary_application is None
    assert result.summary.enterprise_applications_with_data == 3
    assert any("web_gantt" in warning for warning in result.warnings)


def test_community_database(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "UPDATE ir_module_module SET state = 'uninstalled' WHERE license = 'OEEL-1'",
        "UPDATE ir_module_module SET state = 'uninstalled' "
        "WHERE name IN ('demo_helpdesk_extra', 'demo_reporting', 'studio_customization')",
    )
    result = scan(scratch_dsn)
    assert result.overview.edition == "community"
    assert result.summary.enterprise_modules == 0
    assert result.dependent_modules == []
    assert result.removed_models == [] and result.removed_fields == []
    assert result.effort["lines"] == [] and result.summary.effort_high_h is None


def test_lone_licensed_module_is_not_called_enterprise(scratch_dsn, scan):
    """A module declaring OEEL-1 that no exception covers, and nothing else of Enterprise."""
    admin_execute(
        scratch_dsn,
        "UPDATE ir_module_module SET state = 'uninstalled' "
        "WHERE license = 'OEEL-1' AND name <> 'web_gantt'",
    )
    result = scan(scratch_dsn)
    assert result.overview.edition == "unclear"
    assert result.overview.enterprise_license_installed is True
    assert result.overview.web_enterprise_installed is False
    assert any("web_gantt" in w and "do not match the list" in w for w in result.warnings)


def test_untested_version_is_flagged(scratch_dsn, scan):
    admin_execute(
        scratch_dsn, "UPDATE ir_module_module SET latest_version = '15.0.1.3' WHERE name = 'base'"
    )
    assert any("15.0 has not been tested" in w for w in scan(scratch_dsn).warnings)
