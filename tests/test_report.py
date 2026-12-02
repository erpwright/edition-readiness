"""HTML and JSON output."""

import copy
import json
import re
from html.parser import HTMLParser

import pytest

from edition_readiness import TOOL_NAME, __version__
from edition_readiness.cli import data_path
from edition_readiness.core.effort import NOT_APPLICABLE
from edition_readiness.report import build_document, render_html, to_json

GENERATED_AT = "2026-01-01T00:00:00+00:00"
SECTIONS = (
    "Summary",
    "Enterprise applications &amp; community alternatives",
    "Enterprise technical modules",
    "Modules depending on Enterprise",
    "Data in models removed with Enterprise",
    "Fields removed with Enterprise",
    "Studio customizations",
    "Effort estimate",
    "Method, assumptions &amp; limitations",
)
with open(data_path("branding.json"), encoding="utf-8") as handle:
    BRANDING = json.load(handle)


@pytest.fixture(scope="module")
def document(result17):
    return build_document(result17, TOOL_NAME, __version__, GENERATED_AT, title="Demo Co")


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


@pytest.mark.parametrize("mode", ["full", "minimal", "none"])
def test_html_is_well_formed_and_self_contained(document, mode):
    page = render_html(document, mode, BRANDING)
    parsed = _parse(page)
    assert parsed.problems == [] and parsed.stack == []
    assert not parsed.tags & {"script", "link", "img", "iframe", "object", "embed", "form", "base"}
    assert not parsed.attributes & {"src", "srcset", "onclick", "onload"}
    assert "url(" not in page and "@import" not in page and "@font-face" not in page
    assert "@media print" in page
    anchors = [link[1:] for link in parsed.links if link.startswith("#")]
    assert anchors and set(anchors) <= set(parsed.ids)
    assert len(parsed.ids) == len(set(parsed.ids))


def test_sections_and_table_of_contents(document):
    page = render_html(document, "none", BRANDING)
    headings = re.findall(r"<h2>(.*?)</h2>", page)
    assert tuple(headings) == SECTIONS
    contents = page[page.index("<nav") : page.index("</nav>")]
    for title in SECTIONS:
        assert title in contents


def test_summary_figures(document):
    page = render_html(document, "none", BRANDING)
    summary = page[page.index('id="summary"') : page.index('id="applications"')]
    for value, label in (
        ("17.0", "Version"),
        ("Enterprise", "Edition"),
        ("5", "Enterprise applications"),
        ("3", "EE applications with data"),
        ("11", "Enterprise modules"),
        ("2", "Modules depending on Enterprise"),
        ("817", "Records in models that would be removed"),
        ("798", "…of which not installed by modules"),
        ("15", "Studio and manual customizations"),
        ("62.75–181.75 h", "Indicative effort"),
    ):
        card = '<div class="value">%s</div><div class="label">%s</div>' % (value, label)
        assert card in summary, label


def test_footer_and_estimate_statement(document):
    for mode in ("full", "minimal", "none"):
        page = render_html(document, mode, BRANDING)
        assert (
            "<footer>Generated locally by edition-readiness %s. No data left this machine."
            "</footer>" % __version__
        ) in page
        assert "Indicative estimate — fixed price is set after the audit." in page
        assert "draft mapping, not reviewed" in page


def test_branding_full(document):
    page = render_html(document, "full", BRANDING)
    assert 'id="next-steps"' in page and "Next steps" in page
    assert '<a href="https://erpwright.com">https://erpwright.com</a>' in page
    assert "mailto:" not in page, "the e-mail address is empty"
    with_email = render_html(document, "full", dict(BRANDING, email="hello@example.test"))
    assert '<a href="mailto:hello@example.test">' in with_email


def test_branding_minimal_is_one_author_line(document):
    page = render_html(document, "minimal", BRANDING)
    assert page.count("ERPwright") == 1 and "Author: ERPwright" in page
    assert "Next steps" not in page and "erpwright.com" not in page
    assert all(link.startswith("#") for link in _parse(page).links)


def test_branding_none(document):
    page = render_html(document, "none", BRANDING)
    assert "ERPwright" not in page and "erpwright" not in page and "Next steps" not in page


def test_branding_rejects_unknown_mode_and_script_links(document):
    with pytest.raises(ValueError):
        render_html(document, "loud", BRANDING)
    page = render_html(document, "full", dict(BRANDING, website="javascript:alert(1)"))
    assert "javascript:" not in page


def test_every_value_is_escaped(document):
    hostile = '"><script>alert(1)</script>'
    broken = copy.deepcopy(document)
    broken["title"] = hostile
    broken["warnings"] = [hostile]
    for key in ("module", "title"):
        broken["enterprise_applications"][0][key] = hostile
        broken["dependent_modules"][0][key] = hostile
    broken["removed_models"][0]["model"] = hostile
    broken["removed_models"][0]["label"] = hostile
    broken["removed_fields"][0]["field"] = hostile
    broken["studio"]["views"][0]["view"] = hostile
    broken["studio"]["views"][0]["risk_reason"] = hostile
    broken["studio"]["views"][0]["high_risk"] = True
    broken["enterprise_applications"][1]["mapping"]["gaps"] = hostile
    broken["enterprise_applications"][1]["mapping"]["alternatives"][0]["reference"] = hostile
    page = render_html(broken, "full", dict(BRANDING, brand=hostile, email=hostile))
    assert "<script" not in page
    assert "&lt;script&gt;" in page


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
    assert NOT_APPLICABLE in page
    assert "Next steps" in page and "fixed price" not in page
