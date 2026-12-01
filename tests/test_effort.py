"""The effort estimate."""

import copy

import pytest

from edition_readiness.core import AuditError, parse_weights
from edition_readiness.core.effort import DISCLAIMER, estimate, volume_factor

NO_STUDIO = {"model": 0, "field": 0, "view": 0, "action_or_menu": 0, "other": 0}


@pytest.mark.parametrize(
    "rows, factor",
    [(0, 1.0), (1000, 1.0), (1001, 1.3), (50000, 1.3), (50001, 1.7), (500000, 1.7), (500001, 2.2)],
)
def test_volume_tiers(weights, rows, factor):
    assert volume_factor(rows, weights["data_volume_multipliers"]) == factor


def _application(**overrides):
    return dict(
        {"module": "demo", "mapping": None, "records": 10, "records_unknown": False},
        **overrides,
    )


def test_default_hours_and_volume_factor(weights):
    result = estimate(weights, [_application(records=60000)], NO_STUDIO, [], 0, has_ee=True)
    line = result["lines"][1]
    assert (line["low_h"], line["high_h"]) == (round(8 * 1.7, 2), round(24 * 1.7, 2))
    assert "default" in line["basis"] and "60,000" in line["basis"]


def test_mapping_hours_take_precedence(weights):
    mapping = {"effort_low_h": 2.0, "effort_high_h": 4.0}
    result = estimate(
        weights,
        [_application(mapping=mapping, records_unknown=True)],
        NO_STUDIO,
        [],
        0,
        has_ee=True,
    )
    line = result["lines"][1]
    assert (line["low_h"], line["high_h"]) == (2, 4)
    assert "unknown" in line["basis"]


def test_nothing_to_estimate_without_enterprise(weights):
    result = estimate(weights, [], dict(NO_STUDIO, field=3), [], 0, has_ee=False)
    assert result["lines"] == [] and result["applicable"] is False
    assert result["total_low_h"] is None and result["total_high_h"] is None


def test_demo_estimate_line_by_line(result):
    lines = [(line["category"], line["low_h"], line["high_h"]) for line in result.effort["lines"]]
    assert lines == [
        ("fixed", 16, 32),
        ("application", 8, 32),  # documents
        ("application", 8, 24),  # helpdesk
        ("application", 16, 40),  # sale_subscription
        ("dependent_module", 4, 16),
        ("dependent_module", 4, 16),
        ("removed_field", 1.0, 4.0),
        ("studio", 2, 6),  # 1 model
        ("studio", 0.5, 1.5),  # 5 fields
        ("studio", 2.0, 6.0),  # 4 views
        ("studio", 0.75, 2.25),  # 3 actions and menus
        ("studio", 0.5, 2.0),  # 2 other records
    ]
    assert (result.effort["total_low_h"], result.effort["total_high_h"]) == (62.75, 181.75)
    assert sum(low for _c, low, _h in lines) == result.summary.effort_low_h
    assert sum(high for _c, _l, high in lines) == result.summary.effort_high_h
    assert result.effort["disclaimer"] == DISCLAIMER
    assert DISCLAIMER == "Indicative estimate — fixed price is set after the audit."


def test_applications_without_data_add_nothing(result):
    items = " ".join(line["item"] for line in result.effort["lines"])
    assert "web_studio" not in items and "account_accountant" not in items


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda w: w.pop("fixed_hours"), "fixed_hours"),
        (lambda w: w["dependent_module_hours"].__setitem__("low", 99), "dependent_module_hours"),
        (lambda w: w["studio_item_hours"].pop("view"), "view"),
        (lambda w: w.__setitem__("data_volume_multipliers", []), "non-empty"),
        (lambda w: w["data_volume_multipliers"][-1].__setitem__("max_rows", 5), "last"),
        (lambda w: w["data_volume_multipliers"][1].__setitem__("max_rows", 10), "increasing"),
        (lambda w: w["data_volume_multipliers"][0].__setitem__("factor", -1), "factor"),
    ],
)
def test_invalid_weights(weights, change, message):
    broken = copy.deepcopy(weights)
    change(broken)
    with pytest.raises(AuditError, match=message):
        parse_weights(broken)
