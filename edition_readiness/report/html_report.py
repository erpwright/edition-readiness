"""Renders a report document (see document.py) as one self-contained HTML file.

Reading order: a header, "At a glance" (one printed page), charts, the main findings,
then a technical appendix with everything behind the figures. Every value goes
through html.escape (see markup.py); the page holds no script and loads nothing.
"""

from .charts import effort_chart, origin_chart, records_chart
from .figures import (
    count_noun,
    count_text,
    hours,
    hours_range,
    number,
    readable_time,
    size_text,
)
from .markup import (
    Raw,
    badge,
    bullet_list,
    code,
    esc,
    join,
    name_cell,
    paragraph,
    section,
    subsection,
    table,
)
from .style import CSS
from .upgrade_report import GLOSSARY as UPGRADE_GLOSSARY
from .upgrade_report import LIMITATIONS as UPGRADE_LIMITATIONS
from .upgrade_report import METHOD as UPGRADE_METHOD
from .upgrade_report import upgrade_details, upgrade_glance, upgrade_section
from .verdict import verdict_html

BRANDING_MODES = ("full", "minimal", "none")

_EDITIONS = {
    "enterprise": "Enterprise",
    "community": "Community",
    "unclear": "Edition unclear",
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
# Rows of the per-application strip on the first page; the rest is summed up in a line.
_STRIP_LIMIT = 8


# -- cells -----------------------------------------------------------------------


def count_cell(count):
    if count is None:
        return Raw("—")
    if count["value"] is None:
        return esc(_PROBLEMS.get(count["problem"], "unknown"))
    if count["estimate"]:
        return Raw("≈&nbsp;%s %s" % (number(count["value"]), badge("estimate", "warn")))
    return esc(number(count["value"]))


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
        return badge("not mapped")
    return badge(mapping["coverage"], _COVERAGE.get(mapping["coverage"], "neutral"))


def migration_cell(mapping):
    if mapping is None:
        return badge("not mapped")
    value = mapping["data_migration"]
    return badge(value, _MIGRATION.get(value, "neutral"))


def gaps_cell(mapping):
    if mapping is None:
        return Raw("—")
    return esc(mapping["gaps"] or "—")


def _application_rank(application):
    """Applications with data first, biggest first; then the unchecked, then the rest."""
    data = application["data"]
    if application["has_data"]:
        rank = 0
    elif data["unverified"]:
        rank = 1
    else:
        rank = 2
    volume = data["user_records"] + data["attachments"] + data["messages"]
    return (rank, -volume, application["title"] or application["module"])


def _status_badge(application):
    if application["has_data"]:
        return badge("has data", "warn")
    if application["data"]["unverified"]:
        return badge("not verified", "bad")
    if application["has_stored_data"]:
        return badge("only default data")
    return badge("no data found")


def data_lines(data):
    """What an application holds, one short line each. User records first, then the total."""
    lines = []
    if data["models_with_data"]:
        line = "%s in %s" % (
            count_noun_text(data["user_records"], "user record", data),
            count_noun(data["models_with_data"], "model"),
        )
        if data["user_records_unknown"]:
            line += " (some counts unknown)"
        if data["records"] != data["user_records"]:
            line += "; %s in all" % number(data["records"])
        lines.append(line)
    elif data["models_with_stored_data"]:
        lines.append(
            "no user records; %s installed by modules" % count_noun(data["records"], "record")
        )
    if data["attachments"]:
        lines.append(count_noun(data["attachments"], "attachment"))
    if data["messages"]:
        lines.append(count_noun(data["messages"], "message"))
    if data["removed_fields_with_data"]:
        lines.append(
            "%s with values set" % count_noun(data["removed_fields_with_data"], "removed field")
        )
    default_only = data["removed_fields_with_stored_data"] - data["removed_fields_with_data"]
    if default_only > 0:
        lines.append("%s holding only default values" % count_noun(default_only, "removed field"))
    return lines


def count_noun_text(value, noun, data):
    """ "455 user records", with "≈" or "+" when the figure is an estimate or incomplete."""
    text = count_text(value, data["user_records_estimated"], data["user_records_unknown"])
    return "%s %s" % (text, noun if value == 1 else noun + "s")


def data_cell(application):
    lines = data_lines(application["data"])
    parts = [_status_badge(application)]
    if lines:
        parts.append(bullet_list(lines))
    return join(parts, "")


def _app_ref(titles, module):
    """A module shown by its function name, with the technical name small beside it."""
    title = titles.get(module)
    if title and title != module:
        return Raw('<span class="name">%s</span> %s' % (esc(title), code(module)))
    return code(module)


def _titles(document):
    titles = {}
    for key in ("enterprise_applications", "enterprise_technical_modules", "dependent_modules"):
        for module in document[key]:
            titles[module["module"]] = module["title"]
    return titles


# -- header and At a glance -------------------------------------------------------


def _header(document, branding_mode, branding):
    overview = document["overview"]
    brand = (branding or {}).get("brand") or ""
    series = overview["series"]
    parts = ['<header class="report-head">']
    if branding_mode == "full" and brand:
        parts.append('<p class="brand">%s</p>' % esc(brand))
    parts.append("<h1>%s</h1>" % esc(document["title"]))
    parts.append(paragraph("Generated %s" % readable_time(document["generated_at"]), "meta"))
    if branding_mode == "minimal" and brand:
        parts.append(paragraph("Author: %s" % brand, "meta small"))
    parts.append(
        '<p class="chips"><span class="chip">%s</span><span class="chip edition-%s">%s</span></p>'
        % (
            esc("Odoo %s" % series if series else "Version not recognised"),
            esc(overview["edition"]),
            esc(_EDITIONS.get(overview["edition"], overview["edition"])),
        )
    )
    return Raw("".join(str(p) for p in parts))


def _card(label, value, sub):
    return (
        '<div class="card"><div class="label">%s</div><div class="value">%s</div>'
        '<div class="sub">%s</div></div>' % (esc(label), esc(value), esc(sub))
    )


def _estimated(value, estimates, incomplete):
    text = number(value)
    if estimates:
        text = "≈ " + text
    if incomplete:
        text += " +"
    return text


def _cards(document):
    overview, summary = document["overview"], document["summary"]
    if overview["edition"] == "community":
        by_category = overview["modules_by_category"]
        other = by_category.get("third_party_proprietary", 0) + by_category.get(
            "custom_or_other", 0
        )
        risky = summary["studio_high_risk_items"]
        cards = [
            _card("Enterprise modules", number(summary["enterprise_modules"]), "none to remove"),
            _card(
                "Installed modules",
                number(overview["installed_modules"]),
                "%s Odoo Community · %s OCA · %s other"
                % (
                    number(by_category.get("odoo_community", 0)),
                    number(by_category.get("oca", 0)),
                    number(other),
                ),
            ),
            _card(
                "Studio and manual customizations",
                number(summary["studio_items"]),
                "%s flagged high risk" % (number(risky) if risky else "none"),
            ),
            _card("Indicative effort", "Not applicable", "no Enterprise module installed"),
        ]
        return Raw('<div class="cards">%s</div>' % "".join(cards))

    with_data = str(summary["enterprise_applications_with_data"])
    if summary["enterprise_applications_unverified"]:
        with_data += "+"
    applications = Raw(
        '%s<span class="of"> of %s</span>'
        % (esc(with_data), number(summary["enterprise_applications"]))
    )
    in_all = _estimated(
        summary["records_in_removed_models"],
        summary["records_include_estimates"],
        summary["records_incomplete"],
    )
    records = _estimated(
        summary["user_records_in_removed_models"],
        summary["user_records_include_estimates"],
        summary["user_records_incomplete"],
    )
    items, risky = summary["studio_items"], summary["studio_high_risk_items"]
    if summary["effort_low_h"] is None:
        effort = "Not applicable"
    else:
        effort = hours_range(summary["effort_low_h"], summary["effort_high_h"])
    cards = [
        _card("Applications with data", applications, "Enterprise applications to move"),
        _card(
            "Records to migrate",
            records,
            "user records (%s counting those installed by modules)" % in_all,
        ),
        _card(
            "High-risk customizations",
            number(risky),
            "of %s" % count_noun(items, "Studio or manual customization")
            if items
            else "no Studio or manual customization found",
        ),
        _card("Indicative effort", effort, "an indication, not a quote"),
    ]
    return Raw('<div class="cards">%s</div>' % "".join(cards))


def _volume_cell(application, maximum):
    data = application["data"]
    if application["has_data"]:
        records = data["user_records"]
        extras = [
            count_noun(data[key], noun)
            for key, noun in (("attachments", "attachment"), ("messages", "message"))
            if data[key]
        ]
        if not records and data["removed_fields_with_data"]:
            extras.append(
                "%s with values set" % count_noun(data["removed_fields_with_data"], "removed field")
            )
        bar = head = detail = ""
        if records:
            width = max(3, int(round(100.0 * records / maximum))) if maximum else 0
            bar = '<div class="bar"><span style="width:%d%%"></span></div>' % width
            head = "<strong>%s</strong>" % esc(count_noun_text(records, "user record", data))
        if extras:
            detail = '<div class="%s">%s</div>' % (
                "muted small" if records else "small",
                esc(" · ".join(extras)),
            )
        return Raw('<div class="volume">%s%s%s</div>' % (bar, head, detail))
    if data["unverified"]:
        return badge("not verified", "bad")
    if application["has_stored_data"]:
        return Raw('<span class="muted">only default data</span>')
    return Raw('<span class="muted">no data found</span>')


def _strip(document):
    applications = sorted(document["enterprise_applications"], key=_application_rank)
    if not applications:
        return Raw("")
    shown, rest = applications[:_STRIP_LIMIT], applications[_STRIP_LIMIT:]
    maximum = max(a["data"]["user_records"] for a in shown)
    rows = [
        [
            name_cell(a["title"], a["module"]),
            _volume_cell(a, maximum),
            coverage_cell(a["mapping"]),
            migration_cell(a["mapping"]),
        ]
        for a in shown
    ]
    parts = [
        table(
            ["Application", "Data to move", "Coverage", "Data migration"], rows, css_class="strip"
        )
    ]
    if rest:
        with_data = sum(1 for a in rest if a["has_data"])
        line = "And %s more" % count_noun(len(rest), "Enterprise application")
        if with_data:
            line = "And %d more, %d of them with data" % (len(rest), with_data)
        parts.append(
            paragraph(line + ": the full list is under “Enterprise applications”.", "muted small")
        )
    parts.append(_key())
    return Raw("".join(str(p) for p in parts))


def _key():
    return Raw(
        '<div class="key">'
        "<p><strong>Coverage</strong>: how much of the Enterprise application a Community or "
        "OCA option replaces. %s the options cover its functions; %s part of it is covered, "
        "see the known gaps; %s no option was identified.</p>"
        "<p><strong>Data migration</strong>: how much stored data must be moved or rebuilt. "
        "%s nothing to move; %s little data, or data that maps directly; %s a lot of data, or "
        "data that must be reshaped and checked.</p></div>"
        % (
            badge("full", "good"),
            badge("partial", "warn"),
            badge("none", "bad"),
            badge("none", "good"),
            badge("light", "warn"),
            badge("heavy", "bad"),
        )
    )


def _draft_banner(document):
    mappings = [
        item["mapping"]
        for key in ("enterprise_applications", "enterprise_technical_modules")
        for item in document[key]
        if item["mapping"] is not None
    ]
    if not any(not mapping["reviewed"] for mapping in mappings):
        return Raw("")
    return Raw(
        '<div class="notice"><p><strong>Draft mapping.</strong> The Community and OCA options, '
        "the coverage and data-migration ratings and the known gaps in this report come from a "
        "table that has not been reviewed by hand. Check that a suggested module exists and fits "
        "your version before relying on it.</p></div>"
    )


def _scan_notes(document):
    summary = document["summary"]
    parts = []
    if document["warnings"]:
        title = "Notes on this scan"
        if summary["incomplete"]:
            title += " — some figures are incomplete"
        parts.append(
            '<div class="notice"><strong>%s</strong><ul>%s</ul></div>'
            % (esc(title), "".join("<li>%s</li>" % esc(w) for w in document["warnings"]))
        )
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
    return Raw("".join(str(p) for p in parts))


def _glance(document):
    summary = document["summary"]
    parts = [verdict_html(document), _scan_notes(document), _cards(document)]
    parts.append(upgrade_glance(document))
    if document["overview"]["edition"] == "community":
        parts.append(
            Raw(
                '<p class="empty-note">Nothing to report on Enterprise applications, technical '
                "and dependent modules, removed models or fields, or effort: no Enterprise module "
                "is installed.</p>"
            )
        )
    elif summary["enterprise_applications"]:
        parts += [_strip(document), _draft_banner(document)]
    return section("summary", "At a glance", parts)


# -- charts ------------------------------------------------------------------------


def _charts(document):
    parts = [
        records_chart(document["enterprise_applications"]),
        origin_chart(document["overview"]),
    ]
    parts = [p for p in parts if p]
    if not parts:
        return None
    return section("charts", "Charts", parts)


# -- main findings -----------------------------------------------------------------


def _applications(document):
    applications = sorted(document["enterprise_applications"], key=_application_rank)
    if not applications:
        return None
    rows = [
        [
            name_cell(a["title"], a["module"]),
            data_cell(a),
            alternatives_cell(a["mapping"], a["mapping_note"]),
            coverage_cell(a["mapping"]),
            migration_cell(a["mapping"]),
            gaps_cell(a["mapping"]),
        ]
        for a in applications
    ]
    parts = [
        paragraph(
            "These are the Enterprise applications installed in this database, with what each "
            "holds and the Community or OCA options that could replace it. Technical and bridge "
            "modules are not counted here; they are listed in the appendix."
        ),
        paragraph(
            "Records are counted two ways. User records are those that no module installed: "
            "your data, and the figure used on the first page and in the estimate. All records "
            "also include what modules install by default, such as stages or teams."
        ),
        table(
            [
                "Application",
                "Data",
                "Community / OCA options",
                "Coverage",
                "Data migration",
                "Known gaps",
            ],
            rows,
        ),
    ]
    return section("applications", "Enterprise applications and Community options", parts)


def _risk_cell(item):
    return esc(item["risk_reason"] or "—")


def _risks(document):
    titles = _titles(document)
    dependents = document["dependent_modules"]
    studio = document["studio"]
    risky = [("Field", f) for f in studio["fields"] if f["high_risk"]]
    risky += [("View", v) for v in studio["views"] if v["high_risk"]]
    if not dependents and not risky:
        return None
    parts = [
        paragraph(
            "These are the parts of the database that stop working, or need rework, once the "
            "Enterprise modules are removed."
        )
    ]
    if dependents:
        parts.append(Raw("<h3>Modules that depend on Enterprise</h3>"))
        parts.append(
            paragraph(
                "Not Enterprise themselves, but they cannot stay installed unchanged. A direct "
                "dependency names an Enterprise module in the manifest; an indirect one reaches it "
                "through another module.",
                "muted",
            )
        )
        parts.append(
            table(
                ["Module", "Origin", "Dependency", "Path to Enterprise"],
                [
                    [
                        name_cell(d["title"], d["module"]),
                        _CATEGORIES.get(d["category"], d["category"]),
                        "direct" if d["direct"] else "indirect",
                        join([_app_ref(titles, m) for m in d["chain"]], " → "),
                    ]
                    for d in dependents
                ],
            )
        )
    if risky:
        parts.append(Raw("<h3>High-risk Studio and manual customizations</h3>"))
        rows = []
        for kind, item in sorted(risky, key=lambda r: (r[0], r[1]["model"])):
            name = item["field"] if kind == "Field" else item["view"]
            rows.append(
                [
                    kind,
                    code(name) if kind == "Field" else esc(name),
                    code(item["model"]),
                    _risk_cell(item),
                ]
            )
        parts.append(table(["Kind", "Item", "Model", "Why it is at risk"], rows))
        parts.append(
            paragraph("Every Studio and manual item is listed in the appendix.", "muted small")
        )
    return section("risks", "Customizations at risk", parts)


def _effort_item(line, titles):
    item = line["item"]
    for prefix in ("Application: ", "Module depending on Enterprise: "):
        if item.startswith(prefix):
            module = item[len(prefix) :]
            if module in titles:
                return join([prefix[:-1], _app_ref(titles, module)])
    return item


def _effort(document):
    estimate = document["effort"]
    if not estimate["applicable"]:
        return None
    titles = _titles(document)
    rows = [
        [
            _effort_item(line, titles),
            line["basis"],
            hours(line["low_h"]),
            hours(line["high_h"]),
        ]
        for line in estimate["lines"]
    ]
    parts = [
        paragraph(estimate["disclaimer"], "disclaimer"),
        effort_chart(estimate),
        table(
            ["Line", "Basis", "Low (h)", "High (h)"],
            rows,
            (2, 3),
            total=["Total", "", hours(estimate["total_low_h"]), hours(estimate["total_high_h"])],
        ),
        paragraph(
            "Hours are rounded to whole hours here; the JSON file keeps the exact figures. "
            "Rounded lines may not add up to the rounded total.",
            "muted small",
        ),
    ]
    return section("effort", "Effort estimate", parts)


# -- appendix ----------------------------------------------------------------------


def _scan_details(document):
    overview, summary = document["overview"], document["summary"]
    official = document["ce_module_list"]
    reclassified = document["reclassified_modules"]
    licensed = "yes" if overview["enterprise_license_installed"] else "no"
    if reclassified and not summary["enterprise_modules"]:
        licensed = "yes, only in modules treated as Community (listed below)"
    with_data = str(summary["enterprise_applications_with_data"])
    if summary["enterprise_applications_unverified"]:
        with_data += " +"
    if official["available"]:
        source = "%s, %s modules" % (official["series"], number(official["listed_modules"]))
        if official["commit"]:
            source += ", commit %s" % official["commit"][:10]
        if official["fetched"]:
            source += ", taken on %s" % official["fetched"]
    else:
        source = "none for this version"
    rows = [
        ["Version", overview["series"] or "not recognised"],
        ["Base module version", code(overview["base_version"])],
        ["Edition", _EDITIONS.get(overview["edition"], overview["edition"])],
        ["Enterprise-licensed (OEEL-1) modules installed", licensed],
        ["web_enterprise installed", "yes" if overview["web_enterprise_installed"] else "no"],
        ["Installed modules", number(overview["installed_modules"])],
        ["List of official Community modules", source],
    ]
    for category, label in _CATEGORIES.items():
        rows.append(["— " + label, number(overview["modules_by_category"].get(category, 0))])
    rows += [
        ["Enterprise applications", number(summary["enterprise_applications"])],
        ["Enterprise applications with data (user records or values set)", with_data],
        [
            "Enterprise applications with any stored data (any record, any value that is not NULL)",
            number(summary["enterprise_applications_with_stored_data"]),
        ],
        ["Enterprise modules", number(summary["enterprise_modules"])],
        [
            "Enterprise modules that are not applications",
            number(summary["enterprise_technical_modules"]),
        ],
        ["Modules depending on Enterprise", number(summary["dependent_modules"])],
        ["Models that would be removed (with a table)", number(summary["removed_models"])],
        [
            "Records in those models: user records",
            _estimated(
                summary["user_records_in_removed_models"],
                summary["user_records_include_estimates"],
                summary["user_records_incomplete"],
            ),
        ],
        [
            "Records in those models: all records, including those installed by modules",
            _estimated(
                summary["records_in_removed_models"],
                summary["records_include_estimates"],
                summary["records_incomplete"],
            ),
        ],
        [
            "Fields removed from remaining models (all / with values set / not NULL)",
            "%d / %d / %d"
            % (
                summary["removed_fields"],
                summary["removed_fields_with_data"],
                summary["removed_fields_with_stored_data"],
            ),
        ],
        ["Studio and manual customizations", number(summary["studio_items"])],
        ["Customizations flagged high risk", number(summary["studio_high_risk_items"])],
    ]
    parts = [table(["Detail", "Value"], rows)]
    if official["recognised_by_name"]:
        parts.append(
            paragraph(
                "Recognised as Odoo Community by name, although their author is not Odoo S.A.: "
                + ", ".join(official["recognised_by_name"])
                + ".",
                "muted small",
            )
        )
    return parts


def _technical(document):
    modules = document["enterprise_technical_modules"]
    if not modules:
        return None
    titles = _titles(document)
    rows = []
    for module in modules:
        related = [_app_ref(titles, a) for a in module["related_applications"]]
        data = module["data"]
        rows.append(
            [
                name_cell(module["title"], module["module"]),
                join(related, "<br>") if related else Raw("none"),
                bullet_list(data_lines(data), "none"),
                alternatives_cell(module["mapping"]),
                gaps_cell(module["mapping"]),
            ]
        )
    return [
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


def _model_rows(models):
    return [
        [
            name_cell(m["label"], m["model"]),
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
    models = document["removed_models"]
    without = document["models_without_table"]
    if not models and not without:
        return None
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
    only = [m for m in models if m["enterprise_only"]]
    shared = [m for m in models if not m["enterprise_only"]]
    parts = [
        paragraph(
            "Models that exist only because of Enterprise modules and modules depending on them. "
            "User records are those that no module installed; all records also include "
            "defaults such as stages or teams."
        )
    ]
    if only:
        parts.append(Raw("<h4>Declared by Enterprise modules only</h4>"))
        parts.append(table(headers, _model_rows(only), numeric))
    if shared:
        parts.append(
            Raw("<h4>Also declared by non-Enterprise modules that depend on Enterprise</h4>")
        )
        parts.append(table(headers, _model_rows(shared), numeric))
    if without:
        parts.append(Raw("<h4>Removed models without a table (records not counted)</h4>"))
        parts.append(
            paragraph(
                "Abstract models and SQL views store nothing. A model with a custom table name "
                "also appears here, so check any entry that has attachments or messages.",
                "muted small",
            )
        )
        parts.append(
            table(
                ["Model", "Defined by", "Reason", "Attachments", "Chatter messages"],
                [
                    [
                        code(m["model"]),
                        code(m["defined_by"]),
                        _TABLE_STATUS.get(m["table_status"], m["table_status"]),
                        count_cell(m["attachments"]),
                        count_cell(m["messages"]),
                    ]
                    for m in without
                ],
                (3, 4),
            )
        )
    return parts


def _removed_fields(document):
    fields = document["removed_fields"]
    if not fields:
        return None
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
        ),
    ]
    if empty:
        names = join([code("%s.%s" % (f["model"], f["field"])) for f in empty], ", ")
        parts.append(
            Raw(
                '<p class="small"><strong>%s</strong> %s</p>'
                % (esc("%s with no value:" % count_noun(len(empty), "removed field")), names)
            )
        )
    return parts


def _studio(document):
    studio = document["studio"]
    if not studio["total_items"]:
        return None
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
        parts.append(Raw("<h4>Custom models</h4>"))
        parts.append(
            table(
                ["Model", "Origin"],
                [[name_cell(m["label"], m["model"]), m["origin"]] for m in studio["models"]],
            )
        )
    if studio["fields"]:
        fields = sorted(
            studio["fields"], key=lambda f: (not f["high_risk"], f["model"], f["field"])
        )
        parts.append(Raw("<h4>Custom fields</h4>"))
        parts.append(
            table(
                ["Model", "Field", "Type", "Origin", "Risk"],
                [
                    [
                        code(f["model"]),
                        code(f["field"]),
                        f["type"],
                        f["origin"],
                        _risk_badge(f),
                    ]
                    for f in fields
                ],
            )
        )
    if studio["views"]:
        views = sorted(studio["views"], key=lambda v: (not v["high_risk"], v["model"], v["view"]))
        parts.append(Raw("<h4>Studio views</h4>"))
        parts.append(
            table(
                ["View", "Model", "Type", "Inherits", "Risk"],
                [
                    [
                        v["view"],
                        code(v["model"]),
                        v["view_type"],
                        code(v["inherits"]) if v["inherits"] else Raw("—"),
                        _risk_badge(v),
                    ]
                    for v in views
                ],
            )
        )
    if studio["other_records"]:
        parts.append(Raw("<h4>Other Studio records (counted only)</h4>"))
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
    return parts


def _risk_badge(item):
    if not item["high_risk"]:
        return Raw("—")
    return join([badge("high risk", "bad"), esc(item["risk_reason"])])


def _reclassified(document):
    modules = document["reclassified_modules"]
    if not modules:
        return None
    return [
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
                [name_cell(m["title"], m["module"]), m["reason"], m["evidence"], m["checked"]]
                for m in modules
            ],
            (3,),  # keeps the date on one line
        ),
    ]


def _method(document):
    method = [
        "The scan reads the database catalog (installed modules, dependencies, models, fields, "
        "external identifiers and view inheritance) and counts rows. It does not retrieve "
        "record content, file names or message text, and it only runs SELECT statements.",
        "Enterprise modules are installed modules licensed OEEL-1. The exception is a listed "
        "Community module that declares this licence: its name and version must be on the "
        "list and Odoo S.A. must be its author. Such modules are named in this appendix.",
        "A module of the official Community source, named in the list given in the scan "
        "details, is Odoo Community whatever its manifest says about the author; the author "
        "test (Odoo S.A.) only applies to the others. Without a list for the version, only the "
        "author is used.",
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
    upgrade_ran = upgrade_details(document) is not None
    if upgrade_ran:
        method += UPGRADE_METHOD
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
        "Options marked as a draft mapping have not been manually reviewed. Check that a "
        "suggested module exists and fits your version before relying on it.",
        "This report is not legal advice and does not assess contract or licence terms.",
    ]
    if upgrade_ran:
        limitations[-1:-1] = UPGRADE_LIMITATIONS
    return [
        Raw("<ul>%s</ul>" % "".join("<li>%s</li>" % esc(item) for item in method)),
        Raw("<h4>Limitations</h4>"),
        Raw("<ul>%s</ul>" % "".join("<li>%s</li>" % esc(item) for item in limitations)),
    ]


_GLOSSARY = (
    (
        "Enterprise and Community",
        "Odoo is published in two editions. Community is the open-source one. Enterprise adds "
        "applications and modules under Odoo's own licence, OEEL-1.",
    ),
    (
        "OEEL-1",
        "The licence that Enterprise modules declare in their manifest. The report treats an "
        "installed module that declares it as Enterprise, apart from the listed exceptions. It "
        "says nothing about what the licence allows.",
    ),
    (
        "OCA",
        "The Odoo Community Association. It maintains open-source modules for Community, many of "
        "which cover functions that Enterprise offers.",
    ),
    (
        "Studio",
        "Enterprise's customization tool (the web_studio module). Its fields, views, actions and "
        "menus are stored in the database. Models and fields made by hand are counted with them.",
    ),
    (
        "Enterprise application",
        "An installed Enterprise module that Odoo flags as an application: one that appears as a "
        "main menu entry. Technical and bridge modules are not applications.",
    ),
    (
        "Application with data",
        "An Enterprise application with at least one user record, attachment or message in a "
        "model that would be removed, or a value that is set in a field that would be removed. "
        "Records that modules install by default do not count.",
    ),
    (
        "User records and all records",
        "User records are those that no module installed: the data people entered or imported. "
        "All records also include what modules install by default, such as stages or teams.",
    ),
    (
        "Coverage",
        "How much of an Enterprise application a Community or OCA option replaces: full, "
        "partial or none.",
    ),
    (
        "Data migration",
        "How much stored data has to be moved or rebuilt: none, light or heavy.",
    ),
    (
        "Indicative effort",
        "A range of hours built from fixed weights and the figures above. It shows where the "
        "work is, not what it costs.",
    ),
)


def _glossary(document):
    entries = _GLOSSARY
    if upgrade_details(document) is not None:
        entries = entries + UPGRADE_GLOSSARY
    return [
        Raw(
            '<dl class="glossary">%s</dl>'
            % "".join("<dt>%s</dt><dd>%s</dd>" % (esc(term), esc(text)) for term, text in entries)
        )
    ]


def _appendix(document):
    blocks = [
        ("scan-details", "Scan details", _scan_details(document)),
        ("technical", "Enterprise technical modules", _technical(document)),
        ("removed-models", "Data in models removed with Enterprise", _removed_models(document)),
        ("removed-fields", "Fields removed with Enterprise", _removed_fields(document)),
        ("studio", "Studio and manual customizations", _studio(document)),
        ("oeel", "OEEL-1 modules treated as Community", _reclassified(document)),
        ("upgrade-data", "Upgrade data", upgrade_details(document)),
        ("method", "Method, assumptions and limitations", _method(document)),
        ("glossary", "Glossary", _glossary(document)),
    ]
    blocks = [block for block in blocks if block[2]]
    index = "".join('<li><a href="#%s">%s</a></li>' % (a, esc(t)) for a, t, _body in blocks)
    parts = [
        paragraph(
            "Reference material behind the figures above, for a manual review. Nothing here "
            "contains record content: only names of modules, models and fields, and counts."
        ),
        Raw('<ol class="appendix-index">%s</ol>' % index),
    ]
    parts += [subsection(anchor, title, body) for anchor, title, body in blocks]
    return section("appendix", "Technical appendix", parts)


# -- next steps (branding "full") ---------------------------------------------------


def _next_steps(branding, has_estimate):
    # Keep it neutral and in step with what the website says about the audit: a paid
    # service that works from this report file, not from the database. No price, no offer.
    steps = [
        "reviews the mapping: each Community or OCA option is checked against your version "
        "and the way you use the application;",
        "goes through the modules, the data and the customizations that this report lists;",
    ]
    comparison = (
        "compares renewing, upgrading and moving to Community, with the cost over three years"
    )
    if has_estimate:
        steps.append(comparison + ";")
        steps.append("turns the indicative effort into a fixed price.")
    else:
        steps.append(comparison + ".")
    parts = [
        paragraph(
            "This report is an automated first pass. The Exit & Upgrade Audit, a paid service, "
            "goes further. It works from this report file, not from your database. It:"
        ),
        Raw('<ul class="steps">%s</ul>' % "".join("<li>%s</li>" % esc(s) for s in steps)),
    ]
    contacts = [esc(branding["brand"])]
    website = branding.get("website") or ""
    if website.startswith(("https://", "http://")):
        contacts.append(Raw('<a href="%s">%s</a>' % (esc(website), esc(website))))
    email = branding.get("email") or ""
    if email:
        contacts.append(Raw('<a href="mailto:%s">%s</a>' % (esc(email), esc(email))))
    parts.append(Raw('<p class="contact">%s</p>' % join(contacts, " · ")))
    return section("next-steps", "Next steps", parts)


# -- the page ------------------------------------------------------------------------


def render_html(document, branding_mode="full", branding=None):
    """Return the whole report as a string.

    ``branding`` is ``{"brand": ..., "website": ..., "email": ...}``. Mode "full"
    adds a brand line and a "Next steps" section, "minimal" a single author line,
    "none" nothing.
    """
    if branding_mode not in BRANDING_MODES:
        raise ValueError("branding_mode must be one of %s" % ", ".join(BRANDING_MODES))
    brand = (branding or {}).get("brand") or ""

    candidates = [
        ("summary", "At a glance", _glance(document)),
        ("charts", "Charts", _charts(document)),
        ("applications", "Enterprise applications and Community options", _applications(document)),
        ("risks", "Customizations at risk", _risks(document)),
        ("effort", "Effort estimate", _effort(document)),
        ("upgrade", "Upgrade readiness", upgrade_section(document)),
        ("appendix", "Technical appendix", _appendix(document)),
    ]
    if branding_mode == "full" and brand:
        has_estimate = document["effort"]["applicable"]
        candidates.append(("next-steps", "Next steps", _next_steps(branding, has_estimate)))
    sections = [item for item in candidates if item[2]]

    toc = "".join(
        '<li><a href="#%s">%s</a></li>' % (anchor, esc(title)) for anchor, title, _body in sections
    )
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
            str(_header(document, branding_mode, branding)),
            '<nav class="toc" aria-label="Contents"><ul>%s</ul></nav>\n</header>\n' % toc,
            "\n".join(str(body) for _anchor, _title, body in sections),
            "\n<footer>%s</footer>\n</main>\n</body>\n</html>\n" % esc(footer),
        ]
    )
