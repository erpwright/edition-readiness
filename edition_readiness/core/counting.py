"""Counting rows without ever reading what is in them."""

from .db import NO_ACCESS, TIMEOUT, quote_ident
from .results import Count

NO_STATISTICS = "no_statistics"


class Counter:
    def __init__(self, db, schema, notices, estimate_only=False):
        self.db = db
        self.schema = schema
        self.notices = notices
        self.estimate_only = estimate_only

    def unreadable(self, table):
        self.notices.add_unreadable(table)
        return Count(problem=NO_ACCESS)

    # -- rows of a whole table -------------------------------------------------

    def table_rows(self, table):
        if not self.estimate_only:
            rows, problem = self.db.guarded("SELECT count(*) FROM %s" % quote_ident(table))
            if problem is None:
                return Count.exact(rows[0][0])
            if problem == NO_ACCESS:
                return self.unreadable(table)
            self.notices.add_timeout("row count of table %s" % table)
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

    # -- non-NULL values of several columns of one table -----------------------

    def column_values(self, table, columns):
        """``{column: Count}``, scanning the table once for all of its columns."""
        if not columns:
            return {}
        if not self.estimate_only:
            sql = "SELECT %s FROM %s" % (
                ", ".join("count(%s)" % quote_ident(c) for c in columns),
                quote_ident(table),
            )
            rows, problem = self.db.guarded(sql)
            if problem is None:
                return {column: Count.exact(rows[0][i]) for i, column in enumerate(columns)}
            if problem == NO_ACCESS:
                return {column: self.unreadable(table) for column in columns}
            self.notices.add_timeout("column counts of table %s" % table)
        return self._estimate_column_values(table, columns)

    def _estimate_column_values(self, table, columns):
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
        for column in columns:
            fraction = null_fractions.get(column)
            if fraction is not None:
                value = int(round(total * (1.0 - fraction)))
                if value > 0:
                    result[column] = Count.estimated(value)
                    continue
            # A sample can miss rare values, so "zero" is only reported after a check.
            sql = "SELECT EXISTS (SELECT 1 FROM %s WHERE %s IS NOT NULL)" % (
                quote_ident(table),
                quote_ident(column),
            )
            result[column] = self._probe(sql, table)
        return result
