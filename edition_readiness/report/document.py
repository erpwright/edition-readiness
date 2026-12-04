"""The report document: one dictionary behind both the JSON and the HTML output."""

import json

SCHEMA_VERSION = "0.3"
DEFAULT_TITLE = "Edition Readiness Report"


def build_document(result, tool_name, tool_version, generated_at, title=None):
    """``result`` is an AuditResult, ``generated_at`` an ISO 8601 string."""
    document = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "tool_name": tool_name,
        "tool_version": tool_version,
        "title": title or DEFAULT_TITLE,
    }
    return dict(document, **result.to_dict())


def to_json(document):
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"
