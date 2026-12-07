"""Shared fixtures. Tests that need PostgreSQL fail, not skip, when it is missing."""

import os

import psycopg2
import pytest
from psycopg2.extensions import make_dsn

from edition_readiness.cli import connect, data_path
from edition_readiness.core import (
    AuditOptions,
    load_ce_modules,
    load_license_exceptions,
    load_mapping,
    load_weights,
    run_audit,
)
from tests.fixtures.demo_db import DEFAULT_ADMIN_DSN, build_demo_database, drop_database

ADMIN_DSN = os.environ.get("EDITION_READINESS_TEST_DSN", DEFAULT_ADMIN_DSN)
VERSIONS = ("16.0", "17.0")


class RecordingCursor:
    """Passes statements through to a real cursor and remembers them."""

    def __init__(self, cursor):
        self._cursor = cursor
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append(sql)
        return self._cursor.execute(sql, params)

    def fetchall(self):
        return self._cursor.fetchall()


def admin_execute(dsn, *statements):
    """Run set-up statements outside the read-only connection."""
    connection = psycopg2.connect(dsn)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
    finally:
        connection.close()


@pytest.fixture(scope="session")
def admin_dsn():
    try:
        psycopg2.connect(ADMIN_DSN, connect_timeout=5).close()
    except psycopg2.OperationalError as exc:
        pytest.fail(
            "PostgreSQL is not reachable. Start it with 'docker compose up -d --wait db' "
            "or set EDITION_READINESS_TEST_DSN.\n%s" % exc,
            pytrace=False,
        )
    return ADMIN_DSN


@pytest.fixture(scope="session")
def mapping():
    return load_mapping(data_path("ee_ce_map.csv"))


@pytest.fixture(scope="session")
def weights():
    return load_weights(data_path("effort_weights.json"))


@pytest.fixture(scope="session")
def ce_modules():
    return load_ce_modules(data_path("ce_modules.json"))


@pytest.fixture(scope="session")
def license_exceptions():
    return load_license_exceptions(data_path("ce_license_exceptions.csv"))


@pytest.fixture(scope="session")
def demo_dsns(admin_dsn):
    """One database per version, shared by tests that only read."""
    names = {version: "er_test_v%s" % version[:2] for version in VERSIONS}
    dsns = {v: build_demo_database(admin_dsn, v, name) for v, name in names.items()}
    yield dsns
    for name in names.values():
        drop_database(admin_dsn, name)


@pytest.fixture(scope="session")
def community_dsns(admin_dsn):
    """Made-up Community databases with accounting and licensed Community modules."""
    names = {version: "er_test_ce_v%s" % version[:2] for version in VERSIONS}
    dsns = {v: build_demo_database(admin_dsn, v, name, "community") for v, name in names.items()}
    yield dsns
    for name in names.values():
        drop_database(admin_dsn, name)


@pytest.fixture
def scratch_dsn(admin_dsn):
    """A private 17.0 database that a test may change."""
    yield build_demo_database(admin_dsn, "17.0", "er_test_scratch")
    drop_database(admin_dsn, "er_test_scratch")


@pytest.fixture(scope="session")
def scan(mapping, weights, license_exceptions, ce_modules):
    """``scan(dsn, ...)`` through the same connection the command line uses.

    ``exceptions`` replaces the bundled licence exceptions and ``official`` the bundled
    list of official Community modules; ``{}`` applies none. The upgrade part runs only
    when ``upgrade_data`` is given, so that the other tests do not depend on the bundled
    lists of OCA modules and renames.
    """

    def run(
        dsn,
        estimate_counts=False,
        timeout=60,
        wrap=None,
        exceptions=None,
        official=None,
        upgrade_data=None,
        target=None,
    ):
        connection = connect(dsn, timeout)
        try:
            with connection.cursor() as cursor:
                return run_audit(
                    wrap(cursor) if wrap else cursor,
                    mapping,
                    weights,
                    AuditOptions(estimate_counts=estimate_counts),
                    license_exceptions=license_exceptions if exceptions is None else exceptions,
                    ce_modules=ce_modules if official is None else official,
                    upgrade_data=upgrade_data,
                    target=target,
                )
        finally:
            connection.close()

    return run


@pytest.fixture(scope="session", params=VERSIONS)
def version(request):
    return request.param


@pytest.fixture(scope="session")
def result(version, demo_dsns, scan):
    return scan(demo_dsns[version])


@pytest.fixture(scope="session")
def result17(demo_dsns, scan):
    return scan(demo_dsns["17.0"])


def with_dbname(dsn, **parameters):
    return make_dsn(dsn, **parameters)


def by_name(items, key="module"):
    return {getattr(item, key): item for item in items}
