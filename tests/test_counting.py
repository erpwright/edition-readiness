"""Exact counts, planner estimates, timeouts and missing privileges."""

import contextlib

import psycopg2
import pytest

from edition_readiness.core import AuditError, AuditOptions, run_audit
from edition_readiness.report import build_document, render_html

from .conftest import RecordingCursor, admin_execute, by_name, with_dbname


def _models(result):
    return by_name(result.removed_models, "model")


def _fields(result):
    return {"%s.%s" % (f.model, f.field): f for f in result.removed_fields}


def test_exact_record_counts(result):
    counts = {name: model.rows.value for name, model in _models(result).items()}
    assert counts == {
        "account.reconcile.demo": 2,
        "demo.sla.escalation": 25,
        "documents.document": 450,
        "documents.tag": 8,
        "helpdesk.stage": 5,
        "helpdesk.team": 3,
        "helpdesk.ticket": 320,
        "sale.subscription.plan": 4,
        "studio.approval.rule": 0,
    }
    assert not any(model.rows.estimate for model in _models(result).values())
    assert result.summary.records_in_removed_models == 817
    assert not result.summary.incomplete and result.warnings == []


def test_exact_user_record_counts(result):
    """Records that a module installed do not count; imports, exports and gone modules do."""
    counts = {name: model.user_rows.value for name, model in _models(result).items()}
    assert counts == {
        "account.reconcile.demo": 0,  # both rows installed by account_accountant
        "demo.sla.escalation": 20,  # 5 installed by a custom module, which is a module too
        "documents.document": 450,
        "documents.tag": 5,  # 3 installed by a module; 2 imported and 1 of a gone module count
        "helpdesk.stage": 0,
        "helpdesk.team": 0,
        "helpdesk.ticket": 320,  # 10 carry an export identifier: still user data
        "sale.subscription.plan": 3,
        "studio.approval.rule": 0,
    }
    assert not any(model.user_rows.estimate for model in _models(result).values())
    assert result.summary.user_records_in_removed_models == 798
    assert not result.summary.user_records_include_estimates


def test_attachments_and_messages(result):
    ticket = _models(result)["helpdesk.ticket"]
    assert (ticket.attachments.value, ticket.attachment_bytes, ticket.messages.value) == (
        40,
        40000,
        900,
    )
    document = _models(result)["documents.document"]
    assert (document.attachments.value, document.attachment_bytes) == (450, 450 * 2048)
    assert _models(result)["helpdesk.team"].attachments.value == 0


def test_attachments_and_messages_use_one_grouped_query_each(demo_dsns, scan):
    cursors = []

    def record(cursor):
        cursors.append(RecordingCursor(cursor))
        return cursors[-1]

    scan(demo_dsns["17.0"], wrap=record)
    statements = cursors[0].statements
    attachment = [s for s in statements if "FROM ir_attachment" in s]
    message = [s for s in statements if "FROM mail_message" in s]
    assert len(attachment) == 2 and all("GROUP BY" in s for s in attachment)
    assert len(message) == 1 and "GROUP BY" in message[0]
    # Columns of one table are counted in a single pass.
    assert sum('FROM "sale_order"' in s for s in statements) == 1


def test_estimates_from_planner_statistics(scratch_dsn, scan):
    admin_execute(scratch_dsn, "ANALYZE")
    cursors = []

    def record(cursor):
        cursors.append(RecordingCursor(cursor))
        return cursors[-1]

    result = scan(scratch_dsn, estimate_counts=True, wrap=record)
    ticket = _models(result)["helpdesk.ticket"]
    assert (ticket.rows.value, ticket.rows.estimate) == (320, True)
    state = _fields(result)["sale.order.subscription_state"]
    assert state.values.estimate and state.values.value == 150
    # Empty tables are verified, not guessed.
    empty = _models(result)["studio.approval.rule"].rows
    assert (empty.value, empty.estimate) == (0, False)
    assert _fields(result)["sale.order.subscription_end_reason"].values.value == 0
    # User records: the estimate minus what modules installed, and zero only after a check.
    tag = _models(result)["documents.tag"].user_rows
    assert (tag.value, tag.estimate) == (5, True)
    team = _models(result)["helpdesk.team"].user_rows
    assert (team.value, team.estimate, team.present) == (0, False, False)
    # Statistics cannot say what is set, so the answer is "yes" or "no", not an amount.
    set_state = _fields(result)["sale.order.subscription_state"].filled_values
    assert (set_state.value, set_state.present, set_state.problem) == (
        None,
        True,
        "amount_not_counted",
    )
    locked = _fields(result)["account.move.accountant_locked"]
    assert locked.values.estimate and locked.values.value == 100
    assert (locked.filled_values.value, locked.has_data) == (0, False)
    assert result.summary.user_records_include_estimates
    assert result.summary.records_include_estimates
    assert result.summary.enterprise_applications_with_data == 3
    assert result.options == {"estimate_counts": True}
    assert not any('count(*) FROM "' in s for s in cursors[0].statements)


def test_estimates_without_statistics_never_claim_there_is_no_data(demo_dsns, scan):
    # The demo databases are never analyzed (autovacuum is off in the test server).
    result = scan(demo_dsns["17.0"], estimate_counts=True)
    ticket = _models(result)["helpdesk.ticket"]
    assert (ticket.rows.value, ticket.rows.present, ticket.rows.problem) == (
        None,
        True,
        "no_statistics",
    )
    assert ticket.has_data
    assert (ticket.user_rows.value, ticket.user_rows.present) == (None, True)
    assert _models(result)["studio.approval.rule"].rows.value == 0
    # No statistics, yet the check shows that only module-installed records exist.
    reconcile = _models(result)["account.reconcile.demo"]
    assert (reconcile.user_rows.value, reconcile.has_data, reconcile.has_stored_data) == (
        0,
        False,
        True,
    )
    assert result.summary.enterprise_applications_with_data == 3
    assert result.summary.records_incomplete and result.summary.incomplete
    assert any("No planner statistics" in w for w in result.warnings)


def test_real_statement_timeout_falls_back_to_the_estimate(scratch_dsn, scan):
    admin_execute(scratch_dsn, "ANALYZE")
    locker = psycopg2.connect(scratch_dsn)
    try:
        # The open transaction holds the lock, so count(*) waits until it is cancelled.
        locker.cursor().execute("LOCK TABLE helpdesk_ticket IN ACCESS EXCLUSIVE MODE")
        result = scan(scratch_dsn, timeout=1.5)
    finally:
        locker.close()
    ticket = _models(result)["helpdesk.ticket"]
    assert (ticket.rows.value, ticket.rows.estimate) == (320, True)
    # Statements after the cancelled one still work.
    assert _models(result)["documents.document"].rows.value == 450
    assert not _models(result)["documents.document"].rows.estimate
    assert any("Statement timeout" in w and "helpdesk_ticket" in w for w in result.warnings)


class _FakeTimeout(Exception):
    pgcode = "57014"


class _FailingCursor:
    """Times out on every statement that contains ``fragment``."""

    def __init__(self, cursor, fragment):
        self._cursor, self._fragment = cursor, fragment

    def execute(self, sql, params=None):
        if self._fragment in sql:
            raise _FakeTimeout()
        return self._cursor.execute(sql, params)

    def fetchall(self):
        return self._cursor.fetchall()


def test_grouped_count_timeout_is_unknown_not_zero(demo_dsns, scan):
    result = scan(demo_dsns["17.0"], wrap=lambda c: _FailingCursor(c, "FROM mail_message"))
    assert all(m.messages.value is None for m in result.removed_models)
    assert any("message counts" in w for w in result.warnings)
    assert result.summary.incomplete


def test_isolate_confines_failures_in_a_transaction(scratch_dsn, mapping, weights):
    """The way an Odoo module would call the core: one transaction, one savepoint each."""
    admin_execute(scratch_dsn, "ANALYZE")
    locker = psycopg2.connect(scratch_dsn)
    host = psycopg2.connect(scratch_dsn)  # not autocommit, like env.cr
    try:
        locker.cursor().execute("LOCK TABLE helpdesk_ticket IN ACCESS EXCLUSIVE MODE")
        cursor = host.cursor()
        cursor.execute("SET statement_timeout = 1500")

        @contextlib.contextmanager
        def savepoint():
            with host.cursor() as control:
                control.execute("SAVEPOINT audit")
                try:
                    yield
                except Exception:
                    control.execute("ROLLBACK TO SAVEPOINT audit")
                    raise
                control.execute("RELEASE SAVEPOINT audit")

        result = run_audit(
            cursor,
            mapping,
            weights,
            AuditOptions(),
            isolate=savepoint,
            license_exceptions={},
            ce_modules={},
        )
    finally:
        host.close()
        locker.close()
    assert _models(result)["helpdesk.ticket"].rows.estimate
    assert _models(result)["documents.document"].rows.value == 450


@pytest.fixture
def limited_role(scratch_dsn):
    """A role that can read everything except two tables and one column set."""
    admin_execute(
        scratch_dsn,
        "DROP ROLE IF EXISTS er_test_limited",
        "CREATE ROLE er_test_limited LOGIN PASSWORD 'er_test_limited'",
        "GRANT USAGE ON SCHEMA public TO er_test_limited",
        "GRANT SELECT ON ALL TABLES IN SCHEMA public TO er_test_limited",
        "REVOKE SELECT ON helpdesk_ticket, sale_order FROM er_test_limited",
        "GRANT SELECT (id, name) ON sale_order TO er_test_limited",
    )
    yield with_dbname(scratch_dsn, user="er_test_limited", password="er_test_limited")
    admin_execute(scratch_dsn, "DROP OWNED BY er_test_limited", "DROP ROLE er_test_limited")


@pytest.mark.parametrize("estimate_counts", [False, True])
def test_unreadable_tables_are_not_reported_as_missing(limited_role, scan, estimate_counts):
    result = scan(limited_role, estimate_counts=estimate_counts)
    ticket = _models(result)["helpdesk.ticket"]
    assert (ticket.table_status, ticket.rows.value, ticket.rows.problem) == (
        "no_access",
        None,
        "no_access",
    )
    assert "helpdesk.ticket" not in {m.model for m in result.models_without_table}
    state = _fields(result)["sale.order.subscription_state"]
    assert (state.values.value, state.values.problem) == (None, "no_access")
    warning = next(w for w in result.warnings if "No read access" in w)
    assert "helpdesk_ticket" in warning and "sale_order" in warning
    assert result.summary.incomplete


def test_unreadable_message_table(scratch_dsn, limited_role, scan):
    admin_execute(scratch_dsn, "REVOKE SELECT ON mail_message FROM er_test_limited")
    result = scan(limited_role)
    assert all(m.messages.value is None for m in result.removed_models)
    assert any("mail_message" in w for w in result.warnings)


def test_missing_privilege_on_a_catalog_table_is_a_clear_error(scratch_dsn, limited_role, scan):
    admin_execute(scratch_dsn, "REVOKE SELECT ON ir_model_data FROM er_test_limited")
    with pytest.raises(AuditError, match="cannot read table ir_model_data"):
        scan(limited_role)


def test_not_an_odoo_database(admin_dsn, scan):
    with pytest.raises(AuditError, match="was not found"):
        scan(admin_dsn)


def test_database_without_mail(scratch_dsn, scan):
    admin_execute(scratch_dsn, "DROP TABLE mail_message")
    result = scan(scratch_dsn)
    assert all(m.messages.value == 0 for m in result.removed_models)
    assert result.warnings == []


def test_application_that_cannot_be_checked_is_not_called_empty(scratch_dsn, limited_role, scan):
    """Unreadable is not the same as empty: it decides the number of applications with data."""
    admin_execute(
        scratch_dsn,
        "DELETE FROM mail_message WHERE model = 'helpdesk.ticket'",
        "DELETE FROM ir_attachment WHERE res_model = 'helpdesk.ticket'",
        "REVOKE SELECT ON helpdesk_team, helpdesk_stage FROM er_test_limited",
    )
    result = scan(limited_role)
    helpdesk = by_name(result.enterprise_applications)["helpdesk"]
    assert not helpdesk.has_data and helpdesk.data.unverified
    assert result.summary.enterprise_applications_with_data == 2
    assert result.summary.enterprise_applications_unverified == 1
    warning = next(w for w in result.warnings if "could not be checked" in w)
    assert "helpdesk" in warning and "lower bound" in warning

    document = build_document(result, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    page = render_html(document, "none")
    assert '<div class="value">2+<span class="of"> of 5</span></div>' in page
    assert "</strong> could not be checked, so it is not counted." in page
    assert "not verified" in page


def test_every_application_is_verified_on_a_readable_database(result):
    assert result.summary.enterprise_applications_unverified == 0
    assert not any(a.data.unverified for a in result.enterprise_applications)
