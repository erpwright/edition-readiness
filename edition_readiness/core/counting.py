"""Counting rows without ever reading what is in them.

Two kinds of figure sit side by side:

* the stored figure: every row of a table, every value that is not NULL;
* the user figure: rows that no module installed, and values that are set (TRUE, not
  zero, not empty). Records a module installs, such as default stages and teams, and
  columns filled by a default value, say nothing about use.

A record counts as installed by a module when an installed module owns an external
identifier for it. Identifiers made by an import or an export, or by Studio, do not.
"""

from .db import NO_ACCESS, TIMEOUT, quote_ident
from .modules import INSTALLED_STATES, STUDIO_MODULE
from .results import Count

NO_STATISTICS = "no_statistics"
AMOUNT_NOT_COUNTED = "amount_not_counted"

_NUMERIC_COLUMNS = ("integer", "bigint", "smallint", "numeric", "double precision", "real")
_TEXT_COLUMNS = ("character varying", "text", "character")
_NUMERIC_FIELDS = ("integer", "float", "monetary")
_TEXT_FIELDS = ("char", "text", "html", "selection")

# The record "r" has an external identifier owned by an installed module.
_MODULE_RECORD = (
    "EXISTS (SELECT 1 FROM ir_model_data d WHERE d.model = %s AND d.res_id = r.id "
    "AND d.module IN (SELECT m.name FROM ir_module_module m "
    "WHERE m.state IN (%s, %s, %s) AND m.name <> %s))"
)


def _module_params(model):
    return (model,) + INSTALLED_STATES + (STUDIO_MODULE,)


def filled_predicate(field_type, column_type, quoted):
    """SQL that is true for a value that is set. Falls back to "not NULL"."""
    if field_type == "boolean" and column_type == "boolean":
        return "%s IS TRUE" % quoted
    if field_type in _NUMERIC_FIELDS and column_type in _NUMERIC_COLUMNS:
        return "%s <> 0" % quoted
    if field_type in _TEXT_FIELDS and column_type in _TEXT_COLUMNS:
        return "%s <> ''" % quoted
    return "%s IS NOT NULL" % quoted


class Counter:
    def __init__(self, db, schema, notices, estimate_only=False):
        self.db = db
        self.schema = schema
        self.notices = notices
        self.estimate_only = estimate_only
        # The models whose module-installed records may have to be subtracted.
        self.known_models = []
        self._installed_by_module = None

    def unreadable(self, table):
        self.notices.add_unreadable(table)
        return Count(problem=NO_ACCESS)

    # -- rows of a whole table -------------------------------------------------

    def table_counts(self, table, model):
        """``(rows, user_rows)``: all rows of a table, and those no module installed."""
        can_split = self.schema.has_column(table, "id")
        if not self.estimate_only:
            if can_split:
                sql = "SELECT count(*), count(*) FILTER (WHERE NOT %s) FROM %s r" % (
                    _MODULE_RECORD,
                    quote_ident(table),
                )
                rows, problem = self.db.guarded(sql, _module_params(model))
                if problem is None:
                    return Count.exact(rows[0][0]), Count.exact(rows[0][1])
            else:
                rows, problem = self.db.guarded("SELECT count(*) FROM %s" % quote_ident(table))
                if problem is None:
                    return self._unsplit(Count.exact(rows[0][0]))
            if problem == NO_ACCESS:
                unreadable = self.unreadable(table)
                return unreadable, unreadable
            self.notices.add_timeout("row counts of table %s" % table)
        total = self._estimated_rows(table)
        if not can_split:
            return self._unsplit(total)
        return total, self._estimated_user_rows(table, model, total)

    @staticmethod
    def _unsplit(total):
        """A table without an id column: module-installed records cannot be told apart."""
        return total, Count(total.value, True, total.present, total.problem)

    def table_rows(self, table):
        """Rows of a table that is not a model, such as a relation table."""
        if not self.estimate_only:
            rows, problem = self.db.guarded("SELECT count(*) FROM %s" % quote_ident(table))
            if problem is None:
                return Count.exact(rows[0][0])
            if problem == NO_ACCESS:
                return self.unreadable(table)
            self.notices.add_timeout("row count of table %s" % table)
        return self._estimated_rows(table)

    def _estimated_rows(self, table):
        estimate = self.schema.reltuples(table)
        if estimate is not None:
            return Count.estimated(estimate)
        return self._probe("SELECT EXISTS (SELECT 1 FROM %s)" % quote_ident(table), table)

    def _probe(self, sql, table):
        """No usable statistics: find out at least whether there is any data."""
        rows, problem = self.db.guarded(sql)
        if problem == NO_ACCESS:
            return self.unreadable(table)
        if problem == TIMEOUT:
            self.notices.add_timeout("presence check on table %s" % table)
            return Count(estimate=True, problem=TIMEOUT)
        if not rows[0][0]:
            return Count.exact(0)
        self.notices.add_no_statistics(table)
        return Count(estimate=True, present=True, problem=NO_STATISTICS)

    def _probe_present(self, sql, params, table):
        """Whether anything qualifies, without counting how much."""
        rows, problem = self.db.guarded(sql, params)
        if problem == NO_ACCESS:
            return self.unreadable(table)
        if problem == TIMEOUT:
            self.notices.add_timeout("presence check on table %s" % table)
            return Count(estimate=True, problem=TIMEOUT)
        if not rows[0][0]:
            return Count.exact(0)
        return Count(estimate=True, present=True, problem=AMOUNT_NOT_COUNTED)

    def _installed_counts(self):
        """``{model: records owned by an installed module}``, or None if unavailable."""
        if self._installed_by_module is None:
            rows, problem = self.db.guarded(
                "SELECT d.model, count(DISTINCT d.res_id) FROM ir_model_data d "
                "WHERE d.model = ANY(%s) AND d.module IN (SELECT m.name FROM ir_module_module m "
                "WHERE m.state IN (%s, %s, %s) AND m.name <> %s) GROUP BY d.model",
                (list(self.known_models),) + INSTALLED_STATES + (STUDIO_MODULE,),
            )
            if problem == TIMEOUT:
                self.notices.add_timeout("count of records installed by modules")
            # False remembers that the figure could not be had.
            self._installed_by_module = False if problem else dict(rows)
        return None if self._installed_by_module is False else self._installed_by_module

    def _estimated_user_rows(self, table, model, total):
        if total.problem == NO_ACCESS:
            return total
        if total.present is False:
            return Count.exact(0)
        installed = self._installed_counts()
        if total.value is not None and installed is not None:
            value = max(total.value - installed.get(model, 0), 0)
            if value > 0:
                return Count.estimated(value)
        # A subtraction that gives zero, or no figure to subtract from, is checked.
        sql = "SELECT EXISTS (SELECT 1 FROM %s r WHERE NOT %s)" % (
            quote_ident(table),
            _MODULE_RECORD,
        )
        return self._probe_present(sql, _module_params(model), table)

    # -- values of several columns of one table ----------------------------------

    def column_values(self, table, fields):
        """``{column: (stored, filled)}`` for ``fields``, a list of (column, field type).

        The table is scanned once for all of its columns. ``stored`` counts values that
        are not NULL, ``filled`` those that are set.
        """
        if not fields:
            return {}
        filled_sql = {
            column: filled_predicate(
                field_type, self.schema.column_type(table, column), quote_ident(column)
            )
            for column, field_type in fields
        }
        if not self.estimate_only:
            parts = []
            for column, _field_type in fields:
                parts.append("count(%s)" % quote_ident(column))
                parts.append("count(*) FILTER (WHERE %s)" % filled_sql[column])
            rows, problem = self.db.guarded(
                "SELECT %s FROM %s" % (", ".join(parts), quote_ident(table))
            )
            if problem is None:
                return {
                    column: (Count.exact(rows[0][2 * i]), Count.exact(rows[0][2 * i + 1]))
                    for i, (column, _field_type) in enumerate(fields)
                }
            if problem == NO_ACCESS:
                return {column: (self.unreadable(table),) * 2 for column, _t in fields}
            self.notices.add_timeout("column counts of table %s" % table)
        return self._estimated_column_values(table, fields, filled_sql)

    def _estimated_column_values(self, table, fields, filled_sql):
        total = self.schema.reltuples(table)
        null_fractions = {}
        if total is not None:
            rows, problem = self.db.guarded(
                "SELECT s.attname, s.null_frac FROM pg_catalog.pg_stats s "
                "WHERE s.schemaname = current_schema() AND s.tablename = %s",
                (table,),
            )
            if problem is None:
                null_fractions = {name: fraction for name, fraction in rows}
        result = {}
        for column, _field_type in fields:
            stored = self._estimated_stored(table, column, total, null_fractions.get(column))
            if filled_sql[column] == "%s IS NOT NULL" % quote_ident(column):
                filled = stored
            elif stored.present is False:
                filled = stored
            else:
                # Statistics cannot tell what is set, so ask whether anything is.
                sql = "SELECT EXISTS (SELECT 1 FROM %s WHERE %s)" % (
                    quote_ident(table),
                    filled_sql[column],
                )
                filled = self._probe_present(sql, None, table)
            result[column] = (stored, filled)
        return result

    def _estimated_stored(self, table, column, total, null_fraction):
        if null_fraction is not None:
            value = int(round(total * (1.0 - null_fraction)))
            if value > 0:
                return Count.estimated(value)
        # A sample can miss rare values, so "zero" is only reported after a check.
        sql = "SELECT EXISTS (SELECT 1 FROM %s WHERE %s IS NOT NULL)" % (
            quote_ident(table),
            quote_ident(column),
        )
        return self._probe(sql, table)
