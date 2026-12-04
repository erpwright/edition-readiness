{
    "name": "Enterprise to Community Scan",
    "version": "16.0.0.1.0",
    "summary": (
        "Read-only check before moving from Enterprise to Community: Enterprise modules, "
        "data in Enterprise-only models, Studio customisations, dependencies"
    ),
    "author": "ERPwright",
    "website": "https://erpwright.com",
    "category": "Extra Tools",
    "license": "LGPL-3",
    "depends": ["base"],
    "data": [
        "security/ir.model.access.csv",
        "views/edition_readiness_run_views.xml",
    ],
    "images": [
        "static/description/cover.png",
        "static/description/report_glance_screenshot.png",
        "static/description/scan_form_screenshot.png",
        "static/description/scan_history_screenshot.png",
    ],
    "application": False,
    "installable": True,
    "auto_install": False,
}
