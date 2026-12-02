"""What counts as data: user records, and values that are set."""

import pytest

from edition_readiness.core.counting import filled_predicate
from edition_readiness.report import build_document, render_html

from .conftest import admin_execute, by_name

BRANDING = {"brand": "Demo", "website": "https://example.test", "email": ""}
Q = '"c"'


def _models(result):
    return by_name(result.removed_models, "model")


def _fields(result):
    return {"%s.%s" % (f.model, f.field): f for f in result.removed_fields}


def _apps(result):
    return by_name(result.enterprise_applications)


# -- which values are set ------------------------------------------------------------


@pytest.mark.parametrize(
    "field_type, column_type, expected",
    [
        ("boolean", "boolean", '"c" IS TRUE'),
        ("integer", "integer", '"c" <> 0'),
        ("integer", "bigint", '"c" <> 0'),
        ("float", "double precision", '"c" <> 0'),
        ("monetary", "numeric", '"c" <> 0'),
        ("char", "character varying", "\"c\" <> ''"),
        ("text", "text", "\"c\" <> ''"),
        ("html", "text", "\"c\" <> ''"),
        ("selection", "character varying", "\"c\" <> ''"),
        # Anything else, or a column of an unexpected type, only has to be not NULL.
        ("char", "jsonb", '"c" IS NOT NULL'),  # translated text from version 16
        ("boolean", "integer", '"c" IS NOT NULL'),
        ("many2one", "integer", '"c" IS NOT NULL'),
        ("date", "date", '"c" IS NOT NULL'),
        ("binary", "bytea", '"c" IS NOT NULL'),
        ("integer", None, '"c" IS NOT NULL'),
    ],
)
def test_filled_predicate(field_type, column_type, expected):
    assert filled_predicate(field_type, column_type, Q) == expected


def test_values_that_are_set(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "UPDATE account_move SET accountant_locked = true WHERE id <= 3",
        "UPDATE account_move SET accountant_weight = 5 WHERE id <= 2",
        "UPDATE sale_order SET subscription_end_reason = '' WHERE id <= 10",
        "UPDATE sale_order SET subscription_end_reason = 'x' WHERE id BETWEEN 11 AND 14",
    )
    result = scan(scratch_dsn)
    fields = _fields(result)
    locked = fields["account.move.accountant_locked"]
    assert (locked.values.value, locked.filled_values.value) == (100, 3)
    weight = fields["account.move.accountant_weight"]
    assert (weight.values.value, weight.filled_values.value) == (100, 2)
    # An empty string is a value, but not one that is set.
    reason = fields["sale.order.subscription_end_reason"]
    assert (reason.values.value, reason.filled_values.value) == (14, 4)
    # One checked box is enough for the application to be in use.
    assert _apps(result)["account_accountant"].has_data
    assert result.summary.enterprise_applications_with_data == 4
    assert result.summary.removed_fields_with_data == 7
    assert result.summary.removed_fields_with_stored_data == 7  # the same seven fields


def test_only_empty_strings_do_not_count(scratch_dsn, scan):
    admin_execute(scratch_dsn, "UPDATE sale_order SET subscription_state = ''")
    result = scan(scratch_dsn)
    state = _fields(result)["sale.order.subscription_state"]
    assert (state.values.value, state.filled_values.value, state.has_data) == (600, 0, False)
    assert state.has_stored_data
    # The application still has data: a plan that a person made.
    assert _apps(result)["sale_subscription"].has_data


# -- which records count ---------------------------------------------------------------


def test_records_by_who_owns_their_identifier(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        # A module in state "to upgrade" is installed: its records are installed by it.
        "INSERT INTO ir_model_data (module, name, model, res_id) "
        "VALUES ('documents_account', 'tag_seven', 'documents.tag', 7)",
        # Studio made this one: it is user data, even for a record that was shipped.
        "DELETE FROM ir_model_data WHERE model = 'helpdesk.team' AND res_id = 1",
        "INSERT INTO ir_model_data (module, name, model, res_id) "
        "VALUES ('studio_customization', 'sentinel_team', 'helpdesk.team', 1)",
        # Two identifiers for one record are still one record.
        "INSERT INTO ir_model_data (module, name, model, res_id) "
        "VALUES ('documents_account', 'tag_one_again', 'documents.tag', 1)",
    )
    result = scan(scratch_dsn)
    assert _models(result)["documents.tag"].user_rows.value == 4  # 5 - tag 7
    assert _models(result)["helpdesk.team"].user_rows.value == 1  # team 1 is Studio's
    assert _models(result)["documents.tag"].rows.value == 8


def test_records_installed_by_modules_are_shown_next_to_the_total(result):
    stage = _models(result)["helpdesk.stage"]
    assert (stage.rows.value, stage.user_rows.value) == (5, 0)
    assert (stage.has_data, stage.has_stored_data) == (False, True)
    assert result.summary.records_in_removed_models == 817
    assert result.summary.user_records_in_removed_models == 798


def test_table_without_an_id_cannot_be_split(scratch_dsn, scan):
    admin_execute(scratch_dsn, "ALTER TABLE helpdesk_stage DROP COLUMN id")
    stage = _models(scan(scratch_dsn))["helpdesk.stage"]
    # Nothing can be subtracted, so the figure is the total, marked as such.
    assert (stage.rows.value, stage.user_rows.value, stage.user_rows.estimate) == (5, 5, True)
    assert stage.has_data


def test_user_records_survive_a_timeout(scratch_dsn, scan):
    import psycopg2

    admin_execute(scratch_dsn, "ANALYZE")
    locker = psycopg2.connect(scratch_dsn)
    try:
        locker.cursor().execute("LOCK TABLE documents_tag IN ACCESS EXCLUSIVE MODE")
        result = scan(scratch_dsn, timeout=1.5)
    finally:
        locker.close()
    tag = _models(result)["documents.tag"]
    # The total falls back to the planner, and the modules' records are subtracted.
    assert (tag.rows.value, tag.rows.estimate) == (8, True)
    assert (tag.user_rows.value, tag.user_rows.estimate) == (5, True)
    assert _models(result)["helpdesk.ticket"].user_rows.estimate is False
    assert any("row counts of table documents_tag" in w for w in result.warnings)


# -- the figures that depend on it -----------------------------------------------------


def test_the_volume_factor_ignores_what_modules_installed(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "INSERT INTO helpdesk_team (name) SELECT 'SENTINEL-TEAM' || i "
        "FROM generate_series(1, 2000) AS i",
        "INSERT INTO ir_model_data (module, name, model, res_id) "
        "SELECT 'helpdesk', 'bulk_team_' || id, 'helpdesk.team', id "
        "FROM helpdesk_team WHERE id > 3",
    )
    result = scan(scratch_dsn)
    helpdesk = _apps(result)["helpdesk"].data
    assert (helpdesk.records, helpdesk.user_records) == (2328, 320)
    line = next(x for x in result.effort["lines"] if x["item"] == "Application: helpdesk")
    # 2,328 records in all would be factor 1.3; the 320 that people made are factor 1.
    assert (line["low_h"], line["high_h"]) == (8.0, 24.0)
    assert "volume factor 1 for 320 user records" in line["basis"]


def test_many_user_records_still_raise_the_factor(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "INSERT INTO helpdesk_ticket (name) SELECT 'SENTINEL-TICKET' || i "
        "FROM generate_series(1, 900) AS i",
    )
    line = next(
        x for x in scan(scratch_dsn).effort["lines"] if x["item"] == "Application: helpdesk"
    )
    assert (line["low_h"], line["high_h"]) == (10.4, 31.2)
    assert "volume factor 1.3 for 1,220 user records" in line["basis"]


def test_an_unused_application_adds_no_effort(result):
    items = " ".join(line["item"] for line in result.effort["lines"])
    assert "account_accountant" not in items
    assert result.summary.effort_low_h == 62.75 and result.summary.effort_high_h == 181.75


def test_schema_version_and_both_counts_in_the_json(result):
    document = build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    assert document["schema_version"] == "0.2"
    summary = document["summary"]
    assert (
        summary["enterprise_applications_with_data"],
        summary["enterprise_applications_with_stored_data"],
    ) == (3, 4)
    model = next(m for m in document["removed_models"] if m["model"] == "helpdesk.stage")
    assert (model["rows"]["value"], model["user_rows"]["value"]) == (5, 0)
    field = next(f for f in document["removed_fields"] if f["field"] == "accountant_locked")
    assert (field["values"]["value"], field["filled_values"]["value"]) == (100, 0)


# -- the report ------------------------------------------------------------------------


def test_report_shows_both_counts(result):
    document = build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    page = render_html(document, "none", BRANDING)
    glance = page[page.index('id="summary"') : page.index('id="charts"')]
    assert '<div class="label">Applications with data</div><div class="value">3<' in glance
    assert "817 counting those installed by modules" in glance
    details = page[page.index('id="scan-details"') : page.index('id="technical"')]
    assert "Enterprise applications with any stored data" in details
    assert "<td>4</td>" in details  # the first count
    assert "Records in those models: user records" in details
    applications = page[page.index('id="applications"') : page.index('id="risks"')]
    assert "only default data" in applications
    assert "no user records; 2 records installed by modules" in applications
    assert "2 removed fields holding only default values" in applications
    assert "320 user records in 1 model; 328 in all" in applications
    models = page[page.index('id="removed-models"') : page.index('id="removed-fields"')]
    assert "User records" in models and "All records" in models
    fields = page[page.index('id="removed-fields"') : page.index('id="studio"')]
    assert "only default values" in fields
    assert ">Set</th>" in fields
    method = page[page.index('id="method"') :]
    assert "no module installed" in method or "that no module installed" in method


def test_command_line_summary_names_both_counts(demo_dsns, tmp_path):
    import subprocess
    import sys

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "edition_readiness.cli",
            "scan",
            "--dsn",
            demo_dsns["17.0"],
            "--json",
            str(tmp_path / "r.json"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert completed.returncode == 0, completed.stderr
    assert "Enterprise applications with data: 3 of 5 (any stored data: 4)" in completed.stdout
