"""HTML and JSON output."""

import copy
import json
import re
from html.parser import HTMLParser

import pytest

from edition_readiness import TOOL_NAME, __version__
from edition_readiness.cli import data_path
from edition_readiness.report import build_document, render_html, to_json
from edition_readiness.report.figures import (
    count_text,
    hours,
    hours_range,
    number,
    percent,
    readable_time,
)
from edition_readiness.report.verdict import verdict_text

GENERATED_AT = "2026-01-01T00:00:00+00:00"
SECTIONS = (
    "At a glance",
    "Charts",
    "Enterprise applications and Community options",
    "Customizations at risk",
    "Effort estimate",
    "Technical appendix",
)
APPENDIX = (
    "Scan details",
    "Enterprise technical modules",
    "Data in models removed with Enterprise",
    "Fields removed with Enterprise",
    "Studio and manual customizations",
    "OEEL-1 modules treated as Community",
    "Method, assumptions and limitations",
    "Glossary",
)
with open(data_path("branding.json"), encoding="utf-8") as handle:
    BRANDING = json.load(handle)
URL = re.compile(r"https?://[^\s\"'<>)]+")


@pytest.fixture(scope="module")
def document(result17):
    return build_document(result17, TOOL_NAME, __version__, GENERATED_AT, title="Demo Co")


@pytest.fixture(scope="module")
def community(community_dsns, scan):
    result = scan(community_dsns["17.0"])
    return build_document(result, TOOL_NAME, __version__, GENERATED_AT)


class _Audit(HTMLParser):
    """Collects tags, ids, links and checks that elements are properly nested."""

    VOID = {"meta", "br", "wbr", "hr", "img", "input", "link"}

    def __init__(self):
        super().__init__()
        self.stack, self.tags, self.ids, self.links, self.attributes = [], set(), [], [], set()
        self.problems = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        for name, value in attrs:
            self.attributes.add(name)
            if name == "id":
                self.ids.append(value)
            if name == "href":
                self.links.append(value)
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.problems.append("unbalanced </%s>" % tag)


def _parse(page):
    parser = _Audit()
    parser.feed(page)
    parser.close()
    return parser


def _plain(fragment):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment)).strip()


def _headings(page, level="h2"):
    return [_plain(h) for h in re.findall(r"<%s[^>]*>(.*?)</%s>" % (level, level), page)]


def _cards(page):
    found = re.findall(
        r'<div class="label">(.*?)</div><div class="value">(.*?)</div><div class="sub">(.*?)</div>',
        page,
    )
    return {_plain(label): (_plain(value), _plain(sub)) for label, value, sub in found}


# -- structure and constraints ----------------------------------------------------------


@pytest.mark.parametrize("mode", ["full", "minimal", "none"])
@pytest.mark.parametrize("which", ["document", "community"])
def test_html_is_well_formed_and_self_contained(request, which, mode):
    page = render_html(request.getfixturevalue(which), mode, BRANDING)
    parsed = _parse(page)
    assert parsed.problems == [] and parsed.stack == []
    assert not parsed.tags & {"script", "link", "img", "iframe", "object", "embed", "form", "base"}
    assert not parsed.attributes & {"src", "srcset"}
    assert not {a for a in parsed.attributes if a.startswith("on")}
    assert "@import" not in page and "@font-face" not in page
    assert all(match.startswith("#") for match in re.findall(r"url\(([^)]*)\)", page))
    assert "javascript:" not in page.lower()
    # The only external addresses are the website and the e-mail address of the branding,
    # and only in mode "full".
    allowed = {BRANDING["website"]} if mode == "full" else set()
    assert set(URL.findall(page)) <= allowed
    contacts = {BRANDING["website"], "mailto:" + BRANDING["email"]} if mode == "full" else set()
    assert all(link.startswith("#") or link in contacts for link in parsed.links)
    anchors = [link[1:] for link in parsed.links if link.startswith("#")]
    assert anchors and set(anchors) <= set(parsed.ids)
    assert len(parsed.ids) == len(set(parsed.ids))
    assert "width=device-width" in page
    assert "default-src 'none'" in page


def test_print_rules(document):
    page = render_html(document, "none", BRANDING)
    assert "@media print" in page and "size: A4;" in page
    assert "thead { display: table-header-group; }" in page
    assert "#summary { break-after: page; }" in page
    assert "tr, .card" in page and "break-inside: avoid" in page


def test_html_stays_small(document, community):
    for doc in (document, community):
        assert len(render_html(doc, "full", BRANDING).encode("utf-8")) < 150 * 1024


def test_sections_and_table_of_contents(document):
    page = render_html(document, "none", BRANDING)
    assert tuple(_headings(page)) == SECTIONS
    contents = page[page.index("<nav") : page.index("</nav>")]
    for title in SECTIONS:
        assert ">%s</a>" % title in contents
    # The appendix has its own index of what it holds.
    appendix = page[page.index('id="appendix"') :]
    assert tuple(_headings(appendix, "h3")) == APPENDIX
    appendix = appendix[: appendix.index("<section", appendix.index("<ol"))]
    for title in APPENDIX:
        assert ">%s</a>" % title in appendix


def test_community_report_leaves_out_what_is_empty(community):
    page = render_html(community, "none", BRANDING)
    assert tuple(_headings(page)) == ("At a glance", "Charts", "Technical appendix")
    contents = page[page.index("<nav") : page.index("</nav>")]
    for gone in ("Enterprise applications", "Customizations at risk", "Effort estimate"):
        assert gone not in contents
    # One short sentence stands for all the empty Enterprise sections.
    assert page.count("Nothing to report on Enterprise applications") == 1
    assert "None found" not in page and "No Enterprise application is installed" not in page
    assert "Enterprise technical modules" not in page
    assert "Data in models removed with Enterprise" not in page
    assert page.count('<svg class="chart-svg"') == 1


def test_enterprise_report_has_three_charts_with_text_alternatives(document):
    page = render_html(document, "none", BRANDING)
    assert page.count('<svg class="chart-svg"') == 3
    for chart in re.findall(r"<svg.*?</svg>", page, re.S):
        assert 'role="img"' in chart and "<title" in chart and "<desc" in chart
    desc = " ".join(re.findall(r"<desc[^>]*>(.*?)</desc>", page))
    assert "455 user records" in desc and "450 attachments" in desc and "900 messages" in desc
    assert "63–182 h" in desc  # the total, in words
    assert "Enterprise: 11 (44%)" in desc and "OCA: 1 (4%)" in desc
    # The same figures stand beside the charts, as a table or a legend.
    charts = page[page.index('id="charts"') : page.index('id="applications"')]
    assert ">User records</th>" in charts and ">Messages</th>" in charts
    assert "Low estimate" in page and "Added in the high estimate" in page
    assert "Custom or other third party 3" in _plain(page)


# -- figures --------------------------------------------------------------------------------


def test_number_and_hours_formatting():
    assert number(1234567) == "1,234,567" and number(0) == "0" and number(999) == "999"
    assert hours(62.75) == "63" and hours(181.75) == "182" and hours(0.5) == "1"
    assert hours(0.25) == "<1" and hours(0) == "0" and hours(None) == "—"
    assert hours(1234.5) == "1,235"
    assert hours_range(62.75, 181.75) == "63–182 h"
    assert hours_range(16, 16.2) == "16 h"
    assert hours_range(0.25, 1.5) == "<1–2 h"
    assert count_text(1500) == "1,500" and count_text(7, unknown=True) == "7+"
    assert (
        count_text(7, estimated=True).startswith("≈") and count_text(7, estimated=True)[-1] == "7"
    )
    assert percent(1, 3) == "33%" and percent(1, 400) == "<1%" and percent(0, 5) == "0%"


def test_dates_read_easily_and_say_utc():
    assert readable_time("2026-12-02T00:26:05+00:00") == "2 December 2026, 00:26 UTC"
    assert readable_time("2026-12-02T01:30:00+02:00") == "1 December 2026, 23:30 UTC"
    assert readable_time("2026-03-09T14:05:00Z") == "9 March 2026, 14:05 UTC"
    assert readable_time("2026-03-09T14:05:00") == "9 March 2026, 14:05 UTC"
    assert readable_time("yesterday") == "yesterday"


def test_report_uses_readable_dates_and_rounded_hours(document):
    page = render_html(document, "none", BRANDING)
    assert "Generated 1 January 2026, 00:00 UTC" in page
    assert "2026-01-01T00:00:00" not in page
    assert "63–182 h" in page
    assert "62.75" not in page and "181.75" not in page
    data = json.loads(to_json(document))
    assert data["summary"]["effort_low_h"] == 62.75  # the JSON keeps the exact figure
    effort = page[page.index('id="effort"') : page.index('id="appendix"')]
    assert '<td class="num">63</td><td class="num">182</td>' in effort


def test_big_numbers_get_thousands_separators(document):
    big = copy.deepcopy(document)
    big["summary"]["user_records_in_removed_models"] = 1234567
    big["summary"]["records_in_removed_models"] = 2345678
    big["enterprise_applications"][1]["data"]["user_records"] = 1234567
    page = render_html(big, "none", BRANDING)
    cards = _cards(page)
    assert cards["Records to migrate"][0] == "1,234,567"
    assert "2,345,678" in cards["Records to migrate"][1]
    assert "1,234,567 user records" in page


def test_summary_cards(document):
    cards = _cards(render_html(document, "none", BRANDING))
    assert cards["Applications with data"][0] == "3 of 5"
    assert cards["Records to migrate"][0] == "798"
    assert "817" in cards["Records to migrate"][1]  # every record, with those modules installed
    assert cards["High-risk customizations"] == ("3", "of 15 Studio or manual customizations")
    assert cards["Indicative effort"][0] == "63–182 h"


def test_community_cards(community):
    cards = _cards(render_html(community, "none", BRANDING))
    assert cards["Enterprise modules"][0] == "0"
    assert cards["Installed modules"][0] == "17"
    assert cards["Indicative effort"][0] == "Not applicable"


def test_first_page_lists_every_application_with_badges_and_a_key(document):
    page = render_html(document, "none", BRANDING)
    glance = page[page.index('id="summary"') : page.index('id="charts"')]
    for module in (
        "helpdesk",
        "documents",
        "sale_subscription",
        "account_accountant",
        "web_studio",
    ):
        assert "<code>%s</code>" % module.replace("_", "_<wbr>") in glance
    assert glance.index('class="name">Demo Documents') < glance.index("<code>documents</code>")
    assert ">partial</span>" in glance and ">heavy</span>" in glance
    assert "<strong>Coverage</strong>" in glance and "<strong>Data migration</strong>" in glance
    assert "only default data" in glance and "no data found" in glance
    assert 'class="bar"' in glance


def test_draft_mapping_is_said_once(document):
    page = render_html(document, "none", BRANDING)
    assert page.count("Draft mapping.") == 1
    assert "draft mapping, not reviewed" not in page
    reviewed = copy.deepcopy(document)
    for key in ("enterprise_applications", "enterprise_technical_modules"):
        for item in reviewed[key]:
            if item["mapping"]:
                item["mapping"]["reviewed"] = True
    assert "Draft mapping." not in render_html(reviewed, "none", BRANDING)


def test_applications_name_function_first_and_explain_both_counts(document):
    page = render_html(document, "none", BRANDING)
    applications = page[page.index('id="applications"') : page.index('id="risks"')]
    assert '<span class="name">Demo Documents</span><br><code>documents</code>' in applications
    assert "only default data" in applications
    assert "no user records; 2 records installed by modules" in applications
    assert "2 removed fields holding only default values" in applications
    assert "320 user records in 1 model; 328 in all" in applications
    assert "User records are those that no module installed" in applications
    assert "All records also include" in applications
    appendix = page[page.index('id="appendix"') :]
    models = appendix[appendix.index('id="removed-models"') : appendix.index('id="removed-fields"')]
    assert "User records" in models and "All records" in models
    fields = appendix[appendix.index('id="removed-fields"') : appendix.index('id="studio"')]
    assert "only default values" in fields and ">Set</th>" in fields
    assert "no module installed" in appendix[appendix.index('id="method"') :]


def test_appendix_keeps_every_piece_of_information(document):
    page = render_html(document, "none", BRANDING)
    appendix = page[page.index('id="appendix"') :]
    for text in (
        "Enterprise-licensed (OEEL-1) modules installed",
        "List of official Community modules",
        "Enterprise applications with any stored data",
        "Enterprise modules that are not applications",
        "Records in those models: user records",
        "Records in those models: all records",
        "Fields removed from remaining models",
        "Declared by Enterprise modules only",
        "Also declared by non-Enterprise modules that depend on Enterprise",
        "Removed models without a table",
        "Custom models",
        "Custom fields",
        "Studio views",
        "Other Studio records",
        "Limitations",
        "<dt>OEEL-1</dt>",
        "<dt>OCA</dt>",
        "<dt>Studio</dt>",
        "<dt>Application with data</dt>",
        "<dt>Enterprise and Community</dt>",
    ):
        assert text in appendix, text
    for module in document["enterprise_technical_modules"]:
        assert module["module"].replace("_", "_<wbr>") in appendix
    for view in document["studio"]["views"]:
        assert view["view"] in appendix


def test_effort_lines_name_the_function(document):
    page = render_html(document, "none", BRANDING)
    effort = page[page.index('id="effort"') : page.index('id="appendix"')]
    assert 'Application: <span class="name">Demo Documents</span>' in effort
    assert "Indicative estimate — fixed price is set after the audit." in effort
    assert "Hours are rounded to whole hours" in effort


# -- the conclusion --------------------------------------------------------------------


def test_verdict_for_an_enterprise_database(document):
    text = verdict_text(document)
    assert text.startswith("This is an Odoo 17.0 Enterprise database.")
    assert (
        "3 of 5 Enterprise applications hold data that would have to be moved: "
        "Demo Helpdesk, Demo Documents and Demo Subscriptions."
    ) in text
    assert "Demo Accounting and Demo Studio are installed but hold no user data." in text
    assert "2 other modules depend on Enterprise" in text
    assert "Of 15 Studio or manual customizations, 3 are flagged high risk." in text
    assert "63–182 h" in text
    page = render_html(document, "none", BRANDING)
    glance = page[page.index('class="verdict"') :]
    assert "<strong>3 of 5</strong>" in glance and "<strong>Demo Helpdesk</strong>" in glance


def test_verdict_for_a_community_database(community):
    text = verdict_text(community)
    assert text.startswith("This is an Odoo 17.0 Community database: no Enterprise module")
    assert "no effort to estimate" in text
    assert (
        "account_payment_term and l10n_it_edi_website_sale declare the Enterprise licence" in text
    )
    assert "so they are counted as Community" in text
    assert "Of its 17 installed modules, 1 from OCA and 4 custom or third-party." in text
    assert not re.search(r"\d\s*h|hours", text)


def test_verdict_for_an_unclear_database(document):
    unclear = copy.deepcopy(document)
    unclear["overview"]["edition"] = "unclear"
    unclear["enterprise_applications"] = []
    unclear["summary"]["enterprise_applications"] = 0
    unclear["summary"]["enterprise_applications_with_data"] = 0
    text = verdict_text(unclear)
    assert text.startswith("The edition of this Odoo 17.0 database could not be determined.")
    assert "licensed OEEL-1, but web_enterprise is not installed" in text
    assert "treat the figures below as provisional" in text
    assert "63–182 h" in text  # unclear databases keep their estimate
    page = render_html(unclear, "none", BRANDING)
    assert 'class="chip edition-unclear">Edition unclear' in page


def test_verdict_says_what_could_not_be_checked(document):
    partial = copy.deepcopy(document)
    helpdesk = next(a for a in partial["enterprise_applications"] if a["module"] == "helpdesk")
    helpdesk["has_data"] = False
    helpdesk["data"]["unverified"] = True
    partial["summary"]["enterprise_applications_with_data"] = 2
    partial["summary"]["enterprise_applications_unverified"] = 1
    partial["summary"]["incomplete"] = True
    text = verdict_text(partial)
    assert "2 of 5 Enterprise applications hold data" in text
    assert "Demo Helpdesk could not be checked, so it is not counted." in text
    assert "Some figures are incomplete" in text


# -- branding --------------------------------------------------------------------------


def test_branding_full(document):
    page = render_html(document, "full", BRANDING)
    assert 'id="next-steps"' in page and "Next steps" in page
    assert '<p class="brand">ERPwright</p>' in page
    assert '<a href="https://erpwright.com">https://erpwright.com</a>' in page
    # The address of the built-in branding, in the "Next steps" section.
    assert BRANDING["email"] == "hello@erpwright.com"
    steps_section = page[page.index('id="next-steps"') : page.index("<footer>")]
    assert '<a href="mailto:hello@erpwright.com">hello@erpwright.com</a>' in steps_section
    assert page.count("mailto:") == 1
    without = render_html(document, "full", dict(BRANDING, email=""))
    assert "mailto:" not in without, "no address, no link"
    other = render_html(document, "full", dict(BRANDING, email="hello@example.test"))
    assert '<a href="mailto:hello@example.test">' in other
    steps = page[page.index('id="next-steps"') : page.index("<footer>")]
    for text in (
        "Exit &amp; Upgrade Audit, a paid service",
        "works from this report file, not from your database",
        "reviews the mapping",
        "goes through the modules, the data and the customizations that this report lists",
        "renewing, upgrading and moving to Community, with the cost over three years",
        "fixed price",
    ):
        assert text in steps
    assert "$" not in steps and "discount" not in steps.lower() and "offer" not in steps.lower()


def test_next_steps_for_a_database_without_an_estimate(community):
    page = render_html(community, "full", BRANDING)
    assert "Next steps" in page and "fixed price" not in page


def test_branding_minimal_is_one_author_line(document):
    page = render_html(document, "minimal", BRANDING)
    assert page.count("ERPwright") == 1 and "Author: ERPwright" in page
    assert "Next steps" not in page and "erpwright.com" not in page
    assert "mailto:" not in page and BRANDING["email"] not in page
    assert 'id="next-steps"' not in page and 'class="brand"' not in page
    assert all(link.startswith("#") for link in _parse(page).links)


def test_branding_none(document):
    page = render_html(document, "none", BRANDING)
    assert "ERPwright" not in page and "erpwright" not in page and "Next steps" not in page
    assert "mailto:" not in page and BRANDING["email"] not in page


def test_branding_rejects_unknown_mode_and_script_links(document):
    with pytest.raises(ValueError):
        render_html(document, "loud", BRANDING)
    page = render_html(document, "full", dict(BRANDING, website="javascript:alert(1)"))
    assert "javascript:" not in page


def test_same_colours_in_every_branding_mode(document):
    styles = {
        re.search(r"<style>(.*?)</style>", render_html(document, mode, BRANDING), re.S).group(1)
        for mode in ("full", "minimal", "none")
    }
    assert len(styles) == 1
    (style,) = styles
    for colour in ("#0f172a", "#0f5e59", "#e6f4f2"):
        assert colour in style


# -- safety ----------------------------------------------------------------------------


def test_every_value_is_escaped(document):
    hostile = '"><script>alert(1)</script>'
    broken = copy.deepcopy(document)
    broken["title"] = hostile
    broken["generated_at"] = hostile
    broken["warnings"] = [hostile]
    for key in ("module", "title"):
        broken["enterprise_applications"][0][key] = hostile
        broken["enterprise_technical_modules"][0][key] = hostile
        broken["dependent_modules"][0][key] = hostile
    broken["overview"]["series"] = hostile
    broken["removed_models"][0]["model"] = hostile
    broken["removed_models"][0]["label"] = hostile
    broken["removed_fields"][0]["field"] = hostile
    broken["studio"]["views"][0]["view"] = hostile
    broken["studio"]["views"][0]["risk_reason"] = hostile
    broken["studio"]["views"][0]["high_risk"] = True
    broken["studio"]["fields"][0]["field"] = hostile
    broken["studio"]["fields"][0]["high_risk"] = True
    broken["enterprise_applications"][1]["mapping"]["gaps"] = hostile
    broken["enterprise_applications"][1]["mapping"]["alternatives"][0]["reference"] = hostile
    broken["effort"]["lines"][1]["item"] = hostile
    broken["effort"]["lines"][1]["basis"] = hostile
    broken["modules"][0]["category"] = "enterprise"
    page = render_html(broken, "full", dict(BRANDING, brand=hostile, email=hostile))
    assert "<script" not in page
    assert "&lt;script&gt;" in page
    unclear = copy.deepcopy(broken)
    unclear["overview"]["edition"] = "unclear"
    unclear["modules"][0]["module"] = hostile
    assert "<script" not in render_html(unclear, "none", BRANDING)


@pytest.mark.parametrize("mode", ["full", "minimal", "none"])
def test_no_record_content_in_any_output(result, mode):
    """Every row value, file name, menu name and secret in the demo data says SENTINEL."""
    document = build_document(result, TOOL_NAME, __version__, GENERATED_AT)
    for output in (render_html(document, mode, BRANDING), to_json(document)):
        assert "sentinel" not in output.lower()


def test_estimated_output_has_no_record_content_either(demo_dsns, scan):
    result = scan(demo_dsns["17.0"], estimate_counts=True)
    document = build_document(result, TOOL_NAME, __version__, GENERATED_AT)
    page = render_html(document, "full", BRANDING)
    assert "has data, amount unknown" in page
    for output in (page, to_json(document)):
        assert "sentinel" not in output.lower()


def test_json_document(document):
    data = json.loads(to_json(document))
    assert data["schema_version"] == "0.2"
    assert data["generated_at"] == GENERATED_AT
    assert data["tool_version"] == __version__
    assert data["tool_name"] == TOOL_NAME
    for key in (
        "overview",
        "reclassified_modules",
        "ce_module_list",
        "summary",
        "modules",
        "enterprise_applications",
        "enterprise_technical_modules",
        "dependent_modules",
        "removed_models",
        "models_without_table",
        "removed_fields",
        "studio",
        "effort",
        "warnings",
        "options",
    ):
        assert key in data


def test_empty_report_renders(scratch_dsn, scan):
    from .conftest import admin_execute

    admin_execute(
        scratch_dsn,
        "UPDATE ir_module_module SET state = 'uninstalled' WHERE name <> 'base'",
        "DELETE FROM ir_model_data WHERE module = 'studio_customization'",
        "UPDATE ir_model SET state = 'base'",
        "UPDATE ir_model_fields SET state = 'base'",
    )
    document = build_document(scan(scratch_dsn), TOOL_NAME, __version__, GENERATED_AT)
    page = render_html(document, "full", BRANDING)
    assert _parse(page).problems == []
    assert "Not applicable" in page
    assert "Next steps" in page and "fixed price" not in page
    assert "None found" not in page
