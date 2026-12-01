"""The constraints that make the tool safe to point at a database."""

import ast
import pathlib
import re

import psycopg2
import pytest

import edition_readiness
from edition_readiness.cli import connect

from .conftest import RecordingCursor

PACKAGE = pathlib.Path(edition_readiness.__file__).parent
CORE = PACKAGE / "core"
WRITE_WORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|COPY|GRANT)\b", re.IGNORECASE
)


def _sources(folder, pattern="*.py"):
    files = sorted(folder.rglob(pattern))
    assert files, "nothing to scan in %s" % folder
    return {path: path.read_text(encoding="utf-8") for path in files}


def test_core_source_has_no_write_keywords():
    """The whole file is scanned, comments included, so that grep gives the same answer."""
    found = [
        "%s:%d: %s" % (path.name, number, line.strip())
        for path, text in _sources(CORE).items()
        for number, line in enumerate(text.splitlines(), 1)
        if WRITE_WORDS.search(line)
    ]
    assert found == []


def test_the_keyword_scan_would_catch_a_write():
    assert WRITE_WORDS.search('db.rows("delete FROM x")')
    assert not WRITE_WORDS.search("create_uid, updated_at, dropped")


@pytest.mark.parametrize("estimate_counts", [False, True])
def test_every_statement_sent_is_a_select(demo_dsns, scan, estimate_counts):
    cursors = []

    def record(cursor):
        cursors.append(RecordingCursor(cursor))
        return cursors[-1]

    for dsn in demo_dsns.values():
        scan(dsn, estimate_counts=estimate_counts, wrap=record)
    statements = [s for cursor in cursors for s in cursor.statements]
    assert len(statements) > 20
    for statement in statements:
        assert statement.lstrip().upper().startswith("SELECT "), statement
        assert ";" not in statement, statement
        assert "ir_config_parameter" not in statement


def test_cli_connection_settings(demo_dsns):
    connection = connect(demo_dsns["17.0"], timeout_seconds=12)
    try:
        with connection.cursor() as cursor:
            for setting, expected in (
                ("default_transaction_read_only", "on"),
                ("transaction_read_only", "on"),
                ("statement_timeout", "12s"),
                ("application_name", "edition-readiness"),
            ):
                cursor.execute("SELECT current_setting(%s)", (setting,))
                assert cursor.fetchone()[0] == expected, setting
    finally:
        connection.close()


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE er_write_probe (id integer)",
        "INSERT INTO helpdesk_team (name) VALUES ('x')",
        "UPDATE res_partner SET name = 'x'",
        "DELETE FROM helpdesk_ticket",
        "TRUNCATE helpdesk_stage",
        "DROP TABLE documents_tag",
    ],
)
def test_postgresql_rejects_writes_on_the_cli_connection(demo_dsns, statement):
    # The test role is a superuser: only the read-only setting can be refusing this.
    connection = connect(demo_dsns["17.0"])
    try:
        with connection.cursor() as cursor:
            with pytest.raises(psycopg2.errors.ReadOnlySqlTransaction):
                cursor.execute(statement)
    finally:
        connection.close()


def test_options_in_the_dsn_cannot_turn_read_only_off(demo_dsns):
    dsn = demo_dsns["17.0"] + " options='-c default_transaction_read_only=off'"
    connection = connect(dsn)
    try:
        with connection.cursor() as cursor:
            with pytest.raises(psycopg2.errors.ReadOnlySqlTransaction):
                cursor.execute("CREATE TABLE er_write_probe (id integer)")
    finally:
        connection.close()


@pytest.mark.parametrize("word", ["ir_config_parameter", "publisher_warranty"])
def test_licence_and_statistics_mechanisms_are_never_referenced(word):
    for path, text in _sources(PACKAGE).items():
        assert word not in text, path


def _imports(text):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


def test_nothing_can_reach_the_network():
    forbidden = {
        "socket",
        "ssl",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "xmlrpc",
        "webbrowser",
        "requests",
        "httpx",
        "aiohttp",
        "subprocess",
        "asyncio",
    }
    for path, text in _sources(PACKAGE).items():
        assert not forbidden & set(_imports(text)), path


def test_the_only_third_party_import_is_psycopg2_in_the_cli():
    import sys

    for path, text in _sources(PACKAGE).items():
        third_party = {m for m in _imports(text) if m not in sys.stdlib_module_names}
        assert third_party == ({"psycopg2"} if path.name == "cli.py" else set()), path
