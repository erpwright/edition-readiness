"""The README must stay true: role set-up, options and neutral wording."""

import pathlib
import re

import pytest

import edition_readiness
from edition_readiness.cli import build_parser
from edition_readiness.report import build_document, render_html, to_json

from .conftest import admin_execute, with_dbname
from .readme import README, readonly_role_statements

ROOT = README.parent
ROLE = "er_test_readme_ro"
BANNED = ("unlock", "crack", "free alternative", "escape")


@pytest.fixture
def readme_role(scratch_dsn):
    admin_execute(scratch_dsn, "DROP ROLE IF EXISTS %s" % ROLE)
    admin_execute(
        scratch_dsn, *readonly_role_statements("er_test_scratch", ROLE, "er_test_password")
    )
    yield with_dbname(scratch_dsn, user=ROLE, password="er_test_password")
    admin_execute(scratch_dsn, "DROP OWNED BY %s" % ROLE, "DROP ROLE %s" % ROLE)


def test_scan_with_the_documented_role_is_complete(readme_role, scan, result17):
    result = scan(readme_role)
    assert result.warnings == []
    assert result.summary.to_dict() == result17.summary.to_dict()
    assert [f.to_dict() for f in result.removed_fields] == [
        f.to_dict() for f in result17.removed_fields
    ]


def test_the_documented_role_cannot_write_even_without_the_tool(readme_role):
    import psycopg2

    connection = psycopg2.connect(readme_role)
    try:
        cursor = connection.cursor()
        # Even after switching the session default off, privileges still refuse the write.
        cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE")
        connection.commit()
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cursor.execute("DELETE FROM helpdesk_ticket")
        connection.rollback()
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cursor.execute("SELECT * FROM ir_config_parameter")
    finally:
        connection.close()


def test_readme_covers_what_acceptance_asks_for():
    text = README.read_text(encoding="utf-8")
    for heading in (
        "## What it reads, and what it never does",
        "## Requirements",
        "## Install",
        "## Create a read-only database role",
        "## Run a scan",
        "## Known limitations",
        "## Licence",
    ):
        assert heading in text
    # What a stranger needs to know before they install it.
    assert "pip install edition-readiness" in text
    assert "Install it from PyPI:" in text
    assert "after the first release" not in text.lower()
    assert "https://erpwright.com" in text


def test_the_development_notes_are_kept_out_of_the_readme():
    """The README is also the page on PyPI: no development set-up there."""
    readme = README.read_text(encoding="utf-8")
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "## Run the tests" in contributing
    for heading in ("## Run the tests", "## Layout", "## Try it on the demo database"):
        assert heading not in readme
    assert "CONTRIBUTING.md" in readme


def test_the_links_of_the_readme_work_on_pypi():
    """PyPI shows the README outside the repository: a relative link would be broken."""
    text = README.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", text):
        assert target.startswith(("https://", "mailto:")), target


def test_security_policy_names_a_private_channel():
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "private vulnerability reporting" in text.lower()
    assert "Report a vulnerability" in text
    assert "TODO" not in text


def test_readme_documents_every_scan_option():
    text = README.read_text(encoding="utf-8")
    scan = build_parser()._subparsers._group_actions[0].choices["scan"]
    options = [o for action in scan._actions for o in action.option_strings if o.startswith("--")]
    for option in options:
        if option != "--help":
            assert "`%s" % option in text or " %s " % option in text, option


@pytest.mark.parametrize(
    "name", ["README.md", "pyproject.toml", "CHANGELOG.md", "SECURITY.md", "CONTRIBUTING.md"]
)
def test_neutral_wording(name):
    text = (ROOT / name).read_text(encoding="utf-8").lower()
    for word in BANNED:
        assert word not in text, word


def test_neutral_wording_in_report_content(result17):
    """What a reader of the report sees, and the data files it is built from."""
    package = pathlib.Path(edition_readiness.__file__).parent
    branding = {"brand": "Demo", "website": "https://example.test", "email": ""}
    document = build_document(result17, "edition-readiness", "0", "2026-01-01T00:00:00+00:00")
    texts = {"html": render_html(document, "full", branding), "json": to_json(document)}
    for path in (package / "data").iterdir():
        texts[path.name] = path.read_text(encoding="utf-8")
    for name, text in texts.items():
        for word in BANNED:
            assert word not in text.lower(), "%s: %s" % (name, word)


def test_no_trademark_in_any_name():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    name = re.search(r'^name = "([^"]+)"', pyproject, re.MULTILINE).group(1)
    script = re.search(r"^\[project\.scripts\]\n([\w-]+) =", pyproject, re.MULTILINE).group(1)
    for value in (name, script, edition_readiness.TOOL_NAME, edition_readiness.__name__):
        assert "odoo" not in value.lower()
    assert name == script == edition_readiness.TOOL_NAME
