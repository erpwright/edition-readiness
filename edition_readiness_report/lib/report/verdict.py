"""The conclusion at the top of the report.

Built from the figures with fixed sentence templates: no model, no network. One
set of sentences for each case (Enterprise, Community, unclear).
"""

import html
import re

from .figures import count_noun, hours_range, is_are, number
from .markup import Raw, strong, text

_TAG = re.compile(r"<[^>]+>")


def _names(names, limit=4):
    """ "A, B and C" in bold; past ``limit`` names, "and N more"."""
    names = list(names)
    items = [str(strong(name)) for name in names[:limit]]
    if len(names) > limit:
        items.append("%d more" % (len(names) - limit))
    if len(items) == 1:
        return Raw(items[0])
    return Raw("%s and %s" % (", ".join(items[:-1]), items[-1]))


def _label(application):
    return application["title"] or application["module"]


def _volume(application):
    data = application["data"]
    return data["user_records"] + data["attachments"] + data["messages"]


def _version(overview):
    return "Odoo %s" % overview["series"] if overview["series"] else "Odoo"


def _applications(document):
    """What the Enterprise applications hold; empty when there are none."""
    applications = document["enterprise_applications"]
    if not applications:
        return []
    count = len(applications)
    holding = sorted(
        (a for a in applications if a["has_data"]), key=lambda a: (-_volume(a), _label(a))
    )
    unverified = [a for a in applications if not a["has_data"] and a["data"]["unverified"]]
    quiet = [a for a in applications if not a["has_data"] and not a["data"]["unverified"]]
    sentences = []
    if holding:
        sentences.append(
            text(
                strong("%d of %d" % (len(holding), count)),
                " Enterprise applications hold data that would have to be moved: ",
                _names(_label(a) for a in holding),
                ".",
            )
            if count != 1
            else text(
                "Its Enterprise application, ",
                _names(_label(a) for a in holding),
                ", holds data that would have to be moved.",
            )
        )
    else:
        sentences.append(
            text(
                "No data that would have to be moved was found in its ",
                count_noun(count, "Enterprise application"),
                ".",
            )
        )
    if quiet:
        sentences.append(
            text(
                _names(_label(a) for a in quiet),
                " %s installed but hold%s no user data."
                % (is_are(len(quiet)), "s" if len(quiet) == 1 else ""),
            )
        )
    if unverified:
        sentences.append(
            text(
                _names(_label(a) for a in unverified),
                " could not be checked, so %s not counted."
                % ("it is" if len(unverified) == 1 else "they are"),
            )
        )
    return sentences


def _modules_and_risk(document):
    summary = document["summary"]
    sentences = []
    dependents = summary["dependent_modules"]
    if dependents:
        sentences.append(
            text(
                strong(count_noun(dependents, "other module")),
                " depend%s on Enterprise and could not stay installed as %s."
                % ("s" if dependents == 1 else "", "it is" if dependents == 1 else "they are"),
            )
        )
    else:
        sentences.append(text("No other module depends on Enterprise."))
    items, risky = summary["studio_items"], summary["studio_high_risk_items"]
    if items and risky:
        sentences.append(
            text(
                "Of ",
                count_noun(items, "Studio or manual customization"),
                ", ",
                strong("%d %s flagged high risk" % (risky, is_are(risky))),
                ".",
            )
        )
    elif items:
        sentences.append(
            text(
                "None of ",
                count_noun(items, "Studio or manual customization"),
                " is flagged high risk.",
            )
        )
    return sentences


def _effort(document):
    summary = document["summary"]
    if summary["effort_low_h"] is None:
        return []
    return [
        text(
            "Rough size of the work: ",
            strong(hours_range(summary["effort_low_h"], summary["effort_high_h"])),
            ", an indicative figure that a manual review must confirm.",
        )
    ]


def _enterprise(document):
    overview = document["overview"]
    return (
        [
            text(
                "This is an ",
                _version(overview),
                " ",
                strong("Enterprise"),
                " database.",
            )
        ]
        + _applications(document)
        + _modules_and_risk(document)
        + _effort(document)
    )


def _community(document):
    overview, summary = document["overview"], document["summary"]
    sentences = [
        text(
            "This is an ",
            _version(overview),
            " ",
            strong("Community"),
            " database: no Enterprise module is installed. There is no Enterprise data to "
            "move and no effort to estimate.",
        )
    ]
    reclassified = document["reclassified_modules"]
    if reclassified:
        many = len(reclassified) != 1
        sentences.append(
            text(
                _names(m["module"] for m in reclassified),
                " declare%s the Enterprise licence OEEL-1 but %s part of the official "
                "Community source, so %s counted as Community."
                % (
                    "" if many else "s",
                    "are" if many else "is",
                    "they are" if many else "it is",
                ),
            )
        )
    by_category = overview["modules_by_category"]
    installed = overview["installed_modules"]
    oca = by_category.get("oca", 0)
    other = by_category.get("third_party_proprietary", 0) + by_category.get("custom_or_other", 0)
    if oca or other:
        pieces = []
        if oca:
            pieces.append("%s from OCA" % number(oca))
        if other:
            pieces.append("%s custom or third-party" % number(other))
        sentences.append(
            text("Of its %s installed modules, %s." % (number(installed), " and ".join(pieces)))
        )
    elif installed:
        sentences.append(
            text(
                "All %s installed modules come from the official Community source."
                % number(installed)
            )
        )
    if summary["studio_items"]:
        sentences.append(
            text(
                "It also has ",
                count_noun(summary["studio_items"], "Studio or manual customization"),
                ".",
            )
        )
    return sentences


def _unclear(document):
    overview = document["overview"]
    licensed = [m["module"] for m in document["modules"] if m["category"] == "enterprise"]
    sentences = [
        text(
            "The edition of this ",
            _version(overview),
            " database ",
            strong("could not be determined"),
            ".",
        )
    ]
    if licensed:
        many = len(licensed) != 1
        sentences.append(
            text(
                _names(licensed),
                " %s licensed OEEL-1, but web_enterprise is not installed, no Enterprise "
                "application is, and %s not on the list of Community modules that declare "
                "this licence. Review %s by hand; until then treat the figures below as "
                "provisional."
                % (
                    "are" if many else "is",
                    "they are" if many else "it is",
                    "them" if many else "it",
                ),
            )
        )
    return sentences + _applications(document) + _modules_and_risk(document) + _effort(document)


def verdict_sentences(document):
    """The sentences of the conclusion, as safe HTML."""
    edition = document["overview"]["edition"]
    if edition == "enterprise":
        sentences = _enterprise(document)
    elif edition == "community":
        sentences = _community(document)
    else:
        sentences = _unclear(document)
    if document["summary"]["incomplete"]:
        sentences.append(text("Some figures are incomplete: see the notes below."))
    return sentences


def verdict_html(document):
    return Raw('<p class="verdict">%s</p>' % " ".join(verdict_sentences(document)))


def verdict_text(document):
    """The conclusion without markup, for tests and plain-text uses."""
    return html.unescape(_TAG.sub("", " ".join(verdict_sentences(document))))
