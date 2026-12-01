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
- `run_audit` requires a `license_exceptions` argument.
- A database is reported as "unclear" rather than Enterprise when other OEEL-1 modules
  are installed without `web_enterprise` or any Enterprise application.
- Demo database builder, tests, and an optional check against a real Community schema.
