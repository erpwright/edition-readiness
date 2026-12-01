"""Studio and manual customizations, and their risk flags."""

import pytest

from edition_readiness.core.studio import item_type


@pytest.mark.parametrize(
    "technical_model, expected",
    [
        ("ir.model", "model"),
        ("ir.model.fields", "field"),
        ("ir.ui.view", "view"),
        ("ir.ui.menu", "action_or_menu"),
        ("ir.actions.act_window", "action_or_menu"),
        ("ir.actions.server", "action_or_menu"),
        ("ir.model.access", "other"),
        ("ir.model.fields.selection", "other"),
        ("base.automation", "other"),
    ],
)
def test_item_type(technical_model, expected):
    assert item_type(technical_model) == expected


def test_counts(result):
    studio = result.studio
    assert studio["counts"] == {"model": 1, "field": 5, "view": 4, "action_or_menu": 3, "other": 2}
    assert studio["total_items"] == 15
    assert studio["other_records"] == {
        "ir.actions.act_window": {"category": "action_or_menu", "count": 1},
        "ir.filters": {"category": "other", "count": 1},
        "ir.model.access": {"category": "other", "count": 1},
        "ir.ui.menu": {"category": "action_or_menu", "count": 2},
    }


def test_models_and_fields_with_their_origin(result):
    studio = result.studio
    assert [(m["model"], m["origin"]) for m in studio["models"]] == [("x_demo_asset", "studio")]
    origins = {(f["model"], f["field"]): f["origin"] for f in studio["fields"]}
    assert origins[("res.partner", "x_legacy_code")] == "manual"
    assert origins[("res.partner", "x_studio_loyalty_tier")] == "studio"


def test_manual_field_on_a_removed_model_is_high_risk(result):
    risky = [(f["model"], f["field"]) for f in result.studio["fields"] if f["high_risk"]]
    assert risky == [("helpdesk.ticket", "x_studio_priority_note")]


def test_views_inheriting_removed_views_are_high_risk(result):
    views = {v["view"]: v for v in result.studio["views"]}
    direct = views["Studio: helpdesk.ticket.form customization"]
    assert direct["high_risk"]
    assert direct["inherits"] == "helpdesk.helpdesk_ticket_view_form"
    # The risk travels down a chain of customizations.
    second = views["Studio: helpdesk.ticket.form second layer"]
    assert second["high_risk"]
    assert second["inherits"] == "another customization or manual view"
    assert "helpdesk.helpdesk_ticket_view_form" in second["risk_reason"]
    assert not views["Studio: res.partner.form customization"]["high_risk"]
    assert views["Default form view for x_demo_asset"]["inherits"] is None
    assert result.studio["high_risk_items"] == result.summary.studio_high_risk_items == 3
