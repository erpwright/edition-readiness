"""Thin access layer over a DB-API cursor."""

import json
import re

_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")

# PostgreSQL error codes (SQLSTATE).
_QUERY_CANCELED = "57014"
_LOCK_NOT_AVAILABLE = "55P03"
_INSUFFICIENT_PRIVILEGE = "42501"

TIMEOUT = "timeout"
NO_ACCESS = "no_access"


def is_safe_identifier(name):
    # fullmatch, not match with "$": "$" would also accept a trailing newline.
    return isinstance(name, str) and _IDENTIFIER.fullmatch(name) is not None


def quote_ident(name):
    """Quote a table or column name after checking it against a strict pattern."""
    if not is_safe_identifier(name):
        raise ValueError("unsafe SQL identifier: %r" % (name,))
    return '"%s"' % name


def classify_error(exc):
    code = getattr(exc, "pgcode", None)
    if code in (_QUERY_CANCELED, _LOCK_NOT_AVAILABLE):
        return TIMEOUT
    if code == _INSUFFICIENT_PRIVILEGE:
        return NO_ACCESS
    return None


def translated_text(value, data_type=None):
    """English text of a column that may be translatable.

    From version 16 such columns are jsonb (``{"en_US": "..."}``); before that
    they are plain text. ``data_type`` is the type from information_schema.
    """
    if value is None:
        return ""
    if data_type in ("json", "jsonb") and isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if isinstance(value, dict):
        if value.get("en_US") is not None:
            return str(value["en_US"])
        for key in value:
            if value[key] is not None:
                return str(value[key])
        return ""
    return str(value)


class Database:
    """Runs statements on the cursor supplied by the host application.

    A statement that times out or is refused aborts a PostgreSQL transaction.
    The host must therefore either run the cursor in autocommit mode, or pass
    ``isolate``: a zero-argument callable returning a context manager that
    confines a failure (in Odoo, ``lambda: env.cr.savepoint(flush=False)``).
    """

    def __init__(self, cursor, isolate=None):
        self._cursor = cursor
        self._isolate = isolate

    def rows(self, sql, params=None):
        self._cursor.execute(sql, params)
        return self._cursor.fetchall()

    def guarded(self, sql, params=None):
        """Run a statement that is allowed to fail.

        Returns ``(rows, None)``, or ``(None, TIMEOUT)`` or ``(None, NO_ACCESS)``.
        Any other error is raised.
        """
        try:
            if self._isolate is None:
                return self.rows(sql, params), None
            with self._isolate():
                return self.rows(sql, params), None
        except Exception as exc:
            problem = classify_error(exc)
            if problem is None:
                raise
            return None, problem
