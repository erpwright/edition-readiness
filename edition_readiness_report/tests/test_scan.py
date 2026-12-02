import base64
import json
from unittest import mock

from odoo.exceptions import UserError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from ..lib.core import AuditError
from ..models import scanner
from .common import FAKE_APPLICATION, SENTINEL, ReadinessCase

ALLOWED_START = ("SELECT", "WITH", "SHOW", "EXPLAIN", "SET LOCAL", "SET TRANSACTION")


class RecordingCursor:
    """Passes everything to the real cursor and keeps the statements the audit sent."""

    def __init__(self, cursor):
        self._cursor = cursor
        self.statements = []
        self.rolled_back = False

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, *exc_info):
        return self._cursor.__exit__(*exc_info)

    def execute(self, query, params=None, *args, **kwargs):
        self.statements.append(" ".join(str(query).split()))
        return self._cursor.execute(query, params, *args, **kwargs)

    def rollback(self):
        self.rolled_back = True
        return self._cursor.rollback()

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class EditionCase(ReadinessCase):
    def setUp(self):
        super().setUp()
        if self.installed("web_enterprise"):
            self.skipTest("These tests need a Community database.")


@tagged("post_install", "-at_install")
class TestCleanDatabase(EditionCase):
    def check_community(self, document):
        summary = document["summary"]
        self.assertEqual(document["overview"]["edition"], "community")
        self.assertEqual(summary["enterprise_modules"], 0)
        self.assertEqual(summary["enterprise_applications"], 0)
        self.assertEqual(summary["dependent_modules"], 0)
        self.assertEqual(summary["enterprise_applications_with_data"], 0)
        self.assertIsNone(summary["effort_low_h"])
        self.assertIsNone(summary["effort_high_h"])
        self.assertFalse(document["effort"]["applicable"])
        self.assertTrue(document["effort"]["note"])

    def test_a_clean_community_database_has_no_enterprise_module(self):
        _run, output = self.scan()
        self.check_community(output.document)
        self.assertEqual(output.document["schema_version"], "0.2")

    def test_it_still_does_with_accounting_installed(self):
        """Accounting brings modules that declare OEEL-1 (account_payment_term on 17.0)."""
        if not self.installed("account"):
            self.skipTest("Run the tests with -i account (see the README).")
        _run, output = self.scan()
        self.check_community(output.document)
        reclassified = [m["module"] for m in output.document["reclassified_modules"]]
        if self.installed("account_payment_term"):
            self.assertIn("account_payment_term", reclassified)
        # What is listed must be what the data file allows, nothing else.
        self.assertLessEqual(
            set(reclassified), {"account_payment_term", "l10n_it_edi_website_sale"}
        )

    def test_the_record_says_not_applicable(self):
        run, output = self.scan()
        run._store_output(output)
        self.assertEqual(run.state, "done")
        self.assertEqual(run.edition, "community")
        self.assertFalse(run.effort_applicable)
        self.assertEqual(run.effort_display, "Not applicable")
        self.assertEqual(run.enterprise_modules, 0)
        self.assertEqual(run.odoo_series, output.document["overview"]["series"])
        self.assertEqual(bool(run.warnings_text), bool(output.document["warnings"]))
        self.assertIsNot(run.warnings_text, "", "no notes must be stored as no value")


@tagged("post_install", "-at_install")
class TestMadeUpEnterpriseApplication(EditionCase):
    def setUp(self):
        super().setUp()
        self.make_fake_enterprise_application(records=3)

    def test_the_scan_finds_the_application_and_its_data(self):
        _run, output = self.scan()
        document = output.document
        summary = document["summary"]
        self.assertEqual(document["overview"]["edition"], "enterprise")
        self.assertEqual(summary["enterprise_modules"], 1)
        self.assertEqual(summary["enterprise_applications"], 1)
        self.assertEqual(summary["enterprise_applications_with_data"], 1)
        self.assertEqual(summary["removed_models"], 1)
        self.assertEqual(summary["user_records_in_removed_models"], 3)
        application = document["enterprise_applications"][0]
        self.assertEqual(application["module"], FAKE_APPLICATION)
        self.assertTrue(application["has_data"])
        model = document["removed_models"][0]
        self.assertEqual(model["model"], "res.partner.industry")
        self.assertEqual(model["application"], FAKE_APPLICATION)
        self.assertEqual(model["user_rows"]["value"], 3)
        self.assertTrue(document["effort"]["applicable"])
        self.assertGreater(summary["effort_high_h"], 0)

    def test_the_record_keeps_the_figures_and_the_two_files(self):
        run, output = self.scan()
        run._store_output(output)
        self.assertEqual(run.state, "done")
        self.assertEqual(run.edition, "enterprise")
        self.assertEqual(run.enterprise_modules, 1)
        self.assertEqual(run.enterprise_applications_with_data, 1)
        self.assertEqual(run.user_records_in_removed_models, 3)
        self.assertTrue(run.effort_applicable)
        self.assertGreater(run.effort_high_h, 0)
        self.assertRegex(run.effort_display, r"^\d+(–\d+)? h$")
        self.assertEqual(run.user_id, self.env.user)
        self.assertTrue(run.run_date)
        self.assertEqual(run.tool_version, run._module_version())
        html, data = run.html_attachment_id, run.json_attachment_id
        self.assertEqual((html.res_model, html.res_id), (run._name, run.id))
        self.assertEqual(html.mimetype, "text/html")
        self.assertTrue(html.name.endswith(".html"))
        self.assertEqual(base64.b64decode(html.datas).decode("utf-8"), output.html)
        self.assertEqual(data.mimetype, "application/json")
        self.assertEqual(json.loads(base64.b64decode(data.datas))["schema_version"], "0.2")
        self.assertEqual(
            run.action_download_html()["url"], "/web/content/%d?download=true" % html.id
        )
        self.assertEqual(
            run.action_download_json()["url"], "/web/content/%d?download=true" % data.id
        )

    def test_no_record_content_reaches_the_report_or_the_json(self):
        _run, output = self.scan()
        self.assertNotIn(SENTINEL, output.html)
        self.assertNotIn(SENTINEL, output.json_text)

    def test_the_report_is_minimal_and_has_no_external_link(self):
        _run, output = self.scan()
        html = output.html
        self.assertIn("Author: ERPwright", html)
        self.assertNotIn("Next steps", html)
        self.assertNotIn("mailto:", html)
        self.assertNotIn("hello@erpwright.com", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn('href="http', html)
        self.assertNotIn('src="http', html)

    def test_deleting_the_record_deletes_its_files(self):
        run, output = self.scan()
        run._store_output(output)
        files = run.html_attachment_id | run.json_attachment_id
        self.assertEqual(len(files), 2)
        run.unlink()
        self.assertFalse(files.exists())


@tagged("post_install", "-at_install")
class TestRunningTheScan(EditionCase):
    """The button: a cursor of its own that only reads."""

    def run_with_recording(self, run):
        recorded = []
        real = self.env.registry.cursor

        def recording_cursor(*args, **kwargs):
            proxy = RecordingCursor(real(*args, **kwargs))
            recorded.append(proxy)
            return proxy

        with mock.patch.object(self.env.registry, "cursor", recording_cursor):
            run.action_run_scan()
        return recorded

    def test_the_scan_uses_a_cursor_of_its_own_that_only_reads(self):
        run = self.env["edition.readiness.run"].create({})
        recorded = self.run_with_recording(run)
        self.assertEqual(len(recorded), 1, "one cursor of its own, no other")
        cursor = recorded[0]
        self.assertEqual(cursor.statements[0], "SET TRANSACTION READ ONLY")
        for statement in cursor.statements:
            self.assertTrue(statement.upper().startswith(ALLOWED_START), statement)
            self.assertNotIn("ir_config_parameter", statement)
        self.assertGreater(len(cursor.statements), 10)
        self.assertTrue(cursor.rolled_back)
        self.assertEqual(run.state, "done")
        self.assertEqual(run.edition, "community")
        self.assertEqual(run.effort_display, "Not applicable")
        self.assertTrue(run.html_attachment_id and run.json_attachment_id)

    @mute_logger("odoo.sql_db")
    def test_a_transaction_declared_read_only_refuses_to_write(self):
        with self.env.registry.cursor() as cr:
            cr.execute("SET TRANSACTION READ ONLY")
            with self.assertRaises(Exception) as caught:
                cr.execute("CREATE TEMPORARY TABLE readiness_probe (id integer)")
            self.assertIn("read-only", str(caught.exception))
            cr.rollback()

    def test_a_failed_scan_is_kept_with_its_error_and_can_be_run_again(self):
        run = self.env["edition.readiness.run"].create({})
        with mock.patch.object(scanner, "scan", side_effect=AuditError("Made-up failure.")):
            run.action_run_scan()
        self.assertEqual(run.state, "failed")
        self.assertEqual(run.error_message, "Made-up failure.")
        self.assertFalse(run.html_attachment_id)
        run.action_run_scan()
        self.assertEqual(run.state, "done")
        self.assertFalse(run.error_message)

    def test_a_finished_scan_cannot_be_run_again(self):
        run = self.env["edition.readiness.run"].create({})
        run.action_run_scan()
        with self.assertRaises(UserError):
            run.action_run_scan()

    def test_a_copy_starts_empty(self):
        run = self.env["edition.readiness.run"].create({})
        run.action_run_scan()
        copy = run.copy()
        self.assertEqual(copy.state, "draft")
        self.assertFalse(copy.html_attachment_id)
        self.assertFalse(copy.run_date)

    def test_the_download_buttons_need_a_scan_first(self):
        run = self.env["edition.readiness.run"].create({})
        with self.assertRaises(UserError):
            run.action_download_html()
