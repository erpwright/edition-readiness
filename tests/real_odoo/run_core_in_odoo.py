# Runs inside "odoo shell": the core and report packages on env.cr, as a module would.
import json  # noqa: I001
import sys

sys.path.insert(0, "/repo/edition_readiness")  # core/ and report/ as top-level packages
from core import (  # noqa: E402
    load_ce_modules,
    load_license_exceptions,
    load_mapping,
    load_weights,
    run_audit,
)
from report import build_document, render_html, to_json  # noqa: E402

result = run_audit(
    env.cr,  # noqa: F821
    load_mapping("/repo/edition_readiness/data/ee_ce_map.csv"),
    load_weights("/repo/edition_readiness/data/effort_weights.json"),
    isolate=lambda: env.cr.savepoint(flush=False),  # noqa: F821
    license_exceptions=load_license_exceptions(
        "/repo/edition_readiness/data/ce_license_exceptions.csv"
    ),
    ce_modules=load_ce_modules("/repo/edition_readiness/data/ce_modules.json"),
)
document = build_document(result, "edition-readiness", "in-odoo", "2026-01-01T00:00:00+00:00")
page = render_html(document, "minimal", {"brand": "Demo"})
assert page.startswith("<!DOCTYPE html>")
json.loads(to_json(document))
print("PYTHON=%d.%d" % sys.version_info[:2])
print("RESULT=" + json.dumps(result.to_dict(), sort_keys=True))
