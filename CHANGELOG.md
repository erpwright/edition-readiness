# Changelog

All notable changes to this project are listed here. Versions are `MAJOR.MINOR.PATCH`;
while the major number is 0, any release may change behaviour or the format of the data.

## Unreleased

### Added

**Upgrade readiness**

- A new part of the scan sorts every installed module by what would happen to it on a
  target version: core Community on the target, renamed or merged (as OpenUpgrade records
  it), dropped from core, on OCA for the target, OCA but not on the target branch, or
  custom or third-party code to port. Enterprise modules keep the existing handling and
  are not repeated. The match is by technical name only.
- `--target VERSION` (default: the next major version, up to 20.0 where the data cover
  it), `--no-upgrade`, `--oca-modules FILE.json` and `--openupgrade-renames FILE.json`.
  A target that is not later than the database, or that the data do not cover, stops the
  scan with a message before anything is written.
- An indicative effort estimate for the upgrade, by group of modules and by version step,
  labelled as an estimate. It uses new keys of `effort_weights.json`
  (`upgrade_fixed_hours`, `upgrade_module_hours`, `upgrade_extra_version_factor`); the
  existing keys are unchanged. A weights file without the new keys turns it off.
- HTML: an "Upgrade readiness" section, one extra line on the "At a glance" page, and an
  "Upgrade data" part in the appendix that names the sources, commits and dates. JSON:
  an `upgrade` block; `schema_version` is now `0.3`. The fields that were there are
  unchanged, so a reader of `0.2` still finds them.
- Bundled data, read from public sources on 2026-12-05 and used without the network:
  `oca_modules.json` (the installable modules of the OCA repositories on the branches
  16.0 to 20.0) and `openupgrade_renames.json` (the renamed and merged modules that
  OpenUpgrade records for 17.0 to 20.0). Both keep the source, the commits and the date.
- `tools/make_upgrade_data.py` renews both files through the GitHub CLI. It reads
  manifests and `apriori.py` as data, and keeps module names only.

### Changed

- `ce_modules.json` also lists the official Community modules of the branches 18.0, 19.0
  and 20.0 (commit and date recorded for each). The entries for 16.0 and 17.0 are
  unchanged.
- `tools/make_ce_modules.py --merge` adds versions to the existing list and keeps the
  others as they are.

## 0.1.0 — 2026-12-07

First release.

### Added

**Command line**

- `edition-readiness scan`: read-only scan of a version 16 or 17 database, with HTML
  and JSON output (JSON `schema_version` 0.2). The connection is opened read-only with a
  statement timeout; the tool does not use the network, except to reach your PostgreSQL
  server.
- Planner estimates when a count times out, or on request with `--estimate-counts`.
  Unreadable tables are reported as such, never as missing or empty. An application
  whose data cannot be checked is marked "not verified", not "no data".
- Replaceable data: `--mapping`, `--weights`, `--ce-modules`, `--license-exceptions`.
- `--branding full|minimal|none`. With `full`, a brand line opens the report and the
  "Next steps" section shows the website and the contact address `hello@erpwright.com` as
  a `mailto:` link; `minimal` keeps one author line, with no website and no address;
  `none` shows no brand. One palette for all three.

**What the audit finds**

- Enterprise applications and technical modules, modules depending on Enterprise, models
  and fields that would be removed (with record, value, attachment and message counts),
  and Studio and manual customisations with risk flags.
- An application has data only when it holds user records (records that no installed
  module owns, which excludes default stages, teams and the like) or values that are set
  (check box checked, number not zero, text not empty). This drives the "EE applications
  with data" figure, the volume factor and the removed fields with data. The first count
  (every record, every value that is not NULL) is shown next to it, as "any stored data",
  "all records" and "values". Without a figure to subtract from (a timeout, or estimated
  counts), user records are estimated as the total minus the records that modules
  installed.
- Edition detection by licence, with exceptions: Community modules whose manifest
  declares OEEL-1 (`account_payment_term` on 17.0, `l10n_it_edi_website_sale` on 16.0 and
  17.0) are treated as Community when the name, version and author match the list in
  `ce_license_exceptions.csv`; the report names them with the reason and the evidence. A
  database is reported as "unclear" rather than Enterprise when other OEEL-1 modules are
  installed without `web_enterprise` or any Enterprise application.
- A module of the official Community source is Odoo Community by name, whatever its
  author: `ce_modules.json` lists the modules of the branches 16.0 (517) and 17.0 (612)
  with the commit and the date. Official localisations such as `l10n_ar` or `l10n_de` are
  not shown as "custom or other". The report names the list used and what it recognised
  by name. Nothing besides the two exceptions above declares OEEL-1 on those branches.
- Mapping table of Community options: 45 draft rows for 35 Enterprise modules on 16.0 and
  17.0, none reviewed yet (`reviewed=no`). It covers, among others, accounting (assets,
  follow-ups, reports), helpdesk, documents, signatures, planning, subscriptions and
  rental, manufacturing (PLM, work orders), HR (appraisals, payroll), marketing
  automation, appointments, VoIP, invoice recognition, German, French, Belgian and Dutch
  reports, Sendcloud and DHL. Eight rows have no option yet.
- An indicative effort estimate from sample weights. Without any Enterprise module, no
  effort figure is shown: the estimate is "not applicable" and the JSON totals are
  `null`.

**HTML report**

- Opens with "At a glance", a page of its own when printed: a conclusion written from the
  figures with fixed sentences (one set each for Enterprise, Community and unclear
  databases), four figures (applications with data, records to migrate, high-risk
  customisations, indicative effort), and one row per Enterprise application with its
  data volume, coverage and data migration, with a key for the badges.
- Three inline SVG charts (data by application, effort by kind of work as a low-to-high
  range, installed modules by origin), each with a text description and a table or
  legend. Then the Enterprise applications with their Community and OCA options, the
  customisations at risk, the effort table, and a technical appendix with every figure
  and table behind the report, and a glossary.
- Function names come before technical names. Dates read "2 December 2026, 14:05 UTC".
  Hours are rounded to whole hours (the JSON keeps the exact figures). Sections that
  would be empty, such as the Enterprise ones on a Community database, are left out of
  the report and its contents; one sentence says so. The "draft mapping" notice appears
  once.
- One self-contained file of about 55 KB: it loads nothing and runs no script. Printing
  is A4 portrait, with table headers repeated and rows kept whole.

**For developers** (not part of the package)

- `tools/make_ce_modules.py` renews the list of official Community modules.
- `tools/check_mapping.py` checks every `core:` and `oca:` option of the mapping table on
  GitHub. It needs the network, so it stays outside the package; the tool itself never
  uses the network.
- `tools/sync_core.py` copies the core into the free Odoo module `edition_readiness_report`
  on the branches `16.0` and `17.0`, and records the source commit and a digest, so that a hand
  edit can be told from a sync.
- `tools/check_dist.py` checks what the wheel and the source distribution contain.
- Demo database builder, tests, and an optional check against a real Community schema.
