"""Optional: the same detection against the schema of a real Community Edition.

    pytest -m slow

Installs versions 16 and 17 from the official Docker images into throwaway databases on
the docker compose server. Made-up Enterprise catalog entries are then added by taking
over the declarations of a few real Community models, fields and views, so that every
count can be compared with one made directly in SQL.
"""

import json
import pathlib
import subprocess
import sys

import psycopg2
import pytest
from psycopg2.extensions import make_dsn

from .conftest import admin_execute
from .fixtures.demo_db import DEFAULT_ADMIN_DSN, drop_database
from .readme import readonly_role_statements

pytestmark = pytest.mark.slow

ROOT = pathlib.Path(__file__).resolve().parent.parent
# l10n_it_edi and website_sale make Odoo install l10n_it_edi_website_sale by itself.
APPS = "base,web,mail,sale_management,account,stock,project,l10n_it_edi,website_sale"
# Modules of these Community images whose manifest declares OEEL-1, once APPS are
# installed. Written out here independently of the bundled exception list.
LICENSED_IN_COMMUNITY_IMAGE = {
    "16": ["l10n_it_edi_website_sale"],
    "17": ["account_payment_term", "l10n_it_edi_website_sale"],
}
ROLE = "er_test_real_ro"


def compose(*arguments, stdin=None):
    completed = subprocess.run(
        ["docker", "compose", "--profile", "slow", *arguments],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    assert completed.returncode == 0, completed.stdout[-4000:] + completed.stderr[-4000:]
    return completed.stdout


def odoo_shell(series, database, script):
    source = (ROOT / "tests" / "real_odoo" / script).read_text(encoding="utf-8")
    return compose(
        "run",
        "--rm",
        "-T",
        "odoo%s" % series,
        "odoo",
        "shell",
        "-d",
        database,
        "--no-http",
        "--log-level=warn",
        stdin=source,
    )


def marked_line(output, marker):
    lines = [line for line in output.splitlines() if line.startswith(marker + "=")]
    assert lines, "no %s line in:\n%s" % (marker, output[-4000:])
    return lines[-1].split("=", 1)[1]


def query(dsn, sql, params=None):
    connection = psycopg2.connect(dsn)
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        connection.close()


def one(dsn, sql, params=None):
    return query(dsn, sql, params)[0][0]


def cli_scan(dsn, folder, name, *extra):
    path = folder / ("%s.json" % name)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "edition_readiness.cli",
            "scan",
            "--dsn",
            dsn,
            "--json",
            str(path),
            "--out",
            str(folder / ("%s.html" % name)),
            *extra,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert completed.returncode == 0, completed.stderr
    html = (folder / ("%s.html" % name)).read_text(encoding="utf-8")
    data = path.read_text(encoding="utf-8")
    assert "sentinel" not in (html + data).lower()
    return json.loads(data)


def take_over(module, model, name):
    """SQL making ``module`` the only declarer of the identifier ``name``."""
    return (
        "WITH gone AS (DELETE FROM ir_model_data WHERE model = '%(model)s' "
        "AND name = '%(name)s' RETURNING res_id) "
        "INSERT INTO ir_model_data (module, name, model, res_id) "
        "SELECT DISTINCT '%(module)s', '%(name)s', '%(model)s', res_id FROM gone"
        % {"module": module, "model": model, "name": name}
    )


def add_fake_enterprise(dsn, tag_parent_view):
    statements = []
    for name, license_name, application, author, depends in (
        ("web_enterprise", "OEEL-1", False, "Odoo S.A.", ["web"]),
        ("demo_ee_app", "OEEL-1", True, "Odoo S.A.", ["project", "web_enterprise"]),
        ("demo_dependent", "LGPL-3", False, "Demo Co", ["demo_ee_app"]),
    ):
        statements.append(
            "INSERT INTO ir_module_module (name, state, license, application, author, "
            "shortdesc, latest_version) VALUES ('%s', 'installed', '%s', %s, '%s', "
            "'{\"en_US\": \"Demo\"}', '1.0')" % (name, license_name, application, author)
        )
        statements += [
            "INSERT INTO ir_module_module_dependency (module_id, name) "
            "SELECT id, '%s' FROM ir_module_module WHERE name = '%s'" % (dependency, name)
            for dependency in depends
        ]
    statements += [
        take_over("demo_ee_app", "ir.model", "model_project_tags"),
        take_over("demo_ee_app", "ir.model.fields", "field_res_partner__category_id"),
        take_over("demo_ee_app", "ir.model.fields", "field_res_partner__image_1920"),
        "UPDATE ir_model_data SET module = 'demo_ee_app' WHERE model = 'ir.ui.view' "
        "AND module <> 'studio_customization' AND res_id = %d" % tag_parent_view,
        "INSERT INTO mail_message (model, res_id, message_type, body) "
        "SELECT 'project.tags', id, 'comment', 'SENTINEL-BODY' FROM project_tags",
    ]
    admin_execute(dsn, *statements)


@pytest.fixture(scope="module")
def database_server():
    compose("up", "-d", "--wait", "db")
    if not query(DEFAULT_ADMIN_DSN, "SELECT 1 FROM pg_roles WHERE rolname = 'er_odoo'"):
        admin_execute(DEFAULT_ADMIN_DSN, "CREATE ROLE er_odoo LOGIN CREATEDB PASSWORD 'er_odoo'")


@pytest.mark.parametrize("series", ["16", "17"])
def test_against_real_community_schema(series, database_server, tmp_path):
    database = "er_test_real_v%s" % series
    drop_database(DEFAULT_ADMIN_DSN, database)
    compose(
        "run",
        "--rm",
        "-T",
        "odoo%s" % series,
        "odoo",
        "-d",
        database,
        "-i",
        APPS,
        "--without-demo=all",
        "--stop-after-init",
        "--log-level=warn",
    )
    dsn = make_dsn(DEFAULT_ADMIN_DSN, dbname=database)
    tag_parent_view = int(
        marked_line(odoo_shell(series, database, "orm_setup.py"), "TAG_PARENT_VIEW")
    )

    # 1. A real Community database: Community, nothing removed, no effort figure.
    licensed = LICENSED_IN_COMMUNITY_IMAGE[series]
    before = cli_scan(dsn, tmp_path, "community")
    # Matching in a real database also proves the author condition: these manifests
    # name no author, and Odoo records "Odoo S.A." for them.
    assert [m["module"] for m in before["reclassified_modules"]] == licensed
    assert before["overview"]["series"] == "%s.0" % series
    assert before["overview"]["edition"] == "community"
    assert before["summary"]["enterprise_modules"] == 0
    assert before["summary"]["effort_low_h"] is None
    assert before["effort"]["applicable"] is False and before["effort"]["lines"] == []
    assert before["dependent_modules"] == []
    assert before["removed_models"] == [] and before["removed_fields"] == []
    assert before["warnings"] == []
    # Some official modules (mostly localisations) name another author in their manifest.
    other_author = {
        row[0]
        for row in query(
            dsn,
            "SELECT name FROM ir_module_module WHERE state = 'installed' "
            "AND coalesce(author, '') NOT LIKE %s",
            ("%Odoo S.A.%",),
        )
    }
    assert "l10n_it" in other_author and not other_author & set(licensed)
    # The list of the official source recognises them: every module is Odoo Community.
    assert {m["category"] for m in before["modules"]} == {"odoo_community"}
    assert before["ce_module_list"]["available"] is True
    assert before["ce_module_list"]["recognised_by_name"] == sorted(other_author)
    assert before["overview"]["modules_by_category"]["custom_or_other"] == 0

    # Without the list, the same modules look custom.
    no_list = tmp_path / "no_list.json"
    no_list.write_text('{"versions": {}}', encoding="utf-8")
    by_author = cli_scan(dsn, tmp_path, "by_author", "--ce-modules", str(no_list))
    assert {m["module"] for m in by_author["modules"] if m["category"] == "custom_or_other"} == (
        other_author
    )

    # Without the exceptions, the same real database shows the false positive.
    header = tmp_path / "no_exceptions.csv"
    header.write_text("module,versions,reason,evidence,checked\n", encoding="utf-8")
    raw = cli_scan(dsn, tmp_path, "unfiltered", "--license-exceptions", str(header))
    assert raw["overview"]["edition"] == "unclear"
    assert [m["module"] for m in raw["modules"] if m["category"] == "enterprise"] == licensed
    assert raw["summary"]["effort_low_h"] > 0
    print(
        "series %s without exceptions: %g-%g h"
        % (series, raw["summary"]["effort_low_h"], raw["summary"]["effort_high_h"])
    )

    assert [m["model"] for m in before["studio"]["models"]] == ["x_demo_asset"]
    manual = {(f["model"], f["field"]) for f in before["studio"]["fields"]}
    assert {
        ("res.partner", "x_studio_tier"),
        ("project.tags", "x_studio_tag_note"),
        ("x_demo_asset", "x_studio_serial"),
    } == manual
    assert before["studio"]["high_risk_items"] == 0

    # 2. With fake Enterprise entries, scanned through the role the README describes.
    add_fake_enterprise(dsn, tag_parent_view)
    admin_execute(DEFAULT_ADMIN_DSN, "DROP ROLE IF EXISTS %s" % ROLE)
    admin_execute(dsn, *readonly_role_statements(database, ROLE, "er_test_password"))
    try:
        after = cli_scan(
            make_dsn(dsn, user=ROLE, password="er_test_password"), tmp_path, "enterprise"
        )
        check_enterprise(dsn, after)
        assert [m["module"] for m in after["reclassified_modules"]] == licensed

        # 3. The same core on env.cr inside Odoo gives the same answer.
        output = odoo_shell(series, database, "run_core_in_odoo.py")
        in_odoo = json.loads(marked_line(output, "RESULT"))
        for key in ("summary", "removed_models", "removed_fields", "studio", "effort"):
            assert in_odoo[key] == after[key], key
        print("series %s: core ran on Python %s" % (series, marked_line(output, "PYTHON")))
    finally:
        admin_execute(dsn, "DROP OWNED BY %s" % ROLE, "DROP ROLE %s" % ROLE)
    drop_database(DEFAULT_ADMIN_DSN, database)


def check_enterprise(dsn, after):
    assert after["warnings"] == [], after["warnings"]
    assert after["overview"]["edition"] == "enterprise"
    enterprise = [m["module"] for m in after["modules"] if m["category"] == "enterprise"]
    assert enterprise == ["demo_ee_app", "web_enterprise"]
    assert [m["module"] for m in after["dependent_modules"]] == ["demo_dependent"]

    models = {m["model"]: m for m in after["removed_models"]}
    assert set(models) == {"project.tags"}
    tags = models["project.tags"]
    assert tags["rows"]["value"] == one(dsn, "SELECT count(*) FROM project_tags") == 6
    assert tags["attachments"]["value"] == 1 and tags["attachment_bytes"] == 5
    assert tags["messages"]["value"] == one(
        dsn, "SELECT count(*) FROM mail_message WHERE model = 'project.tags'"
    )

    fields = {"%s.%s" % (f["model"], f["field"]): f for f in after["removed_fields"]}
    category = fields["res.partner.category_id"]
    relation = one(
        dsn,
        "SELECT relation_table FROM ir_model_fields "
        "WHERE model = 'res.partner' AND name = 'category_id'",
    )
    assert category["storage"] == "relation_table" and category["relation_table"] == relation
    assert category["values"]["value"] == one(dsn, 'SELECT count(*) FROM "%s"' % relation) == 18
    image = fields["res.partner.image_1920"]
    assert image["storage"] == "attachment"
    assert image["values"]["value"] == one(
        dsn,
        "SELECT count(*) FROM ir_attachment "
        "WHERE res_model = 'res.partner' AND res_field = 'image_1920'",
    )
    assert image["values"]["value"] >= 4

    risky_fields = {(f["model"], f["field"]) for f in after["studio"]["fields"] if f["high_risk"]}
    assert risky_fields == {("project.tags", "x_studio_tag_note")}
    risky_views = [v["view"] for v in after["studio"]["views"] if v["high_risk"]]
    assert risky_views == ["Studio: tag customization"]
    application = {a["module"]: a for a in after["enterprise_applications"]}["demo_ee_app"]
    assert application["has_data"] and application["mapping"] is None
