# Enterprise to Community Scan, for Odoo 17

This branch (`17.0`) holds the free Odoo module **Enterprise to Community Scan**
(technical name `edition_readiness_report`). The module is the folder
`edition_readiness_report/` at the root of the branch. Its twin for Odoo 16 is on the branch
`16.0` of the same repository. The audit core that both share, and the command line tool
built on it, are on the `main` branch.

What it does and how to use it: [edition_readiness_report/README.md](edition_readiness_report/README.md).
It is licensed LGPL-3 ([LICENSE](LICENSE)).

## Layout

| Path | Content |
|---|---|
| `edition_readiness_report/` | The module. Copy this folder into an addons path to install it. |
| `edition_readiness_report/lib/` | Copy of the audit core, the report builders and their data files. Written by `tools/sync_core.py` on `main`; never edited by hand. |
| `docker-compose.yml` | Official `odoo:17` image and PostgreSQL, to test the module on a throwaway database. |
| `dev/` | Development helpers: made-up data for screenshots (`seed_demo_data.py`) and the script that takes them (`capture.py`). Not part of the module. |

## Run the tests

You need Docker. The images `odoo:17` and `postgres:16` are used as they are.

```
docker compose run --rm odoo odoo -d test17 -i account,edition_readiness_report \
    --without-demo=all --test-enable --test-tags=/edition_readiness_report --stop-after-init
docker compose down -v
```

On Windows with Git Bash, set `MSYS_NO_PATHCONV=1` first, or `/edition_readiness_report` is
rewritten as a path.

`account` is installed on purpose. Accounting brings modules whose manifest declares the
Enterprise license although they belong to Community (`account_payment_term` on Odoo 17), and
a clean Community database with Accounting must still report no Enterprise module.

The tests (`TransactionCase`, tagged `post_install`) check that the module installs, that a
clean Community database gives no Enterprise module (also with Accounting), that a made-up
Enterprise application with data is found, that users outside the group *Settings* have no
access, that the scan reads through a cursor of its own that starts with
`SET TRANSACTION READ ONLY`, that the manifest and the description page follow the rules of
Odoo Apps, and that `lib/` is the copy that was synced.

## Try it by hand

```
docker compose up -d db
docker compose run --rm odoo odoo -d demo17 -i edition_readiness_report --without-demo=all --stop-after-init
docker compose run --rm -T odoo odoo shell -d demo17 --no-http < dev/seed_demo_data.py
docker compose up -d odoo
```

Then open http://localhost:8069, sign in with `admin` / `admin` (the password of a new
database in the official image) and go to Settings > Readiness Report.
`docker compose down -v` removes everything.

## Update the copy of the core

On the `main` branch of the repository:

```
python tools/sync_core.py <path of a checkout of this branch>
python tools/sync_core.py <path of a checkout of this branch> --check
```

## For the registration on Odoo Apps

The module is at the root of the branch, in a folder named like the technical name. The
version in the manifest is `17.0.0.1.0`: it contains the series of Odoo and stays below 1.0
while the module is a beta. Nothing is registered yet.
