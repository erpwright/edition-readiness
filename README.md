# edition-readiness

An edition and upgrade readiness report for Odoo 16 and 17 databases. It runs on your
machine, connects to PostgreSQL **read-only**, and writes one self-contained HTML file
and a JSON file.

It answers six questions:

1. Which Enterprise modules are in use, and which of them are applications rather than
   technical or bridge modules?
2. Which other modules depend on Enterprise?
3. How much data sits in the models that would disappear without Enterprise (records,
   attachments, chatter messages)?
4. How much data sits in the fields Enterprise adds to the models that would remain?
5. What has Studio customized, and which of those items are at risk?
6. Which community (core or OCA) options exist, what is missing, and roughly how many
   hours of work is it?

> The tool name is provisional and may change before the first public release.

## What it reads, and what it never does

| It does | It never does |
|---|---|
| Run `SELECT` statements only, on a connection opened with `default_transaction_read_only=on` and a statement timeout | Write to the database |
| Read catalog metadata: installed modules, dependencies, models, fields, external identifiers, view inheritance | Retrieve record content: names of customers, ticket text, file names, message bodies |
| Count rows, non-NULL values, attachments (and their recorded size) and messages | Send anything over the network except to your PostgreSQL server: no telemetry, no update check |
| Print module, model, field and view names in the report | Print menu, action or filter names, or the identifier names Studio derives from them |
| | Query system parameters, or touch the Enterprise licence check or usage statistics |

The report describes your database structure. Treat it as internal information.

## Requirements

- Python 3.10 or newer.
- Network access to the PostgreSQL server of the database to scan (Odoo 16 or 17).
- Docker, only to run the tests or the demo.

## Install

The package is not published yet. From a copy of this repository:

```sh
python -m venv .venv
```

Activate it (`.venv\Scripts\Activate.ps1` in PowerShell, `. .venv/bin/activate` in a
POSIX shell), then:

```sh
python -m pip install .
```

The only runtime dependency is `psycopg2-binary`.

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
| `--out FILE.html` | HTML report. Opens offline; prints to PDF in A4 landscape. |
| `--json FILE.json` | The same data as JSON (`schema_version` `0.1`). At least one of `--out` and `--json` is required. |
| `--title TEXT` | Report title. |
| `--branding full\|minimal\|none` | `full` (default) adds a "Next steps" section from `branding.json`; `minimal` keeps one author line; `none` shows no brand. |
| `--timeout SECONDS` | Statement timeout, 60 by default. A row or value count that exceeds it falls back to the planner estimate and is marked as such. Attachment and message counts that exceed it are reported as unknown. |
| `--estimate-counts` | Estimate row and field value counts from planner statistics instead of counting. Less accurate. Attachments and messages are still counted, and an empty result is checked against the table. |
| `--mapping FILE.csv` | Replaces the built-in table of alternatives. Same columns as [ee_ce_map.csv](edition_readiness/data/ee_ce_map.csv). |
| `--weights FILE.json` | Replaces the effort weights. Same keys as [effort_weights.json](edition_readiness/data/effort_weights.json). |

Exit status: 0 on success, 1 if the scan failed, 2 for a command-line mistake.

**The effort figures are indicative.** The built-in weights and the mapping table are
sample values; every built-in mapping row is still a draft (`reviewed=no`).

## Try it on the demo database

The demo database is entirely made up ("Demo Co"). It imitates the catalog of version 16
or 17 with fake Enterprise modules, a custom module and Studio customizations.

```sh
python -m pip install -e ".[dev]"
```

```sh
docker compose up -d --wait db
```

```sh
python tests/fixtures/demo_db.py --version 17
```

```sh
edition-readiness scan --dsn "postgresql://postgres:postgres@127.0.0.1:55432/er_demo_v17" --out out/report_demo_v17.html --json out/report_demo_v17.json
```

Use `--version 16` and `er_demo_v16` for the version 16 variant. Expected result for
both: 3 of 5 Enterprise applications hold data, 2 modules depend on Enterprise.

The password above belongs to the throwaway test server, which only listens on
localhost.

## Run the tests

PostgreSQL comes from [docker-compose.yml](docker-compose.yml) (PostgreSQL 16 on
`127.0.0.1:55432`). Tests fail, rather than skip, when it is not reachable.

```sh
docker compose up -d --wait db
```

```sh
pytest
```

To use another server, set `EDITION_READINESS_TEST_DSN` to the connection string of a
role that may create databases and roles. The tests create and remove databases named
`er_test_*` and a role named `er_test_limited`.

```sh
ruff check .
```

```sh
docker compose down
```

### Optional: check against a real Community schema

This check installs Community Edition 16 and 17 with the official Docker images, creates
manual customizations through the ORM, adds made-up Enterprise catalog entries, and
compares the results with counts taken directly in SQL. It also runs the core inside an
Odoo shell on `env.cr`. It takes several minutes and downloads the `odoo:16` and
`odoo:17` images if you do not have them.

```sh
pytest -m slow
```

## Known limitations

**How to read the figures**

- "Applications with data" tends to overstate. Records that modules install by default
  (stages, teams, categories) count like any other record.
- When something cannot be checked (no read access, timeout), an application without
  other data is shown as "not verified", and the summary shows the count with a "+".
  The count and the effort estimate are then lower bounds.
- A removed field "has data" when its column is not NULL. Check boxes, numbers and
  fields with a default value are often filled on every row, even if the feature was
  never used. This can make an unused application count as having data.
- The data volume factor of an application only looks at records in its own removed
  models, not at data it keeps in extra fields of remaining models.
- Only Enterprise applications get an effort line. A technical module with data adds
  none of its own; if it depends on no application, the report lists it for manual
  review.
- With `--estimate-counts`, a database that was never analyzed has no statistics. The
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

- Enterprise means `license = 'OEEL-1'`. Some official Community Docker images ship
  modules whose manifest declares that licence: `account_payment_term` (installed
  automatically with accounting) and `l10n_it_edi_website_sale` in the `odoo:17` image
  of build 17.0-20240312, and `l10n_it_edi_website_sale` in the `odoo:16` image of build
  16.0-20240711. They are counted as Enterprise. When nothing else points to Enterprise,
  the edition is reported as "unclear", with a warning. The effort estimate is still
  computed: a fresh Community 17 database with accounting from that image shows about
  16–33 hours that do not correspond to any Enterprise application. Ignore it in that
  case.
- A Community module is recognised by "Odoo S.A." in its author. A custom module that
  carries that author is classified as Community.
- Models and fields are matched through the standard external identifiers
  (`model_<model>`, `field_<model>__<field>`) in the first schema of the search path.

**Compatibility**

- Tested on versions 16.0 and 17.0 only. Other versions are scanned with a warning.
- Connection poolers that reject the `options` startup parameter (some PgBouncer
  setups) are not supported; connect to PostgreSQL directly.
- The command line needs Python 3.10. The `core` and `report` packages are written for
  Python 3.8; the test suite checks their syntax statically, and CI imports them on
  3.8.

This tool does not give legal advice and does not assess contract or licence terms.

## Layout

| Path | Content |
|---|---|
| `edition_readiness/core/` | The audit. Standard library only; takes any DB-API cursor, including Odoo's `env.cr`. |
| `edition_readiness/report/` | HTML and JSON rendering. Standard library only. |
| `edition_readiness/cli.py` | Command line and the read-only connection. |
| `edition_readiness/data/` | Mapping table, effort weights, branding. |
| `tests/` | Tests, the demo database builder and the optional real-schema check. |

To embed the core elsewhere:

```python
from edition_readiness.core import load_mapping, load_weights, run_audit

result = run_audit(
    env.cr,
    load_mapping(mapping_path),
    load_weights(weights_path),
    isolate=lambda: env.cr.savepoint(flush=False),  # a timed-out count must not abort the rest
)
```

A host that does not use autocommit must pass `isolate`. It is also responsible for the
read-only guarantee and the statement timeout.

## License

LGPL-3.0-or-later. See [LICENSE](LICENSE), which supplements the GNU GPL version 3 in
[LICENSE.GPL-3](LICENSE.GPL-3).

Odoo is a trademark of Odoo S.A. This project is independent and is not affiliated with
or endorsed by Odoo S.A.
