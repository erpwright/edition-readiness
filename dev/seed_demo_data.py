# Fills a throwaway database with made-up Enterprise applications, for the screenshots and
# by hand. Nothing here comes from a real database or a real company.
#
#   docker compose run --rm -T odoo odoo shell -d demo17 --no-http < dev/seed_demo_data.py
#
# Each made-up application "takes over" the declaration of a small Community model of base,
# so that the audit sees a model that only an Enterprise module defines, with records in it.
# The takeover is the same trick as in the core's test against a real Community schema.
# Run it on a database that was created for this purpose only: it cannot be undone.

APPLICATIONS = [
    # module, title, application, taken-over model, number of records
    ("web_enterprise", "Web Enterprise", False, None, 0),
    ("account_accountant", "Accounting", True, None, 0),
    ("helpdesk", "Helpdesk", True, "res.partner.category", 24),
    ("documents", "Documents", True, "res.partner.title", 12),
    ("sale_subscription", "Subscriptions", True, "res.partner.industry", 40),
]
STUDIO_FIELDS = ("x_studio_loyalty_tier", "x_studio_renewal_note", "x_studio_ticket_priority")

# env is provided by "odoo shell".
modules = env["ir.module.module"]  # noqa: F821
base = modules.search([("name", "=", "base")])
series = ".".join(base.latest_version.split(".")[:2])

for name, title, application, model, count in APPLICATIONS:
    values = {
        "shortdesc": title,
        "state": "installed",
        "license": "OEEL-1",
        "application": application,
        "author": "Odoo S.A.",
        "latest_version": series + ".1.0",
    }
    # The official image already lists a few placeholder modules with these names (they are
    # marked "uninstallable"): turn them into installed ones, or create the module.
    existing = modules.search([("name", "=", name)])
    if existing:
        existing.write(values)
    else:
        modules.create(dict(values, name=name))
    if model:
        env.cr.execute(  # noqa: F821
            "UPDATE ir_model_data SET module = %s "
            "WHERE module = 'base' AND model = 'ir.model' AND name = %s",
            (name, "model_" + model.replace(".", "_")),
        )
        have = env[model].search_count([("name", "=like", "Demo record %")])  # noqa: F821
        env[model].create(  # noqa: F821
            [{"name": "Demo record %d" % number} for number in range(have + 1, count + 1)]
        )

partner_model = env["ir.model"].search([("model", "=", "res.partner")])  # noqa: F821
for field in STUDIO_FIELDS:
    if not env["ir.model.fields"].search(  # noqa: F821
        [("model", "=", "res.partner"), ("name", "=", field)]
    ):
        env["ir.model.fields"].create(  # noqa: F821
            {
                "name": field,
                "model_id": partner_model.id,
                "field_description": "Demo " + field[len("x_studio_") :].replace("_", " "),
                "ttype": "char",
                "state": "manual",
            }
        )
env.cr.commit()  # noqa: F821
print("SEEDED=%d applications" % len(APPLICATIONS))
