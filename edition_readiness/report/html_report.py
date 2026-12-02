"""Renders a report document (see document.py) as one self-contained HTML file.

Every value goes through html.escape. Table cells are escaped unless they are
wrapped in :class:`Raw`, which is only used for markup built in this module.
"""

import html

from .style import CSS

BRANDING_MODES = ("full", "minimal", "none")

_EDITIONS = {
    "enterprise": "Enterprise",
    "community": "Community",
    "unclear": "Unclear (see notes)",
}
_CATEGORIES = {
    "enterprise": "Enterprise",
    "odoo_community": "Odoo Community",
    "oca": "OCA",
    "third_party_proprietary": "Third party, proprietary",
    "custom_or_other": "Custom or other third party",
}
_COVERAGE = {"full": "good", "partial": "warn", "none": "bad"}
_MIGRATION = {"none": "good", "light": "warn", "heavy": "bad"}
_PROBLEMS = {
    "timeout": "timed out",
    "no_access": "no read access",
    "no_statistics": "has data, amount unknown",
    "no_relation_table": "not counted",
    "no_column": "not counted",
    "unsupported_name": "not counted",
    "unknown": "unknown",
}
_TABLE_STATUS = {
    "view": "SQL view",
    "no_table": "no table",
    "unsupported_name": "unsupported table name",
    "no_access": "no read access",
}


class Raw(str):
    """A string that is already safe HTML."""


def esc(value):
    if isinstance(value, Raw):
        return value
    return Raw(html.escape("" if value is None else str(value), quote=True))


def code(value):
    """A technical name, allowed to wrap after "_", "." and "/" in narrow columns."""
    text = str(esc(value))
    for separator in ("_", ".", "/"):
        text = text.replace(separator, separator + "<wbr>")
    return Raw("<code>%s</code>" % text)


def badge(text, tone="neutral"):
    return Raw('<span class="badge %s">%s</span>' % (esc(tone), esc(text)))


def join(parts, separator=" "):
    return Raw(separator.join(esc(p) for p in parts))


def bullet_list(items):
    if not items:
        return Raw("—")
    return Raw('<ul class="plain">%s</ul>' % "".join("<li>%s</li>" % esc(item) for item in items))


def number(value):
    return format(value, ",")


def hours(value):
    return format(round(value, 2), ",g") if value < 1000000 else number(int(value))


def size_text(value):
    if value is None:
        return "—"
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024:
            return "%d B" % value if unit == "B" else "%.1f %s" % (amount, unit)
        amount /= 1024
    return "%.1f TB" % amount


def count_cell(count):
    if count is None:
        return Raw("—")
    if count["value"] is None:
        return esc(_PROBLEMS.get(count["problem"], "unknown"))
    if count["estimate"]:
        return Raw("≈&nbsp;%s %s" % (number(count["value"]), badge("estimate", "warn")))
    return esc(number(count["value"]))


def table(headers, rows, numeric=(), total=None, empty="None found."):
    """``numeric`` holds the indexes of right-aligned columns."""
    if not rows:
        return '<p class="muted">%s</p>' % esc(empty)

    def cells(values, tag):
        return "".join(
            "<%s%s>%s</%s>" % (tag, ' class="num"' if i in numeric else "", esc(v), tag)
            for i, v in enumerate(values)
        )

    body = "".join("<tr>%s</tr>" % cells(row, "td") for row in rows)
    if total is not None:
        body += '<tr class="total">%s</tr>' % cells(total, "td")
    return (
        '<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
        % (
            cells(headers, "th"),
            body,
        )
    )


def section(anchor, title, parts):
    return '<section id="%s"><h2>%s</h2>%s</section>' % (anchor, esc(title), "".join(parts))


def paragraph(text, css_class=""):
    attribute = ' class="%s"' % css_class if css_class else ""
    return "<p%s>%s</p>" % (attribute, esc(text))


def module_cell(module, title):
    cell = code(module)
    if title and title != module:
        cell = Raw('%s<br><span class="muted small">%s</span>' % (cell, esc(title)))
    return cell


def alternatives_cell(mapping, note=""):
    if mapping is None:
        return esc(note or "—")
    items = [
        join([badge(a["source"].replace("_", " ")), code(a["reference"])])
        for a in mapping["alternatives"]
    ]
    return bullet_list(items) if items else Raw("No alternative identified")


def coverage_cell(mapping):
    if mapping is None:
        return Raw("—")
    return badge(mapping["coverage"], _COVERAGE.get(mapping["coverage"], "neutral"))


def migration_cell(mapping):
    if mapping is None:
        return Raw("—")
    value = mapping["data_migration"]
    return badge(value, _MIGRATION.get(value, "neutral"))


def gaps_cell(mapping):
    if mapping is None:
        return Raw("—")
    parts = [esc(mapping["gaps"])]
    if not mapping["reviewed"]:
        parts.append(badge("draft mapping, not reviewed", "warn"))
    return join(parts, "<br>")


def data_cell(data):
    parts = []
    if data["models_with_data"]:
        text = "%s user record(s) in %d model(s)" % (
            number(data["user_records"]),
            data["models_with_data"],
        )
        if data["user_records_estimated"]:
            text += " (estimated)"
        if data["user_records_unknown"]:
            text += " (some counts unknown)"
        if data["records"] != data["user_records"]:
            text += "; %s in total" % number(data["records"])
        parts.append(text)
    elif data["models_with_stored_data"]:
        parts.append("no user records; %s record(s) installed by modules" % number(data["records"]))
    if data["attachments"]:
        parts.append("%s attachment(s)" % number(data["attachments"]))
    if data["messages"]:
        parts.append("%s message(s)" % number(data["messages"]))
    if data["removed_fields_with_data"]:
        parts.append("%d removed field(s) with values set" % data["removed_fields_with_data"])
    default_only = data["removed_fields_with_stored_data"] - data["removed_fields_with_data"]
    if default_only > 0:
        parts.append("%d removed field(s) hold only default values" % default_only)
    return bullet_list(parts)


# -- sections --------------------------------------------------------------------


def _summary(document):
    summary, overview = document["summary"], document["overview"]
    records = number(summary["records_in_removed_models"])
    if summary["records_include_estimates"]:
        records = "≈ " + records
    if summary["records_incomplete"]:
        records += " +"
    user_records = number(summary["user_records_in_removed_models"])
    if summary["user_records_include_estimates"]:
        user_records = "≈ " + user_records
    if summary["user_records_incomplete"]:
        user_records += " +"
    with_data = str(summary["enterprise_applications_with_data"])
    if summary["enterprise_applications_unverified"]:
        with_data += " +"
    if summary["effort_low_h"] is None:
        effort_range = "Not applicable"
    else:
        effort_range = "%s–%s h" % (
            hours(summary["effort_low_h"]),
            hours(summary["effort_high_h"]),
        )
    cards = [
        (overview["series"] or "unknown", "Version"),
        (_EDITIONS.get(overview["edition"], overview["edition"]), "Edition"),
        (summary["enterprise_applications"], "Enterprise applications"),
        (with_data, "EE applications with data"),
        (summary["enterprise_modules"], "Enterprise modules"),
        (summary["dependent_modules"], "Modules depending on Enterprise"),
        (records, "Records in models that would be removed"),
        (user_records, "…of which not installed by modules"),
        (summary["studio_items"], "Studio and manual customizations"),
        (effort_range, "Indicative effort"),
    ]
    parts = [
        '<div class="cards">%s</div>'
        % "".join(
            '<div class="card"><div class="value">%s</div><div class="label">%s</div></div>'
            % (esc(value), esc(label))
            for value, label in cards
        )
    ]
    if (
        summary["records_incomplete"]
        or summary["user_records_incomplete"]
        or summary["enterprise_applications_unverified"]
    ):
        parts.append(
            paragraph(
                "“+” means at least this many: some data could not be checked.", "muted small"
            )
        )
    if document["warnings"]:
        title = "Notes on this scan"
        if summary["incomplete"]:
            title += " — some figures are incomplete"
        parts.append(
            '<div class="notice"><strong>%s</strong><ul>%s</ul></div>'
            % (esc(title), "".join("<li>%s</li>" % esc(w) for w in document["warnings"]))
        )
    reclassified = document["reclassified_modules"]
    official = document["ce_module_list"]
    licensed = "yes" if overview["enterprise_license_installed"] else "no"
    if reclassified and not summary["enterprise_modules"]:
        licensed = "yes, only in modules treated as Community (listed below)"
    rows = [
        ["Base module version", code(overview["base_version"])],
        ["Enterprise-licensed (OEEL-1) modules installed", licensed],
        ["web_enterprise installed", "yes" if overview["web_enterprise_installed"] else "no"],
        ["Installed modules", number(overview["installed_modules"])],
    ]
    if official["available"]:
        source = "%s, %s modules" % (official["series"], number(official["listed_modules"]))
        if official["commit"]:
            source += ", commit %s" % official["commit"][:10]
        if official["fetched"]:
            source += ", taken on %s" % official["fetched"]
        rows.append(["List of official Community modules", source])
    else:
        rows.append(["List of official Community modules", "none for this version"])
    for category, label in _CATEGORIES.items():
        rows.append(["— " + label, number(overview["modules_by_category"].get(category, 0))])
    rows += [
        [
            "Enterprise modules that are not applications",
            number(summary["enterprise_technical_modules"]),
        ],
        [
            "Enterprise applications with any stored data (first count: any record, any value "
            "that is not NULL)",
            number(summary["enterprise_applications_with_stored_data"]),
        ],
        ["Models that would be removed (with a table)", number(summary["removed_models"])],
        [
            "Fields removed from remaining models (all / with values set / not NULL)",
            "%d / %d / %d"
            % (
                summary["removed_fields"],
                summary["removed_fields_with_data"],
                summary["removed_fields_with_stored_data"],
            ),
        ],
        ["Customizations flagged high risk", number(summary["studio_high_risk_items"])],
    ]
    parts.append(table(["Detail", "Value"], rows))
    if official["recognised_by_name"]:
        parts.append(
            paragraph(
                "Recognised as Odoo Community by name, although their author is not Odoo S.A.: "
                + ", ".join(official["recognised_by_name"])
                + ".",
                "muted small",
            )
        )
    if reclassified:
        parts += _reclassified(reclassified)
    return section("summary", "Summary", parts)


def _reclassified(modules):
    return [
        "<h3>%s</h3>" % esc("OEEL-1 modules treated as Community"),
        paragraph(
            "These modules declare licence OEEL-1. Their name and version are on the list of "
            "Community modules that do so, and Odoo S.A. is their author, so they are not "
            "counted as Enterprise and add no effort. This is how the report classifies them, "
            "not a statement about licence terms. The reason and evidence are given so that "
            "you can check them."
        ),
        table(
            ["Module", "Reason", "Evidence", "Checked"],
            [
                [module_cell(m["module"], m["title"]), m["reason"], m["evidence"], m["checked"]]
                for m in modules
            ],
            (3,),  # keeps the date on one line
        ),
    ]


def _status_cell(application):
    if application["has_data"]:
        return badge("has data", "warn")
    if application["data"]["unverified"]:
        return badge("not verified", "bad")
    if application["has_stored_data"]:
        return badge("only default data")
    return badge("no data found")


def _applications(document):
    applications = sorted(
        document["enterprise_applications"], key=lambda a: (not a["has_data"], a["module"])
    )
    rows = []
    for application in applications:
        mapping = application["mapping"]
        rows.append(
            [
                module_cell(application["module"], application["title"]),
                _status_cell(application),
                data_cell(application["data"]),
                alternatives_cell(mapping, application["mapping_note"]),
                coverage_cell(mapping),
                migration_cell(mapping),
                gaps_cell(mapping),
            ]
        )
    parts = [
        paragraph(
            "“EE applications with data” counts the applications below that hold data in a "
            "model or field that would be removed. Technical and bridge modules are not counted."
        ),
        table(
            [
                "Application",
                "Status",
                "Data",
                "Community / OCA options",
                "Coverage",
                "Data migration",
                "Known gaps",
            ],
            rows,
            empty="No Enterprise application is installed.",
        ),
    ]
    return section("applications", "Enterprise applications & community alternatives", parts)


def _technical(document):
    rows = []
    for module in document["enterprise_technical_modules"]:
        mapping = module["mapping"]
        related = [code(a) for a in module["related_applications"]]
        rows.append(
            [
                module_cell(module["module"], module["title"]),
                join(related, ", ") if related else Raw("none"),
                data_cell(module["data"]),
                alternatives_cell(mapping),
                gaps_cell(mapping),
            ]
        )
    parts = [
        paragraph(
            "Technical and bridge modules. The first related application is the one their "
            "data is counted under."
        ),
        table(
            [
                "Module",
                "Related application(s)",
                "Data it defines",
                "Community / OCA options",
                "Known gaps",
            ],
            rows,
        ),
    ]
    return section("technical", "Enterprise technical modules", parts)


def _dependents(document):
    rows = [
        [
            module_cell(d["module"], d["title"]),
            _CATEGORIES.get(d["category"], d["category"]),
            "direct" if d["direct"] else "indirect",
            join([code(m) for m in d["chain"]], " → "),
        ]
        for d in document["dependent_modules"]
    ]
    parts = [
        paragraph(
            "Modules that are not Enterprise but depend on it. They cannot stay installed "
            "unchanged once Enterprise modules are removed."
        ),
        table(["Module", "Origin", "Dependency", "Example chain"], rows),
    ]
    return section("dependents", "Modules depending on Enterprise", parts)


def _model_rows(models):
    return [
        [
            module_cell(m["model"], m["label"]),
            code(m["defined_by"]),
            join([code(d) for d in m["declared_by"]], ", "),
            count_cell(m["user_rows"]),
            count_cell(m["rows"]),
            count_cell(m["attachments"]),
            size_text(m["attachment_bytes"]),
            count_cell(m["messages"]),
        ]
        for m in models
    ]


def _removed_models(document):
    headers = [
        "Model",
        "Defined by",
        "Declared by",
        "User records",
        "All records",
        "Attachments",
        "Attachment size",
        "Chatter messages",
    ]
    numeric = (3, 4, 5, 6, 7)
    models = document["removed_models"]
    only = [m for m in models if m["enterprise_only"]]
    shared = [m for m in models if not m["enterprise_only"]]
    parts = [
        paragraph(
            "Models that exist only because of Enterprise modules and modules depending on them. "
            "User records are those that no module installed; all records also include "
            "defaults such as stages or teams."
        ),
        "<h3>%s</h3>" % esc("Declared by Enterprise modules only"),
        table(headers, _model_rows(only), numeric),
        "<h3>%s</h3>" % esc("Also declared by non-Enterprise modules that depend on Enterprise"),
        table(headers, _model_rows(shared), numeric),
    ]
    without = document["models_without_table"]
    if without:
        parts.append("<h3>%s</h3>" % esc("Removed models without a table (records not counted)"))
        parts.append(
            paragraph(
                "Abstract models and SQL views store nothing. A model with a custom table name "
                "also appears here, so check any entry that has attachments or messages.",
                "muted small",
            )
        )
        rows = [
            [
                code(m["model"]),
                code(m["defined_by"]),
                _TABLE_STATUS.get(m["table_status"], m["table_status"]),
                count_cell(m["attachments"]),
                count_cell(m["messages"]),
            ]
            for m in without
        ]
        parts.append(
            table(
                ["Model", "Defined by", "Reason", "Attachments", "Chatter messages"],
                rows,
                (3, 4),
            )
        )
    return section("removed-models", "Data in models removed with Enterprise", parts)


def _removed_fields(document):
    fields = document["removed_fields"]
    shown = [
        f for f in fields if f["has_data"] or f["has_stored_data"] or f["values"]["value"] is None
    ]
    empty = [
        f
        for f in fields
        if not (f["has_data"] or f["has_stored_data"]) and f["values"]["value"] is not None
    ]
    storage = {
        "column": "column",
        "relation_table": "relation table",
        "attachment": "attachments",
        "none": "—",
    }
    rows = []
    for field in shown:
        where = esc(storage.get(field["storage"], field["storage"]))
        if field["relation_table"]:
            where = join([where, code(field["relation_table"])])
        values = count_cell(field["values"])
        if field["attachment_bytes"]:
            values = join([values, esc("(%s)" % size_text(field["attachment_bytes"]))])
        note = field["note"] or "—"
        if field["has_stored_data"] and not field["has_data"]:
            note = "only default values"
        rows.append(
            [
                code(field["model"]),
                code(field["field"]),
                field["type"],
                join([code(m) for m in field["declared_by"]], ", "),
                where,
                values,
                count_cell(field["filled_values"]),
                note,
            ]
        )
    parts = [
        paragraph(
            "Stored fields that Enterprise modules, or modules depending on them, add to models "
            "that remain. “Values” counts what is not NULL. “Set” counts what is in use: a check "
            "box that is checked, a number that is not zero, text that is not empty. A column "
            "filled on every row by a default value therefore has many values and none set."
        ),
        table(
            ["Model", "Field", "Type", "Declared by", "Stored in", "Values", "Set", "Note"],
            rows,
            (5, 6),
            empty="No removed field holds data.",
        ),
    ]
    if empty:
        names = join([code("%s.%s" % (f["model"], f["field"])) for f in empty], ", ")
        parts.append(
            '<p class="small"><strong>%s</strong> %s</p>'
            % (esc("%d removed field(s) with no value:" % len(empty)), names)
        )
    return section("removed-fields", "Fields removed with Enterprise", parts)


def _risk_cell(item):
    if not item["high_risk"]:
        return Raw("—")
    return join([badge("high risk", "bad"), esc(item["risk_reason"])])


def _studio(document):
    studio = document["studio"]
    labels = [
        ("model", "Models"),
        ("field", "Fields"),
        ("view", "Views"),
        ("action_or_menu", "Actions and menus"),
        ("other", "Other records"),
    ]
    parts = [
        paragraph(
            "Records registered by Studio, plus models and fields created by hand. "
            "%d item(s) are flagged high risk." % studio["high_risk_items"]
        ),
        table(
            ["Kind", "Items"],
            [[label, number(studio["counts"][key])] for key, label in labels],
            (1,),
            total=["Total", number(studio["total_items"])],
        ),
    ]
    if studio["models"]:
        parts.append("<h3>Custom models</h3>")
        parts.append(
            table(
                ["Model", "Origin"],
                [[module_cell(m["model"], m["label"]), m["origin"]] for m in studio["models"]],
            )
        )
    if studio["fields"]:
        fields = sorted(
            studio["fields"], key=lambda f: (not f["high_risk"], f["model"], f["field"])
        )
        parts.append("<h3>Custom fields</h3>")
        parts.append(
            table(
                ["Model", "Field", "Type", "Origin", "Risk"],
                [
                    [code(f["model"]), code(f["field"]), f["type"], f["origin"], _risk_cell(f)]
                    for f in fields
                ],
            )
        )
    if studio["views"]:
        views = sorted(studio["views"], key=lambda v: (not v["high_risk"], v["model"], v["view"]))
        parts.append("<h3>Studio views</h3>")
        parts.append(
            table(
                ["View", "Model", "Type", "Inherits", "Risk"],
                [
                    [
                        v["view"],
                        code(v["model"]),
                        v["view_type"],
                        code(v["inherits"]) if v["inherits"] else Raw("—"),
                        _risk_cell(v),
                    ]
                    for v in views
                ],
            )
        )
    if studio["other_records"]:
        parts.append("<h3>Other Studio records (counted only)</h3>")
        parts.append(
            table(
                ["Record type", "Items"],
                [
                    [code(name), number(info["count"])]
                    for name, info in sorted(studio["other_records"].items())
                ],
                (1,),
            )
        )
    return section("studio", "Studio customizations", parts)


def _effort(document):
    estimate = document["effort"]
    if not estimate["applicable"]:
        return section("effort", "Effort estimate", [paragraph(estimate["note"])])
    parts = [
        paragraph(estimate["disclaimer"], "disclaimer"),
        table(
            ["Line", "Basis", "Low (h)", "High (h)"],
            [
                [line["item"], line["basis"], hours(line["low_h"]), hours(line["high_h"])]
                for line in estimate["lines"]
            ],
            (2, 3),
            total=[
                "Total",
                "",
                hours(estimate["total_low_h"]),
                hours(estimate["total_high_h"]),
            ],
        ),
    ]
    return section("effort", "Effort estimate", parts)


def _method(document):
    method = [
        "The scan reads the database catalog (installed modules, dependencies, models, fields, "
        "external identifiers and view inheritance) and counts rows. It does not retrieve "
        "record content, file names or message text, and it only runs SELECT statements.",
        "Enterprise modules are installed modules licensed OEEL-1. The exception is a listed "
        "Community module that declares this licence: its name and version must be on the "
        "list and Odoo S.A. must be its author. Such modules are named in the summary.",
        "A module of the official Community source, named in the list shown in the summary, is "
        "Odoo Community whatever its manifest says about the author; the author test (Odoo S.A.) "
        "only applies to the others. Without a list for the version, only the author is used.",
        "A model or field is removed when every module declaring it is an Enterprise module or "
        "depends on one.",
        "A technical Enterprise module is linked to the applications it depends on. Its data is "
        "counted under the nearest one; between equally near ones, under the one whose name "
        "starts the module name.",
        "An application has data when one of its removed models holds a user record (one that "
        "no module installed) or an attachment or message, or when one of its removed fields has "
        "a value that is set. A record counts as installed by a module when an installed module "
        "owns an external identifier for it; identifiers made by an import, an export or Studio "
        "do not count. A field value is set when a check box is checked, a number is not zero or "
        "a text is not empty; other types count when they are not NULL. The first count (any "
        "record, any value that is not NULL) is shown next to it.",
        "The data volume factor of an application uses its user records in the removed models.",
    ]
    if document["options"].get("estimate_counts"):
        method.append(
            "This scan was run with estimated counts: figures marked “estimate” come from "
            "PostgreSQL planner statistics and may be out of date."
        )
    limitations = [
        "All figures and hours are indicative. A manual review is needed before any decision.",
        "“Has data” can still overstate: a selection or text column filled by a default value, "
        "or an attachment on a record that a module installed, counts as data.",
        "Data that an application keeps in extra fields on remaining models does not raise its "
        "data volume factor.",
        "A model with a custom table name is listed as having no table and is not counted.",
        "Risk flags cover custom fields on removed models and Studio views that inherit views of "
        "removed modules. View contents, relations pointing to removed models, automations, "
        "server actions, reports, filters and access rules are not analysed.",
        "Custom source code is not analysed; only declared module dependencies are.",
        "The list of Community modules that declare licence OEEL-1 covers only what was "
        "checked. Another such module would be counted as Enterprise.",
        "Attachment sizes come from the database. Files in the filestore are not checked.",
        "Tested on versions 16.0 and 17.0.",
        "Alternatives marked “draft mapping” have not been manually reviewed. Check that a "
        "suggested module exists and fits your version before relying on it.",
        "This report is not legal advice and does not assess contract or licence terms.",
    ]
    return section(
        "method",
        "Method, assumptions & limitations",
        [
            "<ul>%s</ul>" % "".join("<li>%s</li>" % esc(item) for item in method),
            "<h3>Limitations</h3>",
            "<ul>%s</ul>" % "".join("<li>%s</li>" % esc(item) for item in limitations),
        ],
    )


def _next_steps(branding, has_estimate):
    if has_estimate:
        invitation = (
            "This report is an automated first pass. A manual audit reviews the mapping, "
            "checks the data behind each figure and turns the estimate into a fixed price."
        )
    else:
        invitation = (
            "This report is an automated first pass. A manual review can check the data "
            "behind each figure."
        )
    contacts = [esc(branding["brand"])]
    website = branding.get("website") or ""
    if website.startswith(("https://", "http://")):
        contacts.append(Raw('<a href="%s">%s</a>' % (esc(website), esc(website))))
    email = branding.get("email") or ""
    if email:
        contacts.append(Raw('<a href="mailto:%s">%s</a>' % (esc(email), esc(email))))
    return section(
        "next-steps",
        "Next steps",
        [paragraph(invitation), "<p>%s</p>" % join(contacts, " · ")],
    )


def render_html(document, branding_mode="full", branding=None):
    """Return the whole report as a string.

    ``branding`` is ``{"brand": ..., "website": ..., "email": ...}``. Mode "full"
    adds a "Next steps" section, "minimal" a single author line, "none" nothing.
    """
    if branding_mode not in BRANDING_MODES:
        raise ValueError("branding_mode must be one of %s" % ", ".join(BRANDING_MODES))
    brand = (branding or {}).get("brand") or ""

    sections = [
        ("summary", "Summary", _summary(document)),
        (
            "applications",
            "Enterprise applications & community alternatives",
            _applications(document),
        ),
        ("technical", "Enterprise technical modules", _technical(document)),
        ("dependents", "Modules depending on Enterprise", _dependents(document)),
        ("removed-models", "Data in models removed with Enterprise", _removed_models(document)),
        ("removed-fields", "Fields removed with Enterprise", _removed_fields(document)),
        ("studio", "Studio customizations", _studio(document)),
        ("effort", "Effort estimate", _effort(document)),
        ("method", "Method, assumptions & limitations", _method(document)),
    ]
    if branding_mode == "full" and brand:
        has_estimate = document["effort"]["applicable"]
        sections.append(("next-steps", "Next steps", _next_steps(branding, has_estimate)))

    toc = "".join(
        '<li><a href="#%s">%s</a></li>' % (anchor, esc(title)) for anchor, title, _body in sections
    )
    author = ""
    if branding_mode == "minimal" and brand:
        author = paragraph("Author: %s" % brand, "meta small")
    footer = "Generated locally by %s %s. No data left this machine." % (
        document["tool_name"],
        document["tool_version"],
    )
    return "".join(
        [
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n',
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
            # Belt and braces: the browser itself refuses any external resource.
            '<meta http-equiv="Content-Security-Policy" ',
            "content=\"default-src 'none'; style-src 'unsafe-inline'\">\n",
            "<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n<main>\n"
            % (esc(document["title"]), CSS),
            "<header><h1>%s</h1>" % esc(document["title"]),
            paragraph("Generated %s" % document["generated_at"], "meta"),
            author,
            "</header>\n",
            '<nav class="toc" aria-label="Contents"><strong>Contents</strong><ol>%s</ol></nav>\n'
            % toc,
            "\n".join(body for _anchor, _title, body in sections),
            "\n<footer>%s</footer>\n</main>\n</body>\n</html>\n" % esc(footer),
        ]
    )
