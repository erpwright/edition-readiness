"""The upgrade readiness part of the HTML report.

Reads ``document["upgrade"]`` (see core/upgrade.py). Every value goes through the helpers
of markup.py, which escape it.
"""

from .figures import count_noun, hours, hours_range, number
from .markup import (
    Raw,
    badge,
    code,
    esc,
    join,
    name_cell,
    paragraph,
    section,
    strong,
    table,
    text,
)

SECTION = "upgrade"
DETAILS = "upgrade-data"

_ORIGINS = {
    "enterprise": "Enterprise",
    "odoo_community": "Odoo Community",
    "oca": "OCA",
    "third_party_proprietary": "Third party, proprietary",
    "custom_or_other": "Custom or other third party",
}

# (group, label, tone, what it means). "{S}" and "{T}" stand for the two versions.
_GROUPS = (
    (
        "core",
        "Core Community",
        "good",
        "An official Community module on {T}, under the same name. Nothing to port.",
    ),
    (
        "renamed",
        "Renamed",
        "good",
        "OpenUpgrade records a new name. Its data follows the new name; check what refers to "
        "the old one.",
    ),
    (
        "merged",
        "Merged",
        "warn",
        "OpenUpgrade records that it was merged into another module: its function now lives "
        "there, and its data has to be merged too.",
    ),
    (
        "removed",
        "Dropped from core",
        "bad",
        "Official on {S}, not on {T}, and not renamed or merged. Its function has to come "
        "from elsewhere.",
    ),
    (
        "oca_available",
        "On OCA",
        "warn",
        "A module of that name is on an OCA branch for {T}. Install it there, and check that it "
        "is the same one.",
    ),
    (
        "oca_missing",
        "OCA, not on {T}",
        "bad",
        "An OCA module that is not on the OCA branch for {T} (yet). It has to be ported, or "
        "replaced.",
    ),
    (
        "port",
        "To port",
        "bad",
        "Found in neither core nor OCA: custom or third-party. It has to be ported, or a "
        "version for {T} obtained from its publisher.",
    ),
    (
        "enterprise",
        "Enterprise",
        "neutral",
        "Not sorted here: see the Enterprise sections of this report.",
    ),
)
_ATTENTION = ("port", "oca_missing", "removed", "renamed", "merged", "oca_available")
_ATTENTION_WORDS = (
    ("port", "to port"),
    ("oca_missing", "OCA modules not on the target branch"),
    ("removed", "dropped from the core"),
    ("renamed", "renamed"),
    ("merged", "merged"),
    ("oca_available", "on OCA"),
)
_ATTENTION_TITLES = {
    "port": "Custom and third-party modules to port",
    "oca_missing": "OCA modules that are not on the target branch",
    "removed": "Modules dropped from the core",
    "renamed": "Renamed modules",
    "merged": "Merged modules",
    "oca_available": "Modules to take from OCA",
}


def _words(text, upgrade):
    return text.replace("{S}", upgrade["source"]).replace("{T}", upgrade["target"])


def _upgrade(document):
    """The upgrade block; a document made before it existed counts as "not run"."""
    return document.get("upgrade") or {"status": "not_run"}


def _ready(document):
    upgrade = _upgrade(document)
    return upgrade if upgrade["status"] == "ready" else None


def _group_row(group, upgrade):
    for key, label, tone, meaning in _GROUPS:
        if key == group:
            return _words(label, upgrade), tone, _words(meaning, upgrade)
    raise KeyError(group)


# -- the line on the first page ---------------------------------------------------


def upgrade_glance(document):
    """One line for "At a glance"; empty when the part was not run or has nothing to say."""
    upgrade = _ready(document)
    if upgrade is None:
        return Raw("")
    summary = upgrade["summary"]
    groups = summary["by_group"]
    total = summary["classified_modules"]
    sentences = []
    if not total:
        sentences.append(text("No module other than the Enterprise ones is installed."))
    else:
        sentences.append(
            text(
                strong("%s of %s" % (number(groups["core"]), count_noun(total, "module"))),
                " %s core %s of Odoo %s as %s."
                % (
                    "is a" if total == 1 else "are",
                    "module" if total == 1 else "modules",
                    upgrade["target"],
                    "it is" if total == 1 else "they are",
                ),
            )
        )
        needing = summary["needing_attention"]
        if needing:
            pieces = [
                "%s %s" % (number(groups[key]), words)
                for key, words in _ATTENTION_WORDS
                if groups[key]
            ]
            sentences.append(text("%s need attention: %s." % (number(needing), "; ".join(pieces))))
    if summary["effort_low_h"] is not None:
        sentences.append(
            text(
                "Indicative effort for the upgrade: ",
                strong(hours_range(summary["effort_low_h"], summary["effort_high_h"])),
                ".",
            )
        )
    if summary["enterprise_modules"]:
        sentences.append(
            text(
                "The %s %s not counted here."
                % (
                    count_noun(summary["enterprise_modules"], "Enterprise module"),
                    "is" if summary["enterprise_modules"] == 1 else "are",
                )
            )
        )
    return Raw(
        '<p class="upgrade-glance">%s %s <span class="muted">Details under “Upgrade '
        "readiness”.</span></p>"
        % (strong("Upgrade to Odoo %s." % upgrade["target"]), join(sentences, " "))
    )


# -- the section -------------------------------------------------------------------


def _share_cell(count, total):
    if not count:
        return Raw('<span class="muted">0</span>')
    width = max(3, int(round(100.0 * count / total))) if total else 0
    return Raw(
        '<div class="volume"><div class="bar"><span style="width:%d%%"></span></div>'
        "<strong>%s</strong></div>" % (width, esc(number(count)))
    )


def _summary_table(upgrade):
    groups = upgrade["summary"]["by_group"]
    total = upgrade["summary"]["installed_modules"]
    rows = []
    for key, _label, _tone, _meaning in _GROUPS:
        if not groups[key]:
            continue
        label, tone, meaning = _group_row(key, upgrade)
        rows.append([badge(label, tone), _share_cell(groups[key], total), meaning])
    return table(["Group", "Modules", "What it means"], rows)


def _attention_rows(group, modules):
    rows = []
    for module in modules:
        if module["group"] != group:
            continue
        row = [name_cell(module["title"], module["module"]), _ORIGINS.get(module["origin"], "")]
        if group in ("renamed", "merged"):
            row.append(code(module["target_module"]))
        row.append(module["note"])
        rows.append(row)
    return rows


def _attention_tables(upgrade):
    parts = []
    for group in _ATTENTION:
        rows = _attention_rows(group, upgrade["modules"])
        if not rows:
            continue
        headers = ["Module", "Origin"]
        if group in ("renamed", "merged"):
            headers.append("Name on %s" % upgrade["target"])
        headers.append("What was found")
        parts.append(
            Raw(
                '<h3>%s <span class="muted">(%d)</span></h3>'
                % (esc(_ATTENTION_TITLES[group]), len(rows))
            )
        )
        parts.append(table(headers, rows))
    return parts


def _effort_table(upgrade):
    estimate = upgrade["effort"]
    if not estimate.get("applicable"):
        return [paragraph(estimate.get("note") or "", "muted small")]
    rows = [
        [line["item"], line["basis"], hours(line["low_h"]), hours(line["high_h"])]
        for line in estimate["lines"]
    ]
    parts = [
        Raw("<h3>Effort to port</h3>"),
        paragraph(estimate["disclaimer"], "disclaimer"),
        table(
            ["Line", "Basis", "Low (h)", "High (h)"],
            rows,
            (2, 3),
            total=["Total", "", hours(estimate["total_low_h"]), hours(estimate["total_high_h"])],
        ),
    ]
    if estimate["note"]:
        parts.append(paragraph(estimate["note"], "muted small"))
    parts.append(
        paragraph(
            "This estimate is separate from the one for moving to Community: the two do not add "
            "up. Hours are rounded to whole hours here; the JSON file keeps the exact figures.",
            "muted small",
        )
    )
    return parts


def upgrade_section(document):
    """The "Upgrade readiness" section, or None when the part was not run."""
    upgrade = _upgrade(document)
    if upgrade["status"] == "not_run":
        return None
    title = "Upgrade readiness"
    if upgrade["status"] != "ready":
        parts = [paragraph(note) for note in upgrade["notes"]]
        return section(SECTION, title, parts)

    steps = upgrade["steps"]
    route = "from %s to %s" % (upgrade["source"], upgrade["target"])
    if len(steps) > 1:
        route += ", through %s" % ", ".join(steps[:-1])
    summary = upgrade["summary"]
    parts = [
        paragraph(
            "How the %s installed modules of this database stand on Odoo %s, %s. Each module is "
            "looked up by name in three lists that ship with the tool: the official Community "
            "modules of both versions, the modules of the OCA repositories on the target "
            "branch, and the renames and merges that OpenUpgrade records. The lists are named, "
            "with their commit and date, in the appendix. This is a first sorting for a manual "
            "review: the same name does not prove the same function."
            % (number(summary["classified_modules"]), upgrade["target"], route)
        ),
    ]
    for note in upgrade["notes"]:
        parts.append(Raw('<div class="notice"><p>%s</p></div>' % esc(note)))
    if summary["classified_modules"]:
        parts.append(_summary_table(upgrade))
    if summary["enterprise_modules"]:
        parts.append(
            paragraph(
                "%s left out: they are covered by the Enterprise sections of this report."
                % count_noun(summary["enterprise_modules"], "Enterprise module"),
                "muted small",
            )
        )
    parts += _attention_tables(upgrade)
    if not summary["needing_attention"] and summary["classified_modules"]:
        parts.append(
            paragraph(
                "Every module that is not Enterprise is a core module of %s under the same name."
                % upgrade["target"]
            )
        )
    parts += _effort_table(upgrade)
    return section(SECTION, title, parts)


# -- the appendix ------------------------------------------------------------------


def _source_rows(upgrade):
    sources = upgrade["sources"]
    rows = []
    for item in sources["community"]["versions"]:
        rows.append(
            [
                "Official Community modules, %s" % item["version"],
                "%s modules" % number(item["modules"]),
                "branch %s, commit %s" % (item["branch"], item["commit"][:10]),
                item["fetched"],
            ]
        )
    for item in sources["oca"]["versions"]:
        rows.append(
            [
                "OCA modules, %s" % item["version"],
                "%s modules in %s repositories"
                % (number(item["modules"]), number(item["repositories"])),
                "branch %s of each repository" % item["branch"],
                item["fetched"],
            ]
        )
    for item in sources["openupgrade"]["versions"]:
        rows.append(
            [
                "OpenUpgrade, to %s" % item["version"],
                "%s renamed, %s merged" % (number(item["renamed"]), number(item["merged"])),
                "branch %s, commit %s, %s"
                % (item["branch"], item["commit"][:10], item["commit_date"][:10]),
                item["fetched"],
            ]
        )
    return rows


def upgrade_details(document):
    """Appendix parts: the lists used, and the modules that need nothing; None if not run."""
    upgrade = _ready(document)
    if upgrade is None:
        return None
    sources = upgrade["sources"]
    where = "; ".join(
        "%s: %s" % (label, sources[key]["source"])
        for key, label in (
            ("community", "Community"),
            ("oca", "OCA"),
            ("openupgrade", "OpenUpgrade"),
        )
    )
    parts = [
        paragraph(
            "The lists that the upgrade section reads. They ship with the tool, taken on the "
            "date shown; nothing is fetched when the report is made. Sources: %s." % where
        ),
        table(["List", "Content", "Taken from", "Taken on"], _source_rows(upgrade)),
    ]
    core = [m for m in upgrade["modules"] if m["group"] == "core"]
    if core:
        parts.append(Raw("<h4>Core modules on %s (%d)</h4>" % (esc(upgrade["target"]), len(core))))
        parts.append(Raw('<p class="small">%s</p>' % join([code(m["module"]) for m in core], ", ")))
        collisions = [m for m in core if m["note"]]
        if collisions:
            parts.append(
                paragraph(
                    "To check: %s. %s"
                    % (
                        ", ".join(m["module"] for m in collisions),
                        "Each is not an official module of %s but has the name of one of %s."
                        % (upgrade["source"], upgrade["target"]),
                    ),
                    "small",
                )
            )
    return parts


METHOD = (
    "Upgrade readiness looks every installed module up by name: in the official Community "
    "modules of the target version, in the renames and merges that OpenUpgrade records for each "
    "version on the way, and in the OCA repositories on the target branch. Enterprise modules "
    "are left to the Enterprise sections.",
    "A module counts as available on OCA when its manifest allows installation. This says "
    "nothing about its quality, its tests or whether it does the same as your module.",
)
LIMITATIONS = (
    "Upgrade readiness compares names only. A custom module that has the name of a core or OCA "
    "module is taken for it, and a listed module may still not work on the target version. "
    "Custom code is not read.",
    "OpenUpgrade records renames and merges; it does not say whether it migrates the data of "
    "each module. The lists are a snapshot: a branch moves on, and a recent OCA branch holds "
    "few modules.",
    "The upgrade effort uses sample weights per group of modules and a fixed part for each "
    "version. It is an indication, not a quote.",
)
GLOSSARY = (
    (
        "OpenUpgrade",
        "A community project of the OCA that maintains migration scripts for Community between "
        "major versions. The report reads from it the modules that it records as renamed or "
        "merged.",
    ),
    (
        "Renamed and merged modules",
        "A renamed module has a new technical name on the next version. A merged module was "
        "folded into a module that already existed. Its data moves with it.",
    ),
    (
        "To port",
        "To adapt a module to a later Odoo version: its code, views and data. OCA modules are "
        "ported branch by branch by their maintainers.",
    ),
)
