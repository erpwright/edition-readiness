"""Report builders: standard library only, so an Odoo module can reuse them."""

from .document import SCHEMA_VERSION, build_document, to_json
from .html_report import BRANDING_MODES, render_html

__all__ = ["BRANDING_MODES", "SCHEMA_VERSION", "build_document", "render_html", "to_json"]
