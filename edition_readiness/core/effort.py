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
# The weights of the upgrade part. Optional as a whole, so that a weights file written for
# an earlier release still loads; without them no upgrade effort is estimated.
_UPGRADE_MODULE_KEYS = (
    "core",
    "renamed_or_merged",
    "oca_available",
    "oca_missing",
    "removed",
    "port",
)
_UPGRADE_LABELS = {
    "renamed_or_merged": "renamed or merged modules",
    "oca_available": "modules to take from OCA",
    "oca_missing": "OCA modules to port",
    "removed": "modules dropped from the core, with no OCA module",
    "port": "custom and third-party modules to port",
    "core": "core modules",
}
UPGRADE_DISCLAIMER = (
    "Indicative estimate of the work to port and check modules for the target version. "
    "Sample weights, not calibrated: a manual review is needed, and fixed price is set "
    "after the audit."
)
# Modules that need code to be written or ported (see upgrade.CODE_WORK).
CODE_WORK_KEYS = ("oca_missing", "removed", "port")
UPGRADE_NOT_ESTIMATED = (
    "No upgrade effort is estimated: the weights file has no upgrade weights "
    "(upgrade_fixed_hours, upgrade_module_hours, upgrade_extra_version_factor)."
)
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
    _check_upgrade_weights(data)
    return data


def _check_upgrade_weights(data):
    present = [
        key
        for key in ("upgrade_fixed_hours", "upgrade_module_hours", "upgrade_extra_version_factor")
        if key in data
    ]
    if not present:
        return
    if len(present) != 3:
        raise AuditError(
            "Weights: upgrade_fixed_hours, upgrade_module_hours and upgrade_extra_version_factor "
            "must be given together."
        )
    _check_range(data["upgrade_fixed_hours"], "upgrade_fixed_hours")
    modules = data["upgrade_module_hours"]
    if not isinstance(modules, dict):
        raise AuditError("Weights: upgrade_module_hours is missing.")
    for key in _UPGRADE_MODULE_KEYS:
        _check_range(modules.get(key), "upgrade_module_hours.%s" % key)
    if not _number(data["upgrade_extra_version_factor"]):
        raise AuditError("Weights: upgrade_extra_version_factor must be 0 or more.")


def has_upgrade_weights(weights):
    return "upgrade_module_hours" in weights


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


def estimate_upgrade(weights, counts, version_steps, enterprise_modules=0):
    """Indicative effort of an upgrade, as lines that add up to the total.

    ``counts`` maps a line of the estimate (a key of ``upgrade_module_hours``) to the
    number of modules that belong to it; ``version_steps`` is the number of major versions
    to go through. A fixed part is counted for each version. Modules that need code are
    counted again for each version beyond the first, at ``upgrade_extra_version_factor``
    of their hours.
    """
    if not has_upgrade_weights(weights):
        return {
            "applicable": False,
            "note": UPGRADE_NOT_ESTIMATED,
            "lines": [],
            "total_low_h": None,
            "total_high_h": None,
            "disclaimer": "",
        }
    steps = max(1, version_steps)
    fixed = weights["upgrade_fixed_hours"]
    lines = [
        _line(
            "fixed",
            "Fixed part",
            "%s × %d version %s: staging environment, migration run, regression check and cut-over"
            % (_hours_text(fixed["low"], fixed["high"]), steps, "step" if steps == 1 else "steps"),
            steps * fixed["low"],
            steps * fixed["high"],
        )
    ]
    extra = weights["upgrade_extra_version_factor"]
    for key in _UPGRADE_MODULE_KEYS:
        quantity = counts.get(key, 0)
        hours = weights["upgrade_module_hours"][key]
        if not quantity or not (hours["low"] or hours["high"]):
            continue
        factor = 1 + extra * (steps - 1) if key in CODE_WORK_KEYS else 1
        basis = "%d × %s" % (quantity, _hours_text(hours["low"], hours["high"]))
        if factor != 1:
            basis += " × %g for %d version steps" % (factor, steps)
        lines.append(
            _line(
                "upgrade_modules",
                "Upgrade: %s" % _UPGRADE_LABELS[key],
                basis,
                quantity * hours["low"] * factor,
                quantity * hours["high"] * factor,
            )
        )
    note = ""
    if enterprise_modules:
        note = "Leaves out the %d Enterprise module%s: see the Enterprise estimate." % (
            enterprise_modules,
            "" if enterprise_modules == 1 else "s",
        )
    return {
        "applicable": True,
        "note": note,
        "lines": lines,
        "total_low_h": round(sum(line["low_h"] for line in lines), 2),
        "total_high_h": round(sum(line["high_h"] for line in lines), 2),
        "disclaimer": UPGRADE_DISCLAIMER,
    }
