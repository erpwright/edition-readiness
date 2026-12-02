from odoo.tests.common import TransactionCase

MODULE = "edition_readiness_report"
FAKE_APPLICATION = "fake_ee_app"
# A made-up Enterprise application "takes over" the declaration of this real Community model,
# so that the model counts as one that only the application defines.
TAKEN_OVER_MODEL = "res.partner.industry"
SENTINEL = "SENTINEL-RECORD-CONTENT"


class ReadinessCase(TransactionCase):
    """Runs the audit on the cursor of the test: a cursor of its own would not see its data."""

    def scan(self):
        cursor = self.env.cr
        self.env.flush_all()
        run = self.env["edition.readiness.run"].create({})
        output = run._scan_database(cursor, isolate=lambda: cursor.savepoint(flush=False))
        return run, output

    def installed(self, name):
        module = self.env["ir.module.module"].search([("name", "=", name)])
        return module.state == "installed"

    def make_fake_enterprise_application(self, records=3):
        """A module licensed OEEL-1, its identifier, and a table that holds data."""
        base = self.env["ir.module.module"].search([("name", "=", "base")])
        series = ".".join(base.latest_version.split(".")[:2])
        self.env["ir.module.module"].create(
            {
                "name": FAKE_APPLICATION,
                "shortdesc": "Made-up Enterprise application",
                "state": "installed",
                "license": "OEEL-1",
                "application": True,
                "author": "Odoo S.A.",
                "latest_version": series + ".1.0",
            }
        )
        xmlid = "model_%s" % TAKEN_OVER_MODEL.replace(".", "_")
        self.env.cr.execute(
            "UPDATE ir_model_data SET module = %s "
            "WHERE module = 'base' AND model = 'ir.model' AND name = %s",
            (FAKE_APPLICATION, xmlid),
        )
        self.assertEqual(self.env.cr.rowcount, 1, "the model must be declared by base")
        self.env[TAKEN_OVER_MODEL].create(
            [{"name": "%s %d" % (SENTINEL, number)} for number in range(records)]
        )
        self.env.flush_all()
