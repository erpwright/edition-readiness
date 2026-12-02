# Changelog

## 0.1.0 — unreleased

First version of the audit core and the command line.

### Added

- `edition-readiness scan`: read-only scan of a version 16 or 17 database, with HTML
  and JSON output (`schema_version` 0.1).
- Detection of Enterprise applications and technical modules, modules depending on
  Enterprise, models and fields that would be removed (with record, value, attachment
  and message counts), and Studio and manual customizations with risk flags.
- Mapping table of community options (45 draft rows for 35 Enterprise modules on 16.0
  and 17.0, none reviewed yet) and an indicative effort estimate from sample weights.
  Both can be replaced from the command line. The 20 first rows are unchanged but for the
  date in one note; the others add, among others, manufacturing (PLM, work orders), HR
  (appraisals, payroll), marketing automation, appointments, rental, VoIP, invoice
  recognition, German, French, Belgian and Dutch reports, Sendcloud and DHL. Eight rows
  have no option yet.
- Planner estimates when a count times out, or on request with `--estimate-counts`.
- Unreadable tables are reported as such, never as missing or empty. An application
  whose data cannot be checked is marked "not verified", not "no data".
- Community modules whose manifest declares licence OEEL-1 (`account_payment_term` on
  17.0, `l10n_it_edi_website_sale` on 16.0 and 17.0) are treated as Community when the
  name, version and author match the list in `ce_license_exceptions.csv`, replaceable
  with `--license-exceptions`. The report names them with the reason and evidence. This
  fixes a Community database with accounting being reported as "unclear", with modules
  falsely shown as depending on Enterprise and effort hours for work that did not exist.
- Without any Enterprise module, no effort figure is shown: the estimate is "not
  applicable" and the JSON totals are `null`.
- `run_audit` requires `license_exceptions` and `ce_modules` arguments, so that a host
  cannot leave them out by accident.
- An application is now "with data" only when it holds user records (records that no
  module installed, which excludes default stages, teams and the like) or values that are
  set (check box checked, number not zero, text not empty). This drives the "EE
  applications with data" figure, the volume factor and the removed fields with data.
  The first count (every record, every value that is not NULL) is kept next to it, as
  "any stored data", "all records" and "values". Without a figure to subtract from (a
  timeout, or estimated counts), user records are estimated as the total minus the
  records that modules installed. **JSON `schema_version` is now 0.2**: `has_data`,
  `enterprise_applications_with_data` and `removed_fields_with_data` changed meaning, and
  `user_rows`, `filled_values`, `has_stored_data` and others were added.
- A module of the official Community source is Odoo Community by name, whatever its
  author: `ce_modules.json` lists the modules of the branches 16.0 (517) and 17.0 (612)
  with the commit and the date, replaceable with `--ce-modules`. Official localisations
  such as `l10n_ar` or `l10n_de` are no longer shown as "custom or other". The report
  names the list used and what it recognised by name. `tools/make_ce_modules.py`
  renews the list.
- The upstream branches were scanned for modules declaring OEEL-1: nothing besides the two
  already in `ce_license_exceptions.csv`, whose evidence now names the commits.
- Keyword "odoo" added to the package metadata, to say which databases it is for.
- A database is reported as "unclear" rather than Enterprise when other OEEL-1 modules
  are installed without `web_enterprise` or any Enterprise application.
- `tools/check_mapping.py`, for development only: checks every `core:` and `oca:` option
  of the mapping table on GitHub (module present on the branch of its version, manifest
  not `installable: False`). It needs the network, so it stays outside the package, the
  wheel and the source distribution; the tool itself still never uses the network. No
  token needed, `GITHUB_TOKEN` is used when set. Tested offline.
- The contact address `hello@erpwright.com` is set in `branding.json`. It is shown as a
  `mailto:` link in the "Next steps" section of `--branding full`, and nowhere with
  `minimal` or `none`.
- `tools/sync_core.py`, for development only: copies `core/`, `report/` and the data files
  into `edition_readiness_report/lib/` of a checkout of the branch `16.0` or `17.0`, where the
  free Odoo module of the same name lives, and records the source commit and a digest in
  `lib/SOURCE`. `--check` tells a hand edit from a sync. It stays outside the package, the
  wheel and the source distribution.
- Demo database builder, tests, and an optional check against a real Community schema.

### Changed

- The HTML report was redesigned; the JSON is unchanged (`schema_version` 0.2). It now
  opens with "At a glance", a page of its own when printed: a conclusion written from the
  figures with fixed sentences (one set each for Enterprise, Community and unclear
  databases), four figures (applications with data, records to migrate, high-risk
  customizations, indicative effort), and one row per Enterprise application with its
  data volume, coverage and data migration, with a key for the badges. Three inline SVG
  charts follow (data by application, effort by kind of work as a low-to-high range,
  installed modules by origin), each with a text description and a table or legend.
  Then come the Enterprise applications with their Community and OCA options, the
  customizations at risk, the effort table, and a technical appendix that keeps every
  figure and table of the earlier report (scan details, technical modules, removed
  models and fields, all Studio items, OEEL-1 modules treated as Community, method and
  limitations) and adds a glossary.
- Function names come before technical names. Dates read "2 December 2026, 14:05 UTC".
  Hours are rounded to whole hours (the JSON keeps the exact figures); numbers have
  thousands separators. The "draft mapping" notice appears once, not on every row.
  Sections that would be empty, such as the Enterprise ones on a Community database, are
  left out of the report and its contents; one sentence says so.
- With `--branding full`, a brand line opens the report and the "Next steps" section lists
  what a manual audit adds (placeholder wording, to be replaced by the text of package
  2.1). `minimal` keeps one author line; `none` shows no brand. One palette for all three.
- Printing is A4 portrait (it was landscape), with table headers repeated and rows kept
  whole. The page loads nothing and runs no script; it is about 55 KB for the demo database.

