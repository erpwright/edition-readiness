"""Builds a small, entirely made-up database shaped like Odoo 16 or 17.

Only the catalog columns the audit reads are created, with translatable columns
stored as jsonb. All module metadata and rows are invented for testing.

Every piece of record content contains the word SENTINEL: the tests check that
none of it ever reaches a report.

Run as a script to build a demo database:

    python tests/fixtures/demo_db.py --version 17
    python tests/fixtures/demo_db.py --version 17 --edition community
"""

import argparse
import json
import os
import re

import psycopg2
from psycopg2.extensions import make_dsn
from psycopg2.extras import Json

DEFAULT_ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:55432/postgres"
VERSIONS = {"16.0": "16", "17.0": "17"}
EDITIONS = ("enterprise", "community")
# The builder removes and recreates its target, so it refuses any other name.
SAFE_DATABASE_NAME = re.compile(r"er_(demo|test)_[a-z0-9_]+")

CATALOG = """
CREATE TABLE ir_module_module (
    id serial PRIMARY KEY, name varchar NOT NULL UNIQUE, shortdesc jsonb, author varchar,
    license varchar, application boolean, state varchar, latest_version varchar);
CREATE TABLE ir_module_module_dependency (
    id serial PRIMARY KEY, module_id integer, name varchar);
CREATE TABLE ir_model (
    id serial PRIMARY KEY, model varchar NOT NULL UNIQUE, name jsonb, state varchar,
    transient boolean);
CREATE TABLE ir_model_fields (
    id serial PRIMARY KEY, model varchar, model_id integer, name varchar,
    field_description jsonb, ttype varchar, state varchar, store boolean, relation varchar,
    relation_table varchar);
CREATE TABLE ir_model_data (
    id serial PRIMARY KEY, module varchar NOT NULL, name varchar NOT NULL, model varchar,
    res_id integer, UNIQUE (module, name));
CREATE TABLE ir_ui_view (
    id serial PRIMARY KEY, name varchar, model varchar, inherit_id integer, type varchar,
    arch_db jsonb);
CREATE TABLE ir_ui_menu (id serial PRIMARY KEY, name jsonb);
CREATE TABLE ir_act_window (id serial PRIMARY KEY, name jsonb);
CREATE TABLE ir_attachment (
    id serial PRIMARY KEY, name varchar, res_model varchar, res_field varchar,
    res_id integer, file_size integer);
CREATE TABLE mail_message (
    id serial PRIMARY KEY, model varchar, res_id integer, subject varchar, body text);
CREATE TABLE ir_config_parameter (id serial PRIMARY KEY, key varchar, value text);
"""

DATA_TABLES = """
CREATE TABLE res_partner (
    id serial PRIMARY KEY, name varchar, phone varchar, x_studio_loyalty_tier varchar,
    x_legacy_code varchar, demo_escalation_code varchar, demo_it_checkout_code varchar);
CREATE TABLE account_payment_term_line (id serial PRIMARY KEY, demo_days_offset integer);
CREATE TABLE sale_order (
    id serial PRIMARY KEY, name varchar, partner_id integer, subscription_state varchar,
    subscription_end_reason varchar);
CREATE TABLE account_move (
    id serial PRIMARY KEY, name varchar, accountant_review_state varchar,
    accountant_locked boolean, accountant_weight integer);
CREATE TABLE account_report (id serial PRIMARY KEY, name jsonb);
CREATE TABLE stock_picking (id serial PRIMARY KEY, name varchar);
CREATE TABLE project_project (id serial PRIMARY KEY, name jsonb);
CREATE TABLE base_language_install (id serial PRIMARY KEY);
CREATE TABLE helpdesk_ticket (
    id serial PRIMARY KEY, name varchar, x_studio_priority_note varchar);
CREATE TABLE helpdesk_team (id serial PRIMARY KEY, name varchar);
CREATE TABLE helpdesk_stage (id serial PRIMARY KEY, name varchar);
CREATE TABLE helpdesk_stage_delete_wizard (id serial PRIMARY KEY);
CREATE VIEW helpdesk_ticket_report AS SELECT id FROM helpdesk_ticket;
CREATE TABLE documents_document (id serial PRIMARY KEY, name varchar);
CREATE TABLE documents_tag (id serial PRIMARY KEY, name varchar);
CREATE TABLE documents_tag_sale_order_rel (sale_order_id integer, documents_tag_id integer);
CREATE TABLE sale_subscription_plan (id serial PRIMARY KEY, name varchar);
CREATE TABLE account_reconcile_demo (id serial PRIMARY KEY, name varchar);
CREATE TABLE studio_approval_rule (id serial PRIMARY KEY, name varchar);
CREATE TABLE demo_sla_escalation (id serial PRIMARY KEY, name varchar);
CREATE TABLE x_demo_asset (id serial PRIMARY KEY, x_name varchar, x_studio_serial varchar);
"""

ODOO = "Odoo S.A."
OCA_AUTHOR = "Demo Contributors, Odoo Community Association (OCA)"
DEMO_AUTHOR = "SENTINEL-AUTHOR Demo Co"

# name, title, author, license, application, state, depends
MODULES = [
    ("base", "Base", ODOO, "LGPL-3", False, "installed", []),
    ("web", "Web", ODOO, "LGPL-3", False, "installed", ["base"]),
    ("mail", "Discuss", ODOO, "LGPL-3", True, "installed", ["base", "web"]),
    ("sale", "Sales", ODOO, "LGPL-3", True, "installed", ["mail"]),
    ("account", "Invoicing", ODOO, "LGPL-3", True, "installed", ["mail"]),
    ("stock", "Inventory", ODOO, "LGPL-3", True, "installed", ["mail"]),
    ("project", "Project", ODOO, "LGPL-3", True, "installed", ["mail"]),
    # Fake Enterprise modules. Applications first, then technical and bridge modules.
    ("web_enterprise", "Demo Enterprise Theme", ODOO, "OEEL-1", False, "installed", ["web"]),
    (
        "account_accountant",
        "Demo Accounting",
        ODOO,
        "OEEL-1",
        True,
        "installed",
        ["account", "web_enterprise"],
    ),
    ("helpdesk", "Demo Helpdesk", ODOO, "OEEL-1", True, "installed", ["mail", "web_enterprise"]),
    ("documents", "Demo Documents", ODOO, "OEEL-1", True, "installed", ["mail", "web_enterprise"]),
    (
        "sale_subscription",
        "Demo Subscriptions",
        ODOO,
        "OEEL-1",
        True,
        "installed",
        ["sale", "web_enterprise"],
    ),
    ("web_studio", "Demo Studio", ODOO, "OEEL-1", True, "installed", ["web", "web_enterprise"]),
    (
        "account_reports",
        "Demo Accounting Reports",
        ODOO,
        "OEEL-1",
        False,
        "installed",
        ["account_accountant"],
    ),
    (
        "helpdesk_sale_subscription",
        "Demo Helpdesk - Subscriptions",
        ODOO,
        "OEEL-1",
        False,
        "installed",
        ["helpdesk", "sale_subscription"],
    ),
    (
        "documents_account",
        "Demo Documents - Accounting",
        ODOO,
        "OEEL-1",
        False,
        "to upgrade",
        ["documents", "account_accountant"],
    ),
    ("web_gantt", "Demo Gantt View", ODOO, "OEEL-1", False, "installed", ["web"]),
    (
        "stock_barcode",
        "Demo Barcode",
        ODOO,
        "OEEL-1",
        False,
        "installed",
        ["stock", "web_enterprise"],
    ),
    ("planning", "Demo Planning (not installed)", ODOO, "OEEL-1", True, "uninstalled", ["web"]),
    # Community modules whose manifest declares OEEL-1, as in the official images.
    # Only the module names and that licence mirror them; everything else is made up.
    ("account_payment_term", "Demo Payment Terms", ODOO, "OEEL-1", False, "installed", ["account"]),
    (
        "l10n_it_edi_website_sale",
        "Demo Italian Checkout",
        ODOO,
        "OEEL-1",
        False,
        "installed",
        ["account", "sale"],
    ),
    # Community, third-party and custom modules.
    ("web_responsive", "Web Responsive", OCA_AUTHOR, "LGPL-3", False, "installed", ["web"]),
    (
        "demo_connector_pro",
        "Demo Connector Pro",
        "Demo Co Apps",
        "OPL-1",
        False,
        "installed",
        ["sale"],
    ),
    (
        "demo_helpdesk_extra",
        "Demo Helpdesk Extra",
        DEMO_AUTHOR,
        "LGPL-3",
        False,
        "installed",
        ["helpdesk", "sale"],
    ),
    (
        "demo_reporting",
        "Demo Reporting",
        DEMO_AUTHOR,
        "LGPL-3",
        False,
        "installed",
        ["demo_helpdesk_extra"],
    ),
    (
        "demo_partner_codes",
        {"fr_FR": "Codes partenaires de démonstration"},
        DEMO_AUTHOR,
        "LGPL-3",
        False,
        "installed",
        ["sale"],
    ),
    # Studio's bookkeeping entry: not a code module.
    (
        "studio_customization",
        "Studio customizations",
        DEMO_AUTHOR,
        "OPL-1",
        False,
        "installed",
        ["web_studio", "helpdesk"],
    ),
]

# Official localisations whose manifest names another author, and a look-alike that is not
# in the official source (so it must stay "custom"). Authors as in the upstream manifests.
OFFICIAL_OTHER_AUTHOR = {
    "l10n_ar": "ADHOC SA",
    "l10n_de": "openbig.org",
    "l10n_cz": "26HOUSE",
}
NOT_OFFICIAL_LOOK_ALIKE = ("l10n_demo_custom", "Odoo SA")  # no dots: not "Odoo S.A."
COMMUNITY_LICENSED_AS_ENTERPRISE = ("account_payment_term", "l10n_it_edi_website_sale")
# Modules that do not exist in every version.
ONLY_IN_VERSION = {"account_payment_term": ("17.0",)}
# The Community database has a custom module built on one of the modules above.
COMMUNITY_CUSTOM_DEPENDS_ON = {"16.0": "l10n_it_edi_website_sale", "17.0": "account_payment_term"}

# model, label, transient, state, declaring modules in installation order
MODELS = [
    (
        "res.partner",
        "Contact",
        False,
        "base",
        ["base", "mail", "sale", "account", "helpdesk", "documents", "demo_helpdesk_extra"],
    ),
    ("mail.thread", "Email Thread", False, "base", ["mail", "documents"]),
    (
        "sale.order",
        "Sales Order",
        False,
        "base",
        ["sale", "sale_subscription", "documents_account"],
    ),
    ("account.move", "Journal Entry", False, "base", ["account", "account_accountant"]),
    ("account.report", "Accounting Report", False, "base", ["account", "account_reports"]),
    (
        "account.payment.term.line",
        "Payment Terms Line",
        False,
        "base",
        ["account", "account_payment_term"],
    ),
    ("stock.picking", "Transfer", False, "base", ["stock"]),
    ("project.project", "Project", False, "base", ["project"]),
    ("base.language.install", "Install Language", True, "base", ["base"]),
    (
        "helpdesk.ticket",
        "Ticket",
        False,
        "base",
        ["helpdesk", "helpdesk_sale_subscription", "demo_helpdesk_extra"],
    ),
    ("helpdesk.team", "Helpdesk Team", False, "base", ["helpdesk"]),
    ("helpdesk.stage", "Helpdesk Stage", False, "base", ["helpdesk"]),
    ("helpdesk.stage.delete.wizard", "Stage Wizard", True, "base", ["helpdesk"]),
    ("helpdesk.ticket.report", "Ticket Analysis", False, "base", ["helpdesk"]),
    ("documents.document", "Document", False, "base", ["documents", "documents_account"]),
    ("documents.tag", "Document Tag", False, "base", ["documents"]),
    ("documents.mixin", "Document Mixin", False, "base", ["documents"]),
    (
        "sale.subscription.plan",
        "Subscription Plan",
        False,
        "base",
        ["sale_subscription", "helpdesk_sale_subscription"],
    ),
    ("account.reconcile.demo", "Reconciliation Demo", False, "base", ["account_accountant"]),
    ("studio.approval.rule", "Approval Rule", False, "base", ["web_studio"]),
    ("demo.sla.escalation", "SLA Escalation", False, "base", ["demo_helpdesk_extra"]),
    ("x_demo_asset", "Demo Asset", False, "manual", []),
]

# model, field, type, state, store, relation_table, declaring modules
FIELDS = [
    ("res.partner", "name", "char", "base", True, None, ["base"]),
    ("res.partner", "phone", "char", "base", True, None, ["base", "helpdesk"]),
    ("res.partner", "helpdesk_ticket_ids", "one2many", "base", True, None, ["helpdesk"]),
    ("res.partner", "documents_scan", "binary", "base", True, None, ["documents"]),
    ("res.partner", "documents_computed_flag", "boolean", "base", False, None, ["documents"]),
    ("res.partner", "demo_missing_column", "char", "base", True, None, ["documents"]),
    ("res.partner", "demo_escalation_code", "char", "base", True, None, ["demo_helpdesk_extra"]),
    ("res.partner", "x_studio_loyalty_tier", "char", "manual", True, None, []),
    ("res.partner", "x_legacy_code", "char", "manual", True, None, []),
    ("sale.order", "name", "char", "base", True, None, ["sale"]),
    ("sale.order", "partner_id", "many2one", "base", True, None, ["sale"]),
    ("sale.order", "subscription_state", "selection", "base", True, None, ["sale_subscription"]),
    (
        "sale.order",
        "subscription_end_reason",
        "char",
        "base",
        True,
        None,
        ["sale_subscription", "helpdesk_sale_subscription"],
    ),
    (
        "sale.order",
        "documents_tag_ids",
        "many2many",
        "base",
        True,
        "documents_tag_sale_order_rel",
        ["documents_account"],
    ),
    ("sale.order", "documents_unrecorded_ids", "many2many", "base", True, None, ["documents"]),
    (
        "account.move",
        "accountant_review_state",
        "selection",
        "base",
        True,
        None,
        ["account_accountant"],
    ),
    ("account.report", "name", "char", "base", True, None, ["account", "account_reports"]),
    # Filled on every row by a default value, so they say nothing about use.
    ("account.move", "accountant_locked", "boolean", "base", True, None, ["account_accountant"]),
    ("account.move", "accountant_weight", "integer", "base", True, None, ["account_accountant"]),
    (
        "account.payment.term.line",
        "demo_days_offset",
        "integer",
        "base",
        True,
        None,
        ["account_payment_term"],
    ),
    (
        "res.partner",
        "demo_it_checkout_code",
        "char",
        "base",
        True,
        None,
        ["l10n_it_edi_website_sale"],
    ),
    ("mail.thread", "documents_thread_flag", "boolean", "base", True, None, ["documents"]),
    ("base.language.install", "helpdesk_flag", "boolean", "base", True, None, ["helpdesk"]),
    ("helpdesk.ticket", "name", "char", "base", True, None, ["helpdesk"]),
    ("helpdesk.ticket", "demo_sla_level", "integer", "base", True, None, ["demo_helpdesk_extra"]),
    ("helpdesk.ticket", "x_studio_priority_note", "char", "manual", True, None, []),
    ("demo.sla.escalation", "name", "char", "base", True, None, ["demo_helpdesk_extra"]),
    ("x_demo_asset", "x_name", "char", "manual", True, None, []),
    ("x_demo_asset", "x_studio_serial", "char", "manual", True, None, []),
]

# Rows of each table. {i} is the row number.
ROWS = """
INSERT INTO res_partner (name, phone, x_studio_loyalty_tier, x_legacy_code, demo_escalation_code)
SELECT 'SENTINEL-PARTNER Demo Co ' || i, 'SENTINEL-PHONE-' || i,
       CASE WHEN i <= 80 THEN 'SENTINEL-TIER' END,
       CASE WHEN i <= 5 THEN 'SENTINEL-LEGACY' END,
       CASE WHEN i <= 10 THEN 'SENTINEL-CODE' END
FROM generate_series(1, 200) AS i;

INSERT INTO sale_order (name, partner_id, subscription_state)
SELECT 'SENTINEL-ORDER-' || i, 1 + i % 200,
       CASE WHEN i <= 150 THEN 'SENTINEL-STATE' END
FROM generate_series(1, 600) AS i;

INSERT INTO account_move (name, accountant_locked, accountant_weight)
SELECT 'SENTINEL-MOVE-' || i, false, 0 FROM generate_series(1, 100) AS i;
INSERT INTO account_reconcile_demo (name)
SELECT 'SENTINEL-RECONCILE-' || i FROM generate_series(1, 2) AS i;
INSERT INTO account_payment_term_line (demo_days_offset) SELECT i FROM generate_series(1, 6) AS i;
UPDATE res_partner SET demo_it_checkout_code = 'SENTINEL-CHECKOUT' WHERE id <= 20;

INSERT INTO helpdesk_ticket (name, x_studio_priority_note)
SELECT 'SENTINEL-TICKET Demo Co outage ' || i, CASE WHEN i <= 40 THEN 'SENTINEL-NOTE' END
FROM generate_series(1, 320) AS i;

INSERT INTO helpdesk_team (name) SELECT 'SENTINEL-TEAM-' || i FROM generate_series(1, 3) AS i;
INSERT INTO helpdesk_stage (name) SELECT 'SENTINEL-STAGE-' || i FROM generate_series(1, 5) AS i;
INSERT INTO helpdesk_stage_delete_wizard SELECT i FROM generate_series(1, 7) AS i;
INSERT INTO documents_document (name)
SELECT 'SENTINEL-DOCUMENT-' || i FROM generate_series(1, 450) AS i;
INSERT INTO documents_tag (name) SELECT 'SENTINEL-TAG-' || i FROM generate_series(1, 8) AS i;
INSERT INTO documents_tag_sale_order_rel
SELECT i, 1 + i % 8 FROM generate_series(1, 30) AS i;
INSERT INTO sale_subscription_plan (name)
SELECT 'SENTINEL-PLAN-' || i FROM generate_series(1, 4) AS i;
INSERT INTO demo_sla_escalation (name)
SELECT 'SENTINEL-ESCALATION-' || i FROM generate_series(1, 25) AS i;
INSERT INTO x_demo_asset (x_name)
SELECT 'SENTINEL-ASSET-' || i FROM generate_series(1, 15) AS i;

INSERT INTO ir_attachment (name, res_model, res_field, res_id, file_size)
SELECT 'SENTINEL-FILE-' || i || '.pdf', 'helpdesk.ticket', NULL, i, 1000
FROM generate_series(1, 40) AS i;
INSERT INTO ir_attachment (name, res_model, res_field, res_id, file_size)
SELECT 'SENTINEL-FILE-' || i || '.pdf', 'documents.document', NULL, i, 2048
FROM generate_series(1, 450) AS i;
INSERT INTO ir_attachment (name, res_model, res_field, res_id, file_size)
SELECT 'documents_scan', 'res.partner', 'documents_scan', i, 500
FROM generate_series(1, 12) AS i;
INSERT INTO ir_attachment (name, res_model, res_field, res_id, file_size)
SELECT 'SENTINEL-QUOTE-' || i || '.pdf', 'sale.order', NULL, i, 300
FROM generate_series(1, 7) AS i;

INSERT INTO mail_message (model, res_id, subject, body)
SELECT m.model, i, 'SENTINEL-SUBJECT', 'SENTINEL-BODY'
FROM (VALUES ('helpdesk.ticket', 900), ('documents.document', 60), ('sale.order', 100),
             ('res.partner', 50)) AS m (model, total),
     LATERAL generate_series(1, m.total) AS i;

INSERT INTO ir_config_parameter (key, value) VALUES ('demo.secret', 'SENTINEL-SECRET');
"""

# Who owns an external identifier decides whether a record counts as user data.
RECORD_IDENTIFIERS = """
-- Installed by modules: defaults that say nothing about use.
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'helpdesk', 'team_' || id, 'helpdesk.team', id FROM helpdesk_team;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'helpdesk', 'stage_' || id, 'helpdesk.stage', id FROM helpdesk_stage;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'sale_subscription', 'plan_default', 'sale.subscription.plan', id
FROM sale_subscription_plan WHERE id = 1;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'documents', 'tag_' || id, 'documents.tag', id FROM documents_tag WHERE id <= 3;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'account_accountant', 'reconcile_' || id, 'account.reconcile.demo', id
FROM account_reconcile_demo;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'demo_helpdesk_extra', 'escalation_' || id, 'demo.sla.escalation', id
FROM demo_sla_escalation WHERE id <= 5;
-- Not installed by a module: an import, an export, or a module that is gone.
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT '__import__', 'tag_' || id, 'documents.tag', id FROM documents_tag WHERE id IN (4, 5);
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT 'planning', 'tag_' || id, 'documents.tag', id FROM documents_tag WHERE id = 6;
INSERT INTO ir_model_data (module, name, model, res_id)
SELECT '__export__', 'ticket_' || id, 'helpdesk.ticket', id FROM helpdesk_ticket WHERE id <= 10;
"""


def _translated(text):
    return Json(text if isinstance(text, dict) else {"en_US": text})


def _catalog(version, edition):
    """The modules, models and fields of one demo database."""
    modules = [m for m in MODULES if version in ONLY_IN_VERSION.get(m[0], VERSIONS)]
    if edition == "community":
        # No Enterprise module, nothing that depends on one, and no Studio.
        left_out = ("demo_helpdesk_extra", "demo_reporting", "studio_customization")
        modules = [
            m
            for m in modules
            if (m[3] != "OEEL-1" or m[0] in COMMUNITY_LICENSED_AS_ENTERPRISE)
            and m[0] not in left_out
        ]
        for name, author in OFFICIAL_OTHER_AUTHOR.items():
            modules.append(
                (name, "Demo " + name, author, "LGPL-3", False, "installed", ["account"])
            )
        modules.append(
            (
                NOT_OFFICIAL_LOOK_ALIKE[0],
                "Demo Localisation",
                NOT_OFFICIAL_LOOK_ALIKE[1],
                "LGPL-3",
                False,
                "installed",
                ["account"],
            )
        )
        modules.append(
            (
                "demo_term_extra",
                "Demo Term Extra",
                DEMO_AUTHOR,
                "LGPL-3",
                False,
                "installed",
                [COMMUNITY_CUSTOM_DEPENDS_ON[version]],
            )
        )
    present = {m[0] for m in modules}
    community = edition == "community"

    models = []
    for model, label, transient, state, declaring in MODELS:
        declaring = [m for m in declaring if m in present]
        if (declaring or state == "manual") and not (community and model == "x_demo_asset"):
            models.append((model, label, transient, state, declaring))
    model_names = {m[0] for m in models}

    fields = []
    for model, field, ttype, state, store, relation_table, declaring in FIELDS:
        declaring = [m for m in declaring if m in present]
        if community and field.startswith("x_studio_"):
            continue
        if model in model_names and (declaring or state == "manual"):
            fields.append((model, field, ttype, state, store, relation_table, declaring))
    return modules, models, fields


class _Builder:
    def __init__(self, cursor, version, edition):
        self.cursor = cursor
        self.version = version
        self.module_list, self.model_list, self.field_list = _catalog(version, edition)

    def insert(self, table, **values):
        columns = ", ".join(values)
        placeholders = ", ".join(["%s"] * len(values))
        self.cursor.execute(
            "INSERT INTO %s (%s) VALUES (%s) RETURNING id" % (table, columns, placeholders),
            list(values.values()),
        )
        return self.cursor.fetchone()[0]

    def xmlid(self, module, name, model, res_id):
        self.insert("ir_model_data", module=module, name=name, model=model, res_id=res_id)

    def modules(self):
        ids = {}
        for name, title, author, license_name, application, state, _depends in self.module_list:
            installed = state != "uninstalled"
            ids[name] = self.insert(
                "ir_module_module",
                name=name,
                shortdesc=_translated(title),
                author=author,
                license=license_name,
                application=application,
                state=state,
                latest_version="%s.1.3" % self.version if installed else None,
            )
        for name, *_rest, depends in self.module_list:
            for dependency in depends:
                self.insert("ir_module_module_dependency", module_id=ids[name], name=dependency)

    def models_and_fields(self):
        model_ids = {}
        for model, label, transient, state, declaring in self.model_list:
            model_ids[model] = self.insert(
                "ir_model",
                model=model,
                name=_translated(label),
                state=state,
                transient=transient,
            )
            for module in declaring:
                name = "model_%s" % model.replace(".", "_")
                self.xmlid(module, name, "ir.model", model_ids[model])
        self.field_ids = {}
        for model, field, ttype, state, store, relation_table, declaring in self.field_list:
            field_id = self.insert(
                "ir_model_fields",
                model=model,
                model_id=model_ids[model],
                name=field,
                field_description=_translated(field.replace("_", " ").title()),
                ttype=ttype,
                state=state,
                store=store,
                relation_table=relation_table,
            )
            self.field_ids[(model, field)] = field_id
            for module in declaring:
                name = "field_%s__%s" % (model.replace(".", "_"), field)
                self.xmlid(module, name, "ir.model.fields", field_id)
        return model_ids

    def view(self, name, model, inherit_id=None, view_type="form"):
        return self.insert(
            "ir_ui_view",
            name=name,
            model=model,
            inherit_id=inherit_id,
            type=view_type,
            arch_db=Json({"en_US": "<form string='SENTINEL-ARCH'/>"}),
        )

    def studio(self, model_ids):
        partner_form = self.view("res.partner.form", "res.partner")
        self.xmlid("base", "view_partner_form", "ir.ui.view", partner_form)
        ticket_form = self.view("helpdesk.ticket.form", "helpdesk.ticket")
        self.xmlid("helpdesk", "helpdesk_ticket_view_form", "ir.ui.view", ticket_form)

        # Identifier names created by Studio can contain user-entered words.
        def studio_xmlid(model, res_id):
            studio_xmlid.number += 1
            name = "sentinel_xmlid_%d" % studio_xmlid.number
            self.xmlid("studio_customization", name, model, res_id)

        studio_xmlid.number = 0

        studio_xmlid("ir.model", model_ids["x_demo_asset"])
        for key in (
            ("x_demo_asset", "x_name"),
            ("x_demo_asset", "x_studio_serial"),
            ("res.partner", "x_studio_loyalty_tier"),
            ("helpdesk.ticket", "x_studio_priority_note"),
        ):
            studio_xmlid("ir.model.fields", self.field_ids[key])

        asset_form = self.view("Default form view for x_demo_asset", "x_demo_asset")
        partner_custom = self.view(
            "Studio: res.partner.form customization", "res.partner", partner_form
        )
        ticket_custom = self.view(
            "Studio: helpdesk.ticket.form customization", "helpdesk.ticket", ticket_form
        )
        ticket_second = self.view(
            "Studio: helpdesk.ticket.form second layer", "helpdesk.ticket", ticket_custom
        )
        for view_id in (asset_form, partner_custom, ticket_custom, ticket_second):
            studio_xmlid("ir.ui.view", view_id)

        for _ in range(2):
            menu = self.insert("ir_ui_menu", name=_translated("SENTINEL-MENU"))
            studio_xmlid("ir.ui.menu", menu)
        action = self.insert("ir_act_window", name=_translated("SENTINEL-ACTION"))
        studio_xmlid("ir.actions.act_window", action)
        studio_xmlid("ir.model.access", 9001)
        studio_xmlid("ir.filters", 9002)


def _check_name(dbname):
    if not SAFE_DATABASE_NAME.fullmatch(dbname):
        raise ValueError(
            "refusing to rebuild %r: the name must start with er_demo_ or er_test_" % dbname
        )


def drop_database(admin_dsn, dbname):
    _check_name(dbname)
    connection = psycopg2.connect(admin_dsn)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % dbname)
    finally:
        connection.close()


def build_demo_database(admin_dsn, version, dbname, edition="enterprise"):
    """(Re)build ``dbname`` and return a connection string for it."""
    if version not in VERSIONS:
        raise ValueError("version must be one of %s" % ", ".join(VERSIONS))
    if edition not in EDITIONS:
        raise ValueError("edition must be one of %s" % ", ".join(EDITIONS))
    drop_database(admin_dsn, dbname)
    connection = psycopg2.connect(admin_dsn)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("CREATE DATABASE \"%s\" ENCODING 'UTF8' TEMPLATE template0" % dbname)
    finally:
        connection.close()

    dsn = make_dsn(admin_dsn, dbname=dbname)
    connection = psycopg2.connect(dsn)
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute(CATALOG)
            cursor.execute(DATA_TABLES)
            builder = _Builder(cursor, version, edition)
            builder.modules()
            model_ids = builder.models_and_fields()
            if edition == "enterprise":
                builder.studio(model_ids)
            cursor.execute(ROWS)
            if edition == "enterprise":
                cursor.execute(RECORD_IDENTIFIERS)
    finally:
        connection.close()
    return dsn


def main():
    parser = argparse.ArgumentParser(description="Build a made-up demo database.")
    parser.add_argument("--version", choices=["16", "17"], default="17")
    parser.add_argument("--edition", choices=EDITIONS, default="enterprise")
    parser.add_argument("--dbname", help="default: er_demo_v<version> or er_demo_ce_v<version>")
    parser.add_argument(
        "--admin-dsn",
        default=os.environ.get("EDITION_READINESS_TEST_DSN", DEFAULT_ADMIN_DSN),
        help="a role allowed to create databases (default: the docker compose server)",
    )
    args = parser.parse_args()
    prefix = "er_demo_ce_v" if args.edition == "community" else "er_demo_v"
    dbname = args.dbname or prefix + args.version
    series = "%s.0" % args.version
    build_demo_database(args.admin_dsn, series, dbname, args.edition)
    print(json.dumps({"database": dbname, "version": series, "edition": args.edition}))


if __name__ == "__main__":
    main()
