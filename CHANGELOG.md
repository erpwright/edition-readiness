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
- A database is reported as "unclear" rather than Enterprise when OEEL-1 modules are
  installed without `web_enterprise` or any Enterprise application. Some official
  Community images ship such a module.
- Demo database builder, tests, and an optional check against a real Community schema.
