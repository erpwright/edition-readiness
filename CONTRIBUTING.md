# Contributing and development

This file is for people who change the code. To use the tool, read the
[README](README.md).

Bug reports and ideas are welcome as GitHub issues. Do not report a vulnerability in a
public issue: follow [SECURITY.md](SECURITY.md).

By contributing you agree that your contribution is licensed under the licence of the
project (LGPL-3.0-or-later, see [LICENSE](LICENSE)).

## Set up

Python 3.10 or newer, and Docker for the tests that need PostgreSQL.

```sh
python -m venv .venv
```

Activate it (`.venv\Scripts\Activate.ps1` in PowerShell, `. .venv/bin/activate` in a
POSIX shell), then:

```sh
python -m pip install -e ".[dev]"
```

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
ruff format --check .
```

```sh
docker compose down
```

### Optional: check against a real Community schema

This check installs Community Edition 16 and 17 with the official Docker images,
including the apps that bring in the Community modules declaring licence OEEL-1. It
checks that such a database is reported as Community with no effort figure. It then
creates manual customisations through the ORM, adds made-up Enterprise catalogue entries,
and compares the results with counts taken directly in SQL. It also runs the core inside
an Odoo shell on `env.cr`. It takes several minutes and downloads the `odoo:16` and
`odoo:17` images if you do not have them.

```sh
pytest -m slow
```

## Try it on the demo database

The demo database is entirely made up ("Demo Co"). It imitates the catalogue of version 16
or 17 with fake Enterprise modules, a custom module and Studio customisations.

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
both: 3 of 5 Enterprise applications hold data (4 by the first count, which also counts
what modules install and default values), 2 modules depend on Enterprise.

A made-up Community database, with accounting and modules that declare licence OEEL-1,
is built with `--edition community`. Expected result: edition "community", no Enterprise
module and no effort estimate.

```sh
python tests/fixtures/demo_db.py --version 17 --edition community
```

```sh
edition-readiness scan --dsn "postgresql://postgres:postgres@127.0.0.1:55432/er_demo_ce_v17" --out out/report_demo_ce_v17.html
```

The password above belongs to the throwaway test server, which only listens on
localhost. The folder `out/` is ignored by Git: a generated report describes one
database and must never be committed.

## Data files

The data files are in `edition_readiness/data/`. Changing one is a code change: run the
tests.

- **The mapping table**, `ee_ce_map.csv`. Check it against GitHub after changing it, and
  before a release. The script reads public GitHub pages, so it needs the network, which
  the tool itself never does; it is not part of the package, the wheel or the source
  distribution:

  ```sh
  python -I tools/check_mapping.py
  ```

  It looks up every `core:` and `oca:` option on the branch of each version of its row and
  checks that the module has a manifest that does not set `installable` to `False`. No
  token is needed; if `GITHUB_TOKEN` is set it is used to raise the rate limit. Exit
  status 0: all options pass; 1: an option is missing or not installable; 2: nothing
  failed but some could not be checked (network, rate limit). `--json-out FILE` also
  writes the results as JSON, and `--csv FILE` checks another table. A row is marked
  `reviewed=yes` only after somebody has judged by hand how well the options fit.
- **The list of official Community modules**, `ce_modules.json`. Renew it with
  `tools/make_ce_modules.py` before each release and when a version is added. To renew
  it, make sparse checkouts of the upstream branches (the commands are in the header of
  that script) and run it. With `--merge`, only the versions given on the command line
  are renewed and the others stay as they are.
- **The lists behind upgrade readiness**, `oca_modules.json` and
  `openupgrade_renames.json`. Both are built by `tools/make_upgrade_data.py` from public
  GitHub sources, through the GitHub CLI (`gh`, logged in with `gh auth login`): it
  needs the network, which the tool itself never does, and it is not part of the package.
  It reads every manifest with `ast.literal_eval` and `apriori.py` with `ast.parse`,
  never imports or runs anything, and keeps names only.

  ```sh
  python -I tools/make_upgrade_data.py oca --version 18.0 --version 19.0 --merge
  ```

  ```sh
  python -I tools/make_upgrade_data.py openupgrade --version 18.0 --version 19.0 --merge
  ```

  `oca` lists, for each version and each repository of the GitHub organisation OCA that
  has the branch, the commit of the branch and the modules whose manifest does not set
  `installable` to a false value (archived repositories, OCB and OpenUpgrade are skipped).
  A whole version takes a few minutes and a few dozen GraphQL requests. `openupgrade`
  records `renamed_modules` and `merged_modules` of `openupgrade_scripts/apriori.py` for
  each version, with the commit and its date. Without `--version` all the default
  versions are renewed (OCA 16.0 to 20.0, OpenUpgrade 17.0 to 20.0); `--merge` keeps the
  versions of the file that are not named; `--fetched` sets the date written to the file
  and `--out` the file. Each version records its branch, its commits and the date it was
  read. Renew them before a release, and when a version is added: also add the official
  modules of that version with `tools/make_ce_modules.py`, because the upgrade part
  offers a target only when the three files cover it.
- **Weights for upgrade readiness** are in `effort_weights.json`, under
  `upgrade_fixed_hours`, `upgrade_module_hours` and `upgrade_extra_version_factor`. The
  three keys come together: a file with one or two of them is refused, and a file with
  none turns the upgrade estimate off. The other keys are unchanged.
- **Licence exceptions**, `ce_license_exceptions.csv`. A Community module that declares
  OEEL-1 is added only with evidence (image build or upstream commit).

## Layout

| Path | Content |
|---|---|
| `edition_readiness/core/` | The audit. Standard library only; takes any DB-API cursor, including Odoo's `env.cr`. |
| `edition_readiness/report/` | HTML and JSON rendering. Standard library only. |
| `edition_readiness/cli.py` | Command line and the read-only connection. |
| `edition_readiness/data/` | Mapping table, licence exceptions, official Community module list, OCA module list, OpenUpgrade renames, effort weights, branding. |
| `tools/` | Development helpers, not part of the package: `make_ce_modules.py` renews the official module list from checkouts; `make_upgrade_data.py` renews the OCA module list and the OpenUpgrade renames from GitHub; `check_mapping.py` checks the mapping table against GitHub; `sync_core.py` copies the core into the Odoo module branches; `check_dist.py` checks what the wheel and the source distribution contain. |
| `tests/` | Tests, the demo database builder and the optional real-schema check. |

`core/` and `report/` must stay compatible with Python 3.8, because they are embedded in
the Odoo module. The tests check their syntax, and CI imports them on 3.8.

To embed the core elsewhere:

```python
from edition_readiness.core import (
    UpgradeData,
    load_ce_modules,
    load_license_exceptions,
    load_mapping,
    load_oca_modules,
    load_openupgrade_renames,
    load_weights,
    run_audit,
)

result = run_audit(
    env.cr,
    load_mapping(mapping_path),
    load_weights(weights_path),
    license_exceptions=load_license_exceptions(exceptions_path),  # required
    ce_modules=load_ce_modules(ce_modules_path),  # required
    isolate=lambda: env.cr.savepoint(flush=False),  # a timed-out count must not abort the rest
    upgrade_data=UpgradeData(load_oca_modules(oca_path), load_openupgrade_renames(renames_path)),
    target="18.0",  # optional: the default is the next major version
)
```

A host that does not use autocommit must pass `isolate`. It is also responsible for the
read-only guarantee and the statement timeout. `result.summary.effort_low_h` and
`effort_high_h` are `None` when no Enterprise module is installed. Without `upgrade_data`
the upgrade part is not run (`result.upgrade.status` is `"not_run"`); an explicit
`target` that is not later than the version of the database, or that the data do not
cover, raises `AuditError` early, before the counting starts.

## The Odoo module

The free Odoo module lives on the branches `16.0` and `17.0`, in the folder
`edition_readiness_report/`. Each carries a copy of the core in
`edition_readiness_report/lib/`, written by `tools/sync_core.py` from a clean checkout of
`main` and never edited by hand:

```sh
python tools/sync_core.py <path of a checkout of the module branch>
python tools/sync_core.py <path of a checkout of the module branch> --check
```

## Releasing

For the maintainers. A release is a tag `vX.Y.Z` that matches `__version__` in
`edition_readiness/__init__.py`.

1. Renew `ce_modules.json`, `oca_modules.json` and `openupgrade_renames.json`; run
   `tools/check_mapping.py`; run the tests.
2. In [CHANGELOG.md](CHANGELOG.md), give the version its date.
3. Build and check the files without uploading them:

   ```sh
   python -m build
   ```

   ```sh
   twine check --strict dist/*
   ```

   ```sh
   python tools/check_dist.py dist/*
   ```

4. Push the tag. The workflow `release.yml` runs only for a tag, builds the files again
   and publishes them to PyPI through a trusted publisher (no token is stored).
5. Run `tools/sync_core.py` for each module branch.
