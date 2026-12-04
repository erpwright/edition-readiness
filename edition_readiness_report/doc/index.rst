Enterprise to Community Scan
============================

Technical name: ``edition_readiness_report``.

A read-only check for anyone weighing a move from Enterprise to Community, or wanting to
know what a database uses from Enterprise. It takes stock of an Odoo database: which
installed modules are Community, Enterprise, OCA or other third party, which data sits
in models that only an Enterprise module defines, which Studio and manual customisations
exist, and which modules depend on Enterprise modules. Each scan is kept as a record with
an HTML report and a JSON file.

Usage
-----

#. Open *Settings > Readiness Report*.
#. Press *New*, then *Run scan*.
#. When the scan is done, download the HTML report (a single page that opens in any
   browser, even offline) or the JSON data.

Every scan is a new record, so the list shows the history. Deleting a record deletes
its two files.

What the report contains
------------------------

* the installed modules by licence and origin;
* for each Enterprise application, the records created by users, attachments, messages
  and fields with values in the models it defines (counts only, never record content);
* the Studio and manual customisations, with risk flags;
* the modules that depend on Enterprise modules;
* Community and OCA options for Enterprise applications, from a table that ships with
  the module and has not been reviewed yet;
* an indicative range of hours from sample weights. It is not a quote. On a database
  without Enterprise modules it reads "Not applicable".

The downloaded report is titled "Edition Readiness Report", like the report of the
command line tool ``edition-readiness``.

Access rights
-------------

Only users of the group *Settings* (Administration: Settings) see the menu, create
scans and run them. Nobody else has any access to the scans.

How it reads the database
-------------------------

The scan opens a database cursor of its own, declares the transaction read only before
anything else and rolls it back at the end. The only things written are the scan record
and its two attachments, by the normal request. The module makes no network call, has no
scheduled action, reads no configuration parameter and sends no data anywhere.

Limits
------

* Tested on Odoo 16.0 and 17.0 databases; other versions are reported with a warning.
* Counts that take longer than 30 seconds are replaced by the planner's estimate and
  marked as such. On a very large database, the figures are then a lower bound.
* The list of Community modules and the list of Community modules that declare the
  Enterprise licence come from the Odoo source as of the date shown in the report.
* The table of Community options is a draft. Treat the options and the hours as a
  starting point for a review, not as a plan or a quote.
* Custom modules whose name equals the name of an official module are treated as
  official.
