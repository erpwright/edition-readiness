import base64
import logging

import psycopg2
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.modules.module import get_manifest

from ..lib.core import AuditError
from ..lib.report.figures import hours_range
from . import scanner

_logger = logging.getLogger(__name__)

# A count that takes longer than this is estimated from the planner's statistics.
STATEMENT_TIMEOUT_MS = 30000


class EditionReadinessRun(models.Model):
    _name = "edition.readiness.run"
    _description = "Edition readiness scan"
    _order = "run_date desc, id desc"

    name = fields.Char(required=True, copy=False, default=lambda self: self._default_name())
    state = fields.Selection(
        [("draft", "To run"), ("done", "Done"), ("failed", "Failed")],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    run_date = fields.Datetime(string="Scan date", readonly=True, copy=False)
    user_id = fields.Many2one("res.users", string="Run by", readonly=True, copy=False)
    odoo_series = fields.Char(string="Odoo version", readonly=True, copy=False)
    tool_version = fields.Char(string="Module version", readonly=True, copy=False)
    edition = fields.Selection(
        [("enterprise", "Enterprise"), ("community", "Community"), ("unclear", "Unclear")],
        readonly=True,
        copy=False,
    )

    enterprise_applications = fields.Integer(
        string="Enterprise applications", readonly=True, copy=False
    )
    enterprise_applications_with_data = fields.Integer(
        string="Applications with data",
        readonly=True,
        copy=False,
        help="Enterprise applications that hold records created by users or values that are set.",
    )
    enterprise_modules = fields.Integer(string="Enterprise modules", readonly=True, copy=False)
    dependent_modules = fields.Integer(
        string="Modules depending on Enterprise", readonly=True, copy=False
    )
    removed_models = fields.Integer(string="Edition-specific models", readonly=True, copy=False)
    user_records_in_removed_models = fields.Integer(
        string="Records to migrate", readonly=True, copy=False
    )
    removed_fields_with_data = fields.Integer(string="Fields with data", readonly=True, copy=False)
    studio_items = fields.Integer(string="Studio customizations", readonly=True, copy=False)
    studio_high_risk_items = fields.Integer(
        string="High-risk customizations", readonly=True, copy=False
    )
    # A Float column cannot hold "no value": it reads back as 0. This flag keeps the two
    # apart, so that a database without Enterprise modules shows "Not applicable".
    effort_applicable = fields.Boolean(readonly=True, copy=False)
    effort_low_h = fields.Float(string="Effort, low (h)", readonly=True, copy=False)
    effort_high_h = fields.Float(string="Effort, high (h)", readonly=True, copy=False)
    effort_display = fields.Char(string="Indicative effort", compute="_compute_effort_display")
    incomplete = fields.Boolean(
        string="Incomplete",
        readonly=True,
        copy=False,
        help="Some counts timed out or could not be read; the figures are a lower bound.",
    )
    warnings_text = fields.Text(string="Notes of the scan", readonly=True, copy=False)
    error_message = fields.Text(string="Error", readonly=True, copy=False)

    html_attachment_id = fields.Many2one(
        "ir.attachment", string="HTML report", readonly=True, copy=False, ondelete="set null"
    )
    json_attachment_id = fields.Many2one(
        "ir.attachment", string="JSON data", readonly=True, copy=False, ondelete="set null"
    )

    @api.model
    def _default_name(self):
        return _("Scan of %s (UTC)") % fields.Datetime.now().strftime("%Y-%m-%d %H:%M")

    @api.depends("state", "effort_applicable", "effort_low_h", "effort_high_h")
    def _compute_effort_display(self):
        for run in self:
            if run.state != "done":
                run.effort_display = False
            elif not run.effort_applicable:
                run.effort_display = _("Not applicable")
            else:
                run.effort_display = hours_range(run.effort_low_h, run.effort_high_h)

    # -- the scan ---------------------------------------------------------------------

    def _check_may_scan(self):
        if not (self.env.is_superuser() or self.env.user.has_group("base.group_system")):
            raise AccessError(_("Only administrators can run a readiness scan."))

    def _module_version(self):
        return (get_manifest(self._module) or {}).get("version", "")

    def _scan_database(self, cursor, isolate=None):
        """Run the audit on ``cursor`` and return a ``scanner.ScanOutput``.

        The cursor is a parameter so that a test can pass ``self.env.cr``: a cursor of its own
        does not see the data that a test has not committed.
        """
        return scanner.scan(cursor, self._module_version(), isolate=isolate)

    def action_run_scan(self):
        self._check_may_scan()
        for run in self:
            if run.state == "done":
                raise UserError(_("This scan has already run. Create a new one to scan again."))
            run._run_scan()
        return True

    def _run_scan(self):
        self.ensure_one()
        try:
            # A cursor of its own, so that nothing the scan does can touch the work of the
            # request. It only reads: the transaction is declared read only before anything
            # else, and it is rolled back at the end.
            with self.env.registry.cursor() as cr:
                try:
                    cr.execute("SET TRANSACTION READ ONLY")
                    cr.execute("SET LOCAL statement_timeout = %d" % STATEMENT_TIMEOUT_MS)
                    output = self._scan_database(cr, isolate=lambda: cr.savepoint(flush=False))
                finally:
                    cr.rollback()
        except (AuditError, psycopg2.Error) as exc:
            _logger.warning("Edition readiness scan failed: %s", exc)
            self._store_failure(str(exc).strip())
            return
        self._store_output(output)

    def _store_failure(self, message):
        self.write({"state": "failed", "error_message": message})

    def _store_output(self, output):
        """Write the figures of a scan and its two files on this record."""
        self.ensure_one()
        document = output.document
        summary = document["summary"]
        now = fields.Datetime.now()
        stem = "edition-readiness-%s-%s" % (
            document["overview"]["series"] or "unknown",
            now.strftime("%Y%m%d-%H%M%S"),
        )
        attachments = self.env["ir.attachment"]
        files = {}
        for key, extension, mimetype, text in (
            ("html_attachment_id", "html", "text/html", output.html),
            ("json_attachment_id", "json", "application/json", output.json_text),
        ):
            files[key] = attachments.create(
                {
                    "name": "%s.%s" % (stem, extension),
                    "type": "binary",
                    "mimetype": mimetype,
                    "datas": base64.b64encode(text.encode("utf-8")),
                    "res_model": self._name,
                    "res_id": self.id,
                }
            ).id
        # An earlier file would be left behind without a record that points to it.
        (self.html_attachment_id | self.json_attachment_id).unlink()
        self.write(
            dict(
                files,
                state="done",
                run_date=now,
                user_id=self.env.user.id,
                odoo_series=document["overview"]["series"],
                tool_version=self._module_version(),
                edition=document["overview"]["edition"],
                enterprise_applications=summary["enterprise_applications"],
                enterprise_applications_with_data=summary["enterprise_applications_with_data"],
                enterprise_modules=summary["enterprise_modules"],
                dependent_modules=summary["dependent_modules"],
                removed_models=summary["removed_models"],
                user_records_in_removed_models=summary["user_records_in_removed_models"],
                removed_fields_with_data=summary["removed_fields_with_data"],
                studio_items=summary["studio_items"],
                studio_high_risk_items=summary["studio_high_risk_items"],
                effort_applicable=bool(document["effort"]["applicable"]),
                effort_low_h=summary["effort_low_h"] or 0.0,
                effort_high_h=summary["effort_high_h"] or 0.0,
                incomplete=bool(summary["incomplete"]),
                # No notes is stored as no value, so that the view can hide the empty block.
                warnings_text="\n".join(document["warnings"]) or False,
                error_message=False,
            )
        )

    # -- the files ----------------------------------------------------------------------

    def _download(self, attachment):
        """Send the file as a download. Odoo serves an HTML attachment shown in the browser
        with a content security policy that drops the styles of the page, so the report is
        offered as a file, to open from the disk."""
        self.ensure_one()
        if not attachment:
            raise UserError(_("There is no file yet: run the scan first."))
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%d?download=true" % attachment.id,
            "target": "self",
        }

    def action_download_html(self):
        return self._download(self.html_attachment_id)

    def action_download_json(self):
        return self._download(self.json_attachment_id)
