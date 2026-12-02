"""Indicative effort, in hours, as a list of lines that add up to the total."""

import json

from .errors import AuditError

DISCLAIMER = "Indicative estimate — fixed price is set after the audit."
NOT_APPLICABLE = (
    "Not applicable: no Enterprise module is installed, so there is no effort to estimate."
)

_RANGE_KEYS = (
    "fixed_hours",
    "ee_application_default_hours",
    "dependent_module_hours",
    "removed_field_with_data_hours",
)
_STUDIO_KEYS = ("model", "field", "view", "action_or_menu", "other")
_STUDIO_LABELS = {
    "model": "models",
    "field": "fields",
    "view": "views",
    "action_or_menu": "actions and menus",
    "other": "other records",
}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _check_range(value, name):
    if (
        not isinstance(value, dict)
        or not _number(value.get("low"))
        or not _number(value.get("high"))
        or value["low"] > value["high"]
    ):
        raise AuditError('Weights: %s must be {"low": n, "high": n} with 0 <= low <= high.' % name)


def parse_weights(data):
    """Validate the weights dictionary and return it."""
    if not isinstance(data, dict):
        raise AuditError("Weights: the file must contain a JSON object.")
    for key in _RANGE_KEYS:
        _check_range(data.get(key), key)
    studio = data.get("studio_item_hours")
    if not isinstance(studio, dict):
        raise AuditError("Weights: studio_item_hours is missing.")
    for key in _STUDIO_KEYS:
        _check_range(studio.get(key), "studio_item_hours.%s" % key)

    tiers = data.get("data_volume_multipliers")
    if not isinstance(tiers, list) or not tiers:
        raise AuditError("Weights: data_volume_multipliers must be a non-empty list.")
    previous = -1
    for position, tier in enumerate(tiers):
        last = position == len(tiers) - 1
        if not isinstance(tier, dict) or not _number(tier.get("factor")):
            raise AuditError("Weights: every volume tier needs a factor of 0 or more.")
        limit = tier.get("max_rows")
        if last:
            if limit is not None:
                raise AuditError("Weights: the last volume tier must have max_rows null.")
        elif not _number(limit) or limit <= previous:
            raise AuditError("Weights: volume tiers need increasing max_rows values.")
        else:
            previous = limit
    return data


def load_weights(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise AuditError("Cannot read weights file %s: %s" % (path, exc)) from exc
    return parse_weights(data)


def volume_factor(rows, tiers):
    for tier in tiers:
        if tier["max_rows"] is None or rows <= tier["max_rows"]:
            return tier["factor"]
    return tiers[-1]["factor"]


def _line(category, item, basis, low, high):
    return {
        "category": category,
        "item": item,
        "basis": basis,
        "low_h": round(low, 2),
        "high_h": round(high, 2),
    }


def _hours_text(low, high):
    return "%g–%g h" % (low, high)


def estimate(weights, applications, studio_counts, dependent_modules, fields_with_data, has_ee):
    """Build the estimate.

    ``applications`` are the Enterprise applications that hold data, each a dict
    with ``module``, ``mapping`` (or None), ``records`` and ``records_unknown``.
    """
    if not has_ee:
        # No figure at all, not even the fixed part or a zero.
        return {
            "applicable": False,
            "note": NOT_APPLICABLE,
            "lines": [],
            "total_low_h": None,
            "total_high_h": None,
            "disclaimer": "",
        }

    fixed = weights["fixed_hours"]
    lines = [
        _line(
            "fixed",
            "Fixed part",
            "Staging, reconciliation of figures and cut-over",
            fixed["low"],
            fixed["high"],
        )
    ]

    for application in applications:
        mapping = application["mapping"]
        if mapping is None:
            default = weights["ee_application_default_hours"]
            low, high, source = default["low"], default["high"], "default"
        else:
            low, high = mapping["effort_low_h"], mapping["effort_high_h"]
            source = "mapping table"
        factor = volume_factor(application["records"], weights["data_volume_multipliers"])
        basis = "%s (%s) × volume factor %g for %s user records" % (
            _hours_text(low, high),
            source,
            factor,
            format(application["records"], ","),
        )
        if application["records_unknown"]:
            basis += " (some record counts are unknown and not included)"
        lines.append(
            _line(
                "application",
                "Application: %s" % application["module"],
                basis,
                low * factor,
                high * factor,
            )
        )

    for module in dependent_modules:
        hours = weights["dependent_module_hours"]
        lines.append(
            _line(
                "dependent_module",
                "Module depending on Enterprise: %s" % module,
                _hours_text(hours["low"], hours["high"]),
                hours["low"],
                hours["high"],
            )
        )

    if fields_with_data:
        hours = weights["removed_field_with_data_hours"]
        lines.append(
            _line(
                "removed_field",
                "Removed fields holding data",
                "%d × %s" % (fields_with_data, _hours_text(hours["low"], hours["high"])),
                fields_with_data * hours["low"],
                fields_with_data * hours["high"],
            )
        )

    for kind in _STUDIO_KEYS:
        quantity = studio_counts.get(kind, 0)
        if quantity:
            hours = weights["studio_item_hours"][kind]
            lines.append(
                _line(
                    "studio",
                    "Studio and manual customizations: %s" % _STUDIO_LABELS[kind],
                    "%d × %s" % (quantity, _hours_text(hours["low"], hours["high"])),
                    quantity * hours["low"],
                    quantity * hours["high"],
                )
            )

    return {
        "applicable": True,
        "note": "",
        "lines": lines,
        "total_low_h": round(sum(line["low_h"] for line in lines), 2),
        "total_high_h": round(sum(line["high_h"] for line in lines), 2),
        "disclaimer": DISCLAIMER,
    }
