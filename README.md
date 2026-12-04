# edition-readiness

An edition and upgrade readiness report for Odoo 16 and 17 databases. It runs on your
machine, connects to PostgreSQL **read-only**, and writes one self-contained HTML file
and a JSON file. Nothing leaves your machine.

It answers six questions:

1. Which Enterprise modules are in use, and which of them are applications rather than
   technical or bridge modules?
2. Which other modules depend on Enterprise?
3. How much data sits in the models that would disappear without Enterprise (records,
   attachments, chatter messages)?
4. How much data sits in the fields Enterprise adds to the models that would remain?
5. What has Studio customised, and which of those items are at risk?
6. Which Community (core or OCA) options exist, what is missing, and roughly how many
   hours of work is it?

The report is meant for the person who has to decide: renew, upgrade, or move to
Community. It does not give legal advice and does not assess contract or licence terms.

## What it reads, and what it never does

| It does | It never does |
|---|---|
| Run `SELECT` statements only, on a connection opened with `default_transaction_read_only=on` and a statement timeout | Write to the database |
| Read catalogue metadata: installed modules, dependencies, models, fields, external identifiers, view inheritance | Retrieve record content: names of customers, ticket text, file names, message bodies |
| Count rows, non-NULL values, attachments (and their recorded size) and messages | Send anything over the network except to your PostgreSQL server: no telemetry, no update check |
| Print module, model, field and view names in the report | Print menu, action or filter names, or the identifier names Studio derives from them |
| | Query system parameters, or touch the Enterprise licence check or usage statistics |

The report describes your database structure. Treat it as internal information.

## Requirements

- Python 3.10 or newer.
- A PostgreSQL server that holds an Odoo 16 or 17 database, reachable from the machine
  where you run the tool. You do not need Odoo itself on that machine, nor the PostgreSQL
  client programs: the only dependency, `psycopg2-binary`, brings what it needs.
- A PostgreSQL role that can read that database. The next section shows how to create
  one that can do nothing else.

## Install

Install it from PyPI:

```sh
python -m pip install edition-readiness
```

To keep it apart from your other Python packages, first create a virtual environment:

```sh
python -m venv .venv
```

Activate it (`.venv\Scripts\Activate.ps1` in PowerShell, `. .venv/bin/activate` in a
POSIX shell), then run the `pip` command above.

To install from a copy of this repository instead, run `python -m pip install .` in its
folder. Check the installation with:

```sh
edition-readiness --version
```

## Create a read-only database role

The tool already opens its connection read-only. A role that can only read adds a
guarantee that does not depend on the tool. If you can, scan a restored copy of the
database instead of production: row counts take time on large tables.

Run this as a PostgreSQL superuser (or as the owner of the tables), **connected to the
database to scan**. Replace `your_database` and the password.

<!-- readonly-role-sql -->
```sql
CREATE ROLE readiness_ro LOGIN PASSWORD 'change-me';
GRANT CONNECT ON DATABASE your_database TO readiness_ro;
GRANT USAGE ON SCHEMA public TO readiness_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readiness_ro;
ALTER ROLE readiness_ro SET default_transaction_read_only = on;
-- Recommended: the scan never reads system parameters, which can hold secrets.
REVOKE SELECT ON ir_config_parameter FROM readiness_ro;
```

`SELECT` on all tables lets this role read all data, although the tool only counts it.
Remove the role when you are done (connected to the same database):

```sql
DROP OWNED BY readiness_ro;
DROP ROLE readiness_ro;
```

If the role cannot read some table, the report says so and marks its figures as
incomplete. It does not report such a table as missing or empty.

## Run a scan

Set the password in the environment rather than in the connection string, so that it
does not show up in the process list or the shell history. PowerShell:

```powershell
$env:PGPASSWORD = Read-Host "Password"
```

POSIX shell:

```sh
read -rs PGPASSWORD && export PGPASSWORD
```

Then:

```sh
edition-readiness scan --dsn "host=localhost port=5432 dbname=your_database user=readiness_ro" --out report.html --json report.json
```

Without `--dsn`, the usual `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGPASSWORD`
variables apply.

| Option | Meaning |
|---|---|
| `--out FILE.html` | HTML report. One file, no script, nothing loaded from outside: opens offline, works on a phone, prints to PDF on A4 portrait with the "At a glance" page first. |
| `--json FILE.json` | The same data as JSON (`schema_version` `0.2`). At least one of `--out` and `--json` is required. |
| `--title TEXT` | Report title. |
| `--branding full\|minimal\|none` | `full` (default) adds a brand line and a "Next steps" section with the website and the contact e-mail address from `branding.json`; `minimal` keeps one author line, with no website and no address; `none` shows no brand. The look is the same in all three. Only the report is affected: the tool itself never contacts anyone. |
| `--timeout SECONDS` | Statement timeout, 60 by default. A row or value count that exceeds it falls back to the planner estimate and is marked as such. Attachment and message counts that exceed it are reported as unknown. |
| `--estimate-counts` | Estimate row and field value counts from planner statistics instead of counting. Less accurate. Attachments and messages are still counted, and an empty result is checked against the table. |
| `--mapping FILE.csv` | Replaces the built-in table of alternatives. Same columns as [ee_ce_map.csv](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ee_ce_map.csv). |
| `--weights FILE.json` | Replaces the effort weights. Same keys as [effort_weights.json](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/effort_weights.json). |
| `--ce-modules FILE.json` | Replaces the list of modules of the official Community source (see "Detection rules" below). Same layout as [ce_modules.json](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ce_modules.json). A file with `{"versions": {}}` recognises nothing, so only the author counts. |
| `--license-exceptions FILE.csv` | Replaces the list of Community modules that declare licence OEEL-1 (see "Detection rules" below). Same columns as [ce_license_exceptions.csv](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ce_license_exceptions.csv). A file with only the header turns the list off. |

Exit status: 0 on success, 1 if the scan failed, 2 for a command-line mistake.

**Reading the report.** The first page, "At a glance", is meant for the person who
decides: a short conclusion, four figures, and one row per Enterprise application with
its data volume, how much of it a Community or OCA option covers ("coverage") and how
much data would have to move ("data migration"). Charts, the applications with their
options, the customisations at risk and the effort table follow. The technical appendix
holds everything behind the figures, with a glossary. A database without Enterprise
modules gets a shorter report: the empty Enterprise sections are left out. The report
holds names of modules, models and fields, and counts; never record content.

**The effort figures are indicative.** The built-in weights and the mapping table are
sample values; every built-in mapping row is still a draft (`reviewed=no`). Without any
Enterprise module the report shows no hours at all: the estimate is "not applicable",
and the JSON totals are `null`.

**The mapping table** ([ee_ce_map.csv](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ee_ce_map.csv))
covers 35 Enterprise modules on 16.0 and 17.0 (45 rows; one row can serve both versions).
For each it names the Community (`core:`) or OCA (`oca:<repository>/<module>`) modules
that cover part of the need, how much they cover, how much data would have to move, an
hours range and what is missing; a few rows have no option yet. **All rows are drafts
(`reviewed=no`)**: the options were checked to exist and to be installable on their
branch, but nobody has yet judged by hand how well they fit. A report that uses any
unreviewed row carries a "Draft mapping" notice, once.

## Known limitations

**How to read the figures**

- An application has data when one of its removed models holds a **user record**, or an
  attachment or a message, or when one of its removed fields has a value that is **set**.
  This is the count behind the "EE applications with data" figure and the data volume
  factor of the effort estimate:
  - A record is not a user record when an installed module owns an external identifier
    for it: default stages, teams, categories and the like. Identifiers made by an import
    or an export (`__import__`, `__export__`), by Studio, or of a module that is no
    longer installed do not count as modules', so those records are user data.
  - A value is set when a check box is checked, a number is not zero, or a text is not
    empty. Other types (dates, links, selections stored in a translated column, files)
    count when they are not NULL.
  - The first count, every record and every value that is not NULL, is still reported
    next to it ("any stored data", "all records", "values"). An application with only
    module-installed records and default values is shown as "only default data".
- When something cannot be checked (no read access, timeout), an application without
  other data is shown as "not verified", and the "At a glance" page shows the count with
  a "+".
  The count and the effort estimate are then lower bounds.
- "Has data" can still overstate. A selection or text column filled on every row by a
  default value, or an attachment on a record that a module installed, counts as data.
- With `--estimate-counts`, or when a count times out, user records are estimated as the
  estimate for the table minus the records that modules installed, and whether any value
  is set is found by looking for one, without an amount. Such figures are marked.
- The data volume factor of an application only looks at records in its own removed
  models, not at data it keeps in extra fields of remaining models.
- Only Enterprise applications get an effort line. A technical module with data adds
  none of its own; if it depends on no application, the report lists it for manual
  review.
- With `--estimate-counts`, a database that was never analysed has no statistics. The
  report then says which tables hold data, without amounts, and the volume factor
  treats unknown amounts as zero.

**What is not detected**

- A model with a custom table name is listed under "without a table". Its records are
  not counted; its attachments and messages are.
- A removed field is only counted if its values are in a column, a recorded relation
  table or attachments. `many2many` fields without a recorded relation table are skipped
  with a note.
- Risk flags cover only custom fields on removed models, and Studio views that inherit
  (directly or through other views) a view of a removed module. View contents,
  relations pointing to removed models, automations, server actions, reports, filters
  and access rules are not analysed.
- Source code is not read. A module that uses Enterprise code without declaring the
  dependency is not found.
- Attachment sizes come from the database; the filestore is not checked.

**Detection rules**

- Enterprise means `license = 'OEEL-1'`, with the exception below.
- A few modules that are part of Community declare that licence. They are listed, with
  the evidence, in
  [ce_license_exceptions.csv](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ce_license_exceptions.csv):

  | Module | Versions | Seen in |
  |---|---|---|
  | `account_payment_term` (installed automatically with accounting) | 17.0 | image `odoo:17` build 17.0-20240312; branch `17.0` of odoo/odoo |
  | `l10n_it_edi_website_sale` | 16.0, 17.0 | image `odoo:16` build 16.0-20240711; image `odoo:17` build 17.0-20240312; branches `16.0` and `17.0` of odoo/odoo |

  A module is treated as Community only when all of these hold: its name and the version
  (taken from module `base`) are listed, "Odoo S.A." is an author, and its licence is
  OEEL-1. It is then not counted as Enterprise, nothing depends on Enterprise through
  it, and it adds no effort. The report names every such module with the reason and the
  evidence. This is a classification rule, not a statement about licence terms. A row
  stays even if a later build changes the manifest, because databases installed from an
  older build still carry the old value.
- What was scanned for OEEL-1: on 2026-12-02, every manifest of the images `odoo:16`
  (build 16.0-20240711) and `odoo:17` (build 17.0-20240312); on 2026-12-04, every
  manifest of the public repository at branch `16.0` (commit `57d348c`, 517 modules) and
  branch `17.0` (commit `111c157`, 612 modules). Nothing else declares OEEL-1 there.
  Image builds newer than the two above were not scanned, and a branch moves on. Another Community
  module declaring OEEL-1 would be counted as Enterprise. When nothing else points to
  Enterprise, the edition is then "unclear", with a warning, and an effort estimate is
  shown that should be checked by hand.
- A module is classified in this order: (1) licensed OEEL-1, unless listed above:
  Enterprise; (2) named in the list of the official Community source for the version
  of `base`,
  [ce_modules.json](https://github.com/erpwright/edition-readiness/blob/main/edition_readiness/data/ce_modules.json):
  Odoo Community, whatever its author; (3) "Odoo S.A." in its author (also the default
  when a manifest names no author): Odoo Community; (4) "Odoo Community Association (OCA)"
  in its author: OCA; (5) licensed OPL-1: third party, proprietary; (6) anything else:
  custom or other. Many official modules, mostly localisations, name another author (for
  example `l10n_ar`, `l10n_de`): the list is what recognises them. Of the 517 and 612
  modules, 76 and 64 name an author without "Odoo S.A.".
- The list names every directory with a manifest under `addons/` and `odoo/addons/` of
  the two branches above (including a few modules that cannot be installed), with the
  branch, the commit and the date. It is read as data, never executed. Another version
  has no list: only the author is used, and the report says so. A custom module that
  reuses an official name would be taken for an official one. The list is renewed with
  `tools/make_ce_modules.py` (see CONTRIBUTING.md).
- Models and fields are matched through the standard external identifiers
  (`model_<model>`, `field_<model>__<field>`) in the first schema of the search path.

**Compatibility**

- Tested on versions 16.0 and 17.0 only. Other versions are scanned with a warning.
- Connection poolers that reject the `options` startup parameter (some PgBouncer
  setups) are not supported; connect to PostgreSQL directly.
- The command line needs Python 3.10. The `core` and `report` packages are written for
  Python 3.8, so that they can run inside an Odoo module; the test suite checks their
  syntax statically, and CI imports them on 3.8.

## As an Odoo module

The same audit also exists as a free Odoo module, **Enterprise to Community Scan**
(technical name `edition_readiness_report`), for people who prefer to run it from the Odoo
interface (Settings > Readiness Report). It lives on the branches `16.0` and `17.0` of this
repository, and carries a copy of the same core. Its report is the same HTML file, titled
"Edition Readiness Report" like the one of the command line tool, downloaded from the scan
record.

## Development and contributions

Running the tests, building the demo database, renewing the data files and the layout
of the repository are described in
[CONTRIBUTING.md](https://github.com/erpwright/edition-readiness/blob/main/CONTRIBUTING.md).
Changes are listed in
[CHANGELOG.md](https://github.com/erpwright/edition-readiness/blob/main/CHANGELOG.md).
Bugs and ideas: [GitHub issues](https://github.com/erpwright/edition-readiness/issues).
To report a vulnerability, follow
[SECURITY.md](https://github.com/erpwright/edition-readiness/blob/main/SECURITY.md)
rather than opening a public issue.

## About

Made by ERPwright. Website: <https://erpwright.com>. Contact:
[hello@erpwright.com](mailto:hello@erpwright.com).

## Licence

LGPL-3.0-or-later. See
[LICENSE](https://github.com/erpwright/edition-readiness/blob/main/LICENSE), which
supplements the GNU GPL version 3 in
[LICENSE.GPL-3](https://github.com/erpwright/edition-readiness/blob/main/LICENSE.GPL-3).

Odoo is a trademark of Odoo S.A. This project is independent and is not affiliated with
or endorsed by Odoo S.A.
