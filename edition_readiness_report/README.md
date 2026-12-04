# Enterprise to Community Scan

Technical name: `edition_readiness_report`.

A read-only inventory of an Odoo 17 database, for anyone weighing a move from Enterprise
to Community or wanting to know what the database uses from Enterprise: installed
modules by licence, data held in edition-specific models, Studio customisations and
dependencies. Each scan is kept as a record with an HTML report and a JSON file. It
changes and converts nothing.

It depends on `base` only, so it installs on Community and on Enterprise. Free, LGPL-3,
by ERPwright. Beta (version 0.1).

## Install

Copy the folder `edition_readiness_report` into an addons path of your server, restart,
update the list of apps and install **Enterprise to Community Scan**. Nothing else is needed:
the audit code is inside the module (`lib/`), and no Python package has to be installed.

## Use

1. Open **Settings > Readiness Report**.
2. Press **New**, then **Run scan**.
3. Download the HTML report (one page that opens in any browser, even offline) or the JSON data.

Only users of the group *Settings* see the menu and the scans. Every scan is a new record;
deleting a record deletes its two files.

## What it does to the database

- It reads only. The scan opens a database cursor of its own, runs
  `SET TRANSACTION READ ONLY` as its first statement and rolls the transaction back at the end.
- It writes one record per scan and two attachments (the HTML report and the JSON file).
- It makes no network call, has no scheduled action, reads no configuration parameter and
  sends no data anywhere.
- Only counts and catalogue metadata (module names, model names, field names) reach the report.
  No record content is read.
- The report is generated with the "minimal" branding of the audit core: one line naming the
  author, no link, no section of next steps.

## What the report holds

At a glance (a short conclusion, four figures, one line per Enterprise application),
three charts, the Enterprise applications with their Community and OCA options, the
customisations at risk, the indicative effort and a technical appendix with every table.
The report is titled "Edition Readiness Report", like the one of the command line tool
`edition-readiness`. The JSON file follows `schema_version` 0.2 of the audit core.

On a database without Enterprise modules the report says so, and the effort reads
"Not applicable" instead of 0 hours.

## Limits

- Tested on Odoo 16.0 and 17.0. Other versions get a warning in the report.
- A count that takes longer than 30 seconds is replaced by the planner's estimate and marked
  as such. The figures are then a lower bound.
- The list of official Community modules and the list of Community modules that declare the
  Enterprise licence come from the Odoo source on the date shown in the report.
- The table of Community options (35 Enterprise modules) is a draft that has not been
  reviewed. Treat the options and the hours as a starting point for a review, not as a quote.
- A custom module with the name of an official module is treated as official.

## The copy of the audit core

`lib/` is a copy of the audit core, the report builders and their data files, written by
`tools/sync_core.py` on the `main` branch of the repository. It is never edited by hand;
`lib/SOURCE` names the commit it was copied from. A test of the module checks that the files
still match the digest recorded there.

## Tests

From the root of the branch, with Docker:

```
docker compose run --rm odoo odoo -d test17 -i account,edition_readiness_report \
    --without-demo=all --test-enable --test-tags=/edition_readiness_report --stop-after-init
```

On Windows with Git Bash, set `MSYS_NO_PATHCONV=1` first, or the tag is rewritten as a path.
Accounting is installed on purpose: see the root README.
