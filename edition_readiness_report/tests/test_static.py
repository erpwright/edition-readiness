"""Files that Odoo Apps shows or scans, and the rules that the module keeps by itself."""

import ast
import hashlib
import os
import re
from html.parser import HTMLParser

from odoo.tests.common import TransactionCase, tagged

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTACT = "mailto:hello@erpwright.com"
# Imports that would let the module reach out, or run something else.
FORBIDDEN_IMPORTS = {
    "socket",
    "ssl",
    "urllib",
    "urllib2",
    "http",
    "requests",
    "ftplib",
    "smtplib",
    "telnetlib",
    "xmlrpc",
    "subprocess",
    "ctypes",
    "multiprocessing",
}
FORBIDDEN_TEXT = ("ir_config_parameter", "ir.config_parameter", "get_param", "ir.cron")


def read(*parts):
    with open(os.path.join(MODULE_DIR, *parts), encoding="utf-8") as handle:
        return handle.read()


def python_files():
    for current, directories, names in os.walk(MODULE_DIR):
        directories[:] = [d for d in directories if d not in ("__pycache__", "tests")]
        for name in names:
            if name.endswith(".py"):
                yield os.path.join(current, name)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.links = []
        self.sources = []
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for name, value in attrs:
            self.attributes.append(name)
            if name == "href":
                self.links.append(value)
            elif name == "src":
                self.sources.append(value)


@tagged("post_install", "-at_install")
class TestDescriptionPage(TransactionCase):
    def setUp(self):
        super().setUp()
        self.text = read("static", "description", "index.html")
        self.page = PageParser()
        self.page.feed(self.text)

    def test_no_script_widget_or_style_that_the_store_refuses(self):
        for tag in ("script", "iframe", "object", "embed", "form", "input", "link", "style"):
            self.assertNotIn(tag, self.page.tags)
        self.assertFalse([a for a in self.page.attributes if a.startswith("on")])
        self.assertNotIn("javascript:", self.text.lower())
        self.assertNotIn("data-toggle", self.page.attributes)
        self.assertNotIn("data-target", self.page.attributes)
        self.assertNotIn("modal", self.text.lower())

    def test_the_only_link_is_the_contact_address(self):
        self.assertEqual(set(self.page.links), {CONTACT})
        self.assertNotIn("http://", self.text)
        self.assertNotIn("https://", self.text)

    def test_images_are_files_of_the_folder(self):
        self.assertTrue(self.page.sources)
        for source in self.page.sources:
            self.assertRegex(source, r"^[a-z0-9_]+\.(png|gif|jpe?g)$")
            self.assertTrue(
                os.path.isfile(os.path.join(MODULE_DIR, "static", "description", source))
            )

    def test_the_page_stays_neutral(self):
        text = re.sub(r"<[^>]+>", " ", self.text).lower()
        for phrase in (
            "migrate away",
            "free alternative",
            "license fee",
            "licence fee",
            "save money",
            "discount",
            "promotion",
            "app store",
            "buy now",
        ):
            self.assertNotIn(phrase, text)

    def test_the_documentation_is_valid_restructured_text(self):
        from docutils.core import publish_string

        publish_string(
            read("doc", "index.rst"),
            writer_name="null",
            settings_overrides={"report_level": 1, "halt_level": 1, "warning_stream": False},
        )


@tagged("post_install", "-at_install")
class TestRulesOfTheModule(TransactionCase):
    def test_the_module_never_reaches_out_or_schedules_anything(self):
        found = []
        for path in python_files():
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            for node in ast.walk(ast.parse(source)):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names = [node.module or ""]
                for name in names:
                    if name.split(".")[0] in FORBIDDEN_IMPORTS:
                        found.append("%s imports %s" % (os.path.relpath(path, MODULE_DIR), name))
            for text in FORBIDDEN_TEXT:
                if text in source:
                    found.append("%s mentions %s" % (os.path.relpath(path, MODULE_DIR), text))
        self.assertEqual(found, [])

    def test_the_views_define_no_scheduled_action(self):
        for name in os.listdir(os.path.join(MODULE_DIR, "views")):
            text = read("views", name)
            self.assertNotIn("ir.cron", text)
            self.assertNotIn("base.automation", text)
            self.assertNotIn("ir.config_parameter", text)

    def test_the_copy_of_the_core_is_the_one_that_was_synced(self):
        """lib/ is written by tools/sync_core.py on main and never edited by hand."""
        folder = os.path.join(MODULE_DIR, "lib")
        lines = []
        for current, directories, names in os.walk(folder):
            directories[:] = [d for d in directories if d != "__pycache__"]
            for name in names:
                if name == "SOURCE" and current == folder or name.endswith((".pyc", ".pyo")):
                    continue
                path = os.path.join(current, name)
                with open(path, "rb") as handle:
                    digest = hashlib.sha256(handle.read().replace(b"\r\n", b"\n")).hexdigest()
                lines.append((os.path.relpath(path, folder).replace(os.sep, "/"), digest))
        listing = "".join("%s %s\n" % (digest, path) for path, digest in sorted(lines))
        recorded = dict(re.findall(r"^([a-z_0-9]+): (.*)$", read("lib", "SOURCE"), re.MULTILINE))
        self.assertEqual(recorded["tree_sha256"], hashlib.sha256(listing.encode()).hexdigest())
        self.assertRegex(recorded["commit"], r"^[0-9a-f]{40}$")

    def test_the_copy_carries_the_data_the_scan_needs(self):
        for name in (
            "ee_ce_map.csv",
            "effort_weights.json",
            "ce_license_exceptions.csv",
            "ce_modules.json",
            "branding.json",
        ):
            self.assertTrue(os.path.isfile(os.path.join(MODULE_DIR, "lib", "data", name)), name)
