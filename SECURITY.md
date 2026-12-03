# Security policy

`edition-readiness` reads a database that holds business data, so we take reports about
its safety seriously. This page says how to report a problem and what to expect.

## Reporting a vulnerability

**Use GitHub private vulnerability reporting.** On the page of this repository, open the
**Security** tab and choose **Report a vulnerability**. The report stays private between
you and the maintainer until a fix is ready.

Please do not open a public issue or pull request for a vulnerability, and do not
include real customer data in a report: a minimal example on a made-up database is
enough.

<!-- TODO(1.3b): when the alias security@erpwright.com receives mail, add here:
"If you cannot use GitHub, write to security@erpwright.com." -->

A good report says:

- which version of the tool (`edition-readiness --version`) or of the Odoo module
  (the version in the module's manifest, for example `17.0.0.1.0`), and which Odoo and
  PostgreSQL versions;
- what you did, what you expected and what happened;
- the impact you see, in a sentence.

## What is in scope

- The command line tool and the audit and report code it shares with the Odoo module
  `edition_readiness_report` (branches `16.0` and `17.0`).
- The Odoo module itself: who may open or download a scan, and what a scan can read.

Examples of what we want to hear about:

- the tool writing to the database, or sending data anywhere other than to your
  PostgreSQL server;
- a database whose content, such as a module, model or field name, runs code or script in
  the report, or reads or writes files;
- a data file given with `--mapping`, `--weights`, `--ce-modules` or `--license-exceptions`
  that does more than be read as data;
- a user without the *Settings* group reaching a scan in the Odoo module.

Out of scope: weaknesses in Odoo, PostgreSQL or Python themselves (report those to their
projects), and the accuracy of the mapping table or of the effort figures, which are
documented as drafts and indications (open a normal issue for those).

## Supported versions

| Version | Supported |
|---|---|
| Latest release of `edition-readiness` (0.1.x until a newer minor version appears) | Yes |
| Module `edition_readiness_report` on the branches `16.0` and `17.0`, in step with that release | Yes |
| Anything older | No: please update first |

The tool is young (0.x). Fixes go into a new release rather than into old ones.

## What to expect

This project has one maintainer, who works on it on a best-effort basis.

- We acknowledge a report within **5 working days** (Monday to Friday).
- We tell you whether we consider it a vulnerability, and how we plan to deal with it,
  within **14 days**.
- We aim to publish a fix for a confirmed vulnerability within **90 days**, sooner for a
  serious one. If we need longer, we tell you why.
- When the fix is out, we publish a GitHub security advisory and credit you, unless you
  prefer not to be named. Please keep the details private until then, or until 90 days
  have passed.

There is no bug bounty.
