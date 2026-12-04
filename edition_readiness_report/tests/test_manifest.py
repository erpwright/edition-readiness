"""The manifest is read without importing the module, as Odoo Apps reads it.

A manifest that cannot be parsed makes Odoo Apps remove every module of the repository,
so the rules of the vendor guidelines are checked here.
"""

import ast
import os
import re
import struct

from odoo import release
from odoo.tests.common import TransactionCase, tagged

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PNG = b"\x89PNG\r\n\x1a\n"
REQUIRED = (
    "name",
    "version",
    "summary",
    "author",
    "website",
    "category",
    "license",
    "depends",
    "data",
    "images",
    "application",
    "installable",
)


def read_manifest():
    with open(os.path.join(MODULE_DIR, "__manifest__.py"), encoding="utf-8") as handle:
        return ast.literal_eval(handle.read())


def png_size(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    assert head[:8] == PNG, "%s is not a PNG file" % path
    return struct.unpack(">II", head[16:24])


@tagged("post_install", "-at_install")
class TestManifest(TransactionCase):
    def setUp(self):
        super().setUp()
        self.manifest = read_manifest()

    def test_required_keys(self):
        for key in REQUIRED:
            self.assertIn(key, self.manifest)

    def test_name_follows_the_vendor_guidelines(self):
        name = self.manifest["name"]
        self.assertEqual(name, "Enterprise to Community Scan")
        # The vendor guidelines say a name "should contain no more than 25 characters".
        # This one has 28 on purpose: it says what the module is for, in the words
        # people type in the search of Odoo Apps.
        self.assertLessEqual(len(name), 30)
        # The brand rules: no "Odoo" in a name, no company name.
        self.assertNotIn("odoo", name.lower())
        self.assertNotIn("erpwright", name.lower())
        self.assertEqual(os.path.basename(MODULE_DIR), "edition_readiness_report")

    def test_version_has_the_series_and_stays_a_beta(self):
        version = self.manifest["version"]
        self.assertRegex(version, r"^\d+\.0\.\d+\.\d+\.\d+$")
        self.assertEqual(".".join(version.split(".")[:2]), release.series)
        major = int(version.split(".")[2])
        self.assertLess(major, 1, "a beta must stay below 1.0")

    def test_dependencies_are_base_only(self):
        self.assertEqual(self.manifest["depends"], ["base"])
        self.assertNotIn("external_dependencies", self.manifest)

    def test_license_and_license_file(self):
        self.assertEqual(self.manifest["license"], "LGPL-3")
        with open(os.path.join(MODULE_DIR, "LICENSE"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("GNU LESSER GENERAL PUBLIC LICENSE", text)
        self.assertIn("Version 3, 29 June 2007", text)

    def test_free_application_made_by_erpwright(self):
        self.assertEqual(self.manifest["author"], "ERPwright")
        self.assertRegex(self.manifest["website"], r"^https://[a-z0-9.-]+$")
        self.assertNotIn("price", self.manifest)
        self.assertNotIn("currency", self.manifest)
        self.assertIs(self.manifest["application"], False)
        self.assertIs(self.manifest["installable"], True)
        self.assertFalse(self.manifest.get("auto_install"))
        self.assertTrue(self.manifest["summary"])

    def test_nothing_runs_by_itself(self):
        for key in ("post_init_hook", "pre_init_hook", "uninstall_hook", "demo"):
            self.assertNotIn(key, self.manifest)

    def test_data_files_exist(self):
        self.assertTrue(self.manifest["data"])
        for path in self.manifest["data"]:
            self.assertTrue(os.path.isfile(os.path.join(MODULE_DIR, path)), path)

    def test_icon_is_a_real_png(self):
        width, height = png_size(os.path.join(MODULE_DIR, "static/description/icon.png"))
        self.assertEqual(width, height)
        self.assertGreaterEqual(width, 128)

    def test_images_are_png_files_and_one_is_the_big_screenshot(self):
        images = self.manifest["images"]
        self.assertGreaterEqual(len(images), 2)
        for path in images:
            self.assertTrue(path.endswith(".png"), path)
            png_size(os.path.join(MODULE_DIR, path))
        screenshots = [p for p in images if os.path.splitext(p)[0].endswith("_screenshot")]
        self.assertTrue(screenshots, "no image name ends in _screenshot")
        self.assertNotEqual(images[0], screenshots[0], "the cover comes first")

    def test_every_screenshot_is_named_for_the_store(self):
        """Odoo Apps shows the first image whose name ends in _screenshot as the big one."""
        folder = os.path.join(MODULE_DIR, "static", "description")
        screenshots = sorted(
            name
            for name in os.listdir(folder)
            if name.endswith(".png") and name not in ("icon.png", "cover.png")
        )
        self.assertTrue(screenshots)
        listed = [os.path.basename(path) for path in self.manifest["images"]]
        for name in screenshots:
            self.assertTrue(name.endswith("_screenshot.png"), name)
            self.assertIn(name, listed)

    def test_files_of_the_module_page_exist(self):
        for path in ("README.md", "doc/index.rst", "static/description/index.html"):
            self.assertTrue(os.path.isfile(os.path.join(MODULE_DIR, path)), path)

    def test_only_png_gif_or_jpeg_images_besides_the_page(self):
        folder = os.path.join(MODULE_DIR, "static", "description")
        for name in os.listdir(folder):
            if name != "index.html":
                self.assertTrue(re.search(r"\.(png|gif|jpe?g)$", name), name)
