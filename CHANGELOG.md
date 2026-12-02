# Changelog

## 0.1.0 — unreleased

First version of the audit core and the command line.

### Added

- `edition-readiness scan`: read-only scan of a version 16 or 17 database, with HTML
  and JSON output (`schema_version` 0.1).
- Detection of Enterprise applications and technical modules, modules depending on
  Enterprise, models and fields that would be removed (with record, value, attachment
  and message counts), and Studio and manual customizations with risk flags.
- Mapping table of community options (20 draft rows, none reviewed yet) and an
  indicative effort estimate from sample weights. Both can be replaced from the
  command line.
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
- Demo database builder, tests, and an optional check against a real Community schema.
