"""Read-only audit core.

Rules for this package:

* standard library only, no imports from the rest of the project, so that it can
  be embedded in an Odoo module as it is;
* Python 3.8 compatible;
* every statement sent to the database is a SELECT;
* only catalog metadata and counts leave this package, never record content.

The entry point is :func:`run_audit`. It takes any DB-API style cursor with
``execute(sql, params)``, ``fetchall()`` and ``%s`` placeholders, so a psycopg2
cursor and an Odoo ``env.cr`` both work.
"""

from .audit import AuditOptions, run_audit
from .ce_modules import load_ce_modules, parse_ce_modules
from .effort import load_weights, parse_weights
from .errors import AuditError
from .license_exceptions import load_license_exceptions, parse_license_exceptions
from .mapping import load_mapping, parse_mapping
from .upgrade_data import (
    UpgradeData,
    load_oca_modules,
    load_openupgrade_renames,
    parse_oca_modules,
    parse_openupgrade_renames,
)

__all__ = [
    "AuditError",
    "AuditOptions",
    "UpgradeData",
    "load_ce_modules",
    "load_license_exceptions",
    "load_mapping",
    "load_oca_modules",
    "load_openupgrade_renames",
    "load_weights",
    "parse_ce_modules",
    "parse_license_exceptions",
    "parse_mapping",
    "parse_oca_modules",
    "parse_openupgrade_renames",
    "parse_weights",
    "run_audit",
]
