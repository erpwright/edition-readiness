"""What exists in the database: tables, columns and planner statistics.

information_schema only lists objects the current role has a privilege on, so
pg_catalog (readable by every role) is also loaded. That tells "this table does
not exist" apart from "this role cannot read it", which must never be reported
as the same thing.
"""

from .db import quote_ident
from .errors import AuditError

TABLE_OK = "ok"
TABLE_VIEW = "view"
TABLE_MISSING = "no_table"
NO_ACCESS = "no_access"
COLUMN_OK = "ok"
COLUMN_MISSING = "no_column"

REQUIRED_COLUMNS = {
    "ir_module_module": ("id", "name", "state"),
    "ir_module_module_dependency": ("module_id", "name"),
    "ir_model": ("id", "model"),
    "ir_model_fields": ("id", "model", "name", "ttype"),
    "ir_model_data": ("id", "module", "name", "model", "res_id"),
}


class Schema:
    def __init__(self, db):
        self._table_types = {}
        for table, table_type in db.rows(
            "SELECT table_name, table_type FROM information_schema.tables "
            "WHERE table_schema = current_schema()"
        ):
            self._table_types[table] = table_type

        self._columns = {}
        for table, column, data_type in db.rows(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = current_schema()"
        ):
            self._columns.setdefault(table, {})[column] = data_type

        self._relations = {}
        for name, kind, reltuples in db.rows(
            "SELECT c.relname, c.relkind, c.reltuples FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p', 'v', 'm', 'f')"
        ):
            self._relations[name] = (kind, reltuples)

        self._all_columns = set()
        for table, column in db.rows(
            "SELECT c.relname, a.attname FROM pg_catalog.pg_attribute a "
            "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p', 'v', 'm', 'f') "
            "AND a.attnum > 0 AND NOT a.attisdropped"
        ):
            self._all_columns.add((table, column))

    def check_required(self):
        """Fail early, with a useful message, if this is not a readable Odoo database."""
        for table in sorted(REQUIRED_COLUMNS):
            status = self.table_status(table)
            if status == NO_ACCESS:
                raise AuditError(
                    "The database role cannot read table %s. It needs SELECT on the tables "
                    "of the Odoo schema." % table
                )
            if status != TABLE_OK:
                raise AuditError(
                    "Table %s was not found in the current schema. Check that the connection "
                    "points to an Odoo database and that the role has USAGE on its schema." % table
                )
            missing = [c for c in REQUIRED_COLUMNS[table] if not self.has_column(table, c)]
            if missing:
                raise AuditError(
                    "Table %s has no readable column(s): %s." % (table, ", ".join(missing))
                )

    def table_status(self, table):
        table_type = self._table_types.get(table)
        if table_type is not None:
            return TABLE_VIEW if table_type == "VIEW" else TABLE_OK
        relation = self._relations.get(table)
        if relation is None:
            return TABLE_MISSING
        return TABLE_VIEW if relation[0] in ("v", "m") else NO_ACCESS

    def has_table(self, table):
        return self.table_status(table) == TABLE_OK

    def column_status(self, table, column):
        if column in self._columns.get(table, {}):
            return COLUMN_OK
        if (table, column) in self._all_columns:
            return NO_ACCESS
        return COLUMN_MISSING

    def has_column(self, table, column):
        return self.column_status(table, column) == COLUMN_OK

    def has_columns(self, table, *columns):
        return self.has_table(table) and all(self.has_column(table, c) for c in columns)

    def column_type(self, table, column):
        return self._columns.get(table, {}).get(column)

    def reltuples(self, table):
        """Planner row estimate, or None when there is no usable estimate.

        PostgreSQL reports -1 (or 0 before version 14) for a table that has never
        been analyzed, so only positive values carry information.
        """
        relation = self._relations.get(table)
        if relation is None or relation[1] is None or relation[1] <= 0:
            return None
        return int(round(relation[1]))

    def select_expr(self, table, prefix, column, default="NULL"):
        """``prefix."column"`` if the column exists, otherwise a constant."""
        if self.has_column(table, column):
            return "%s.%s" % (prefix, quote_ident(column))
        return default
