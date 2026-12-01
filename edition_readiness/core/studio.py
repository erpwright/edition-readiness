"""Inventory of Studio and other manual customizations.

Only model, field and view names are reported. Menus, actions, filters and other
records are counted by type: their names, and the external identifiers derived
from those names, are user-entered content and are never selected.
"""

from .db import translated_text
from .modules import STUDIO_MODULE

ITEM_TYPES = ("model", "field", "view", "action_or_menu", "other")


def item_type(technical_model):
    if technical_model == "ir.model":
        return "model"
    if technical_model == "ir.model.fields":
        return "field"
    if technical_model == "ir.ui.view":
        return "view"
    if technical_model == "ir.ui.menu" or technical_model.startswith("ir.actions."):
        return "action_or_menu"
    return "other"


def _studio_records(db):
    """``{technical model: set of record ids}`` registered by Studio."""
    records = {}
    for model, res_id in db.rows(
        "SELECT d.model, d.res_id FROM ir_model_data d WHERE d.module = %s", (STUDIO_MODULE,)
    ):
        if res_id is not None:
            records.setdefault(model, set()).add(res_id)
    return records


def _models(db, schema, studio_ids):
    if not schema.has_column("ir_model", "state"):
        manual_clause = "false"
    else:
        manual_clause = "m.state = 'manual'"
    sql = (
        "SELECT m.id, m.model, %s FROM ir_model m WHERE %s OR m.id = ANY(%%s) ORDER BY m.model"
        % (
            schema.select_expr("ir_model", "m", "name"),
            manual_clause,
        )
    )
    label_type = schema.column_type("ir_model", "name")
    return [
        {
            "model": model,
            "label": translated_text(label, label_type),
            "origin": "studio" if model_id in studio_ids else "manual",
        }
        for model_id, model, label in db.rows(sql, (sorted(studio_ids),))
    ]


def _fields(db, schema, studio_ids, removed_model_names):
    if not schema.has_column("ir_model_fields", "state"):
        manual_clause = "false"
    else:
        manual_clause = "f.state = 'manual'"
    sql = (
        "SELECT f.id, f.model, f.name, f.ttype FROM ir_model_fields f "
        "WHERE %s OR f.id = ANY(%%s) ORDER BY f.model, f.name"
    ) % manual_clause
    result = []
    for field_id, model, name, ttype in db.rows(sql, (sorted(studio_ids),)):
        at_risk = model in removed_model_names
        result.append(
            {
                "model": model,
                "field": name,
                "type": ttype,
                "origin": "studio" if field_id in studio_ids else "manual",
                "high_risk": at_risk,
                "risk_reason": "sits on a model removed with Enterprise" if at_risk else "",
            }
        )
    return result


def _views(db, schema, studio_ids, real_modules, removal_set):
    if not studio_ids or not schema.has_columns("ir_ui_view", "id", "inherit_id"):
        return []

    parents = {}
    for view_id, parent_id in db.rows("SELECT v.id, v.inherit_id FROM ir_ui_view v"):
        parents[view_id] = parent_id

    sql = "SELECT v.id, %s, %s, %s FROM ir_ui_view v WHERE v.id = ANY(%%s)" % (
        schema.select_expr("ir_ui_view", "v", "name"),
        schema.select_expr("ir_ui_view", "v", "model"),
        schema.select_expr("ir_ui_view", "v", "type"),
    )
    views = db.rows(sql, (sorted(studio_ids),))

    def ancestors(view_id):
        chain = []
        current = parents.get(view_id)
        while current is not None and current != view_id and current not in chain:
            chain.append(current)
            current = parents.get(current)
        return chain

    ancestor_ids = {ancestor for row in views for ancestor in ancestors(row[0])}

    # External identifiers of the ancestors that belong to real modules. Those are
    # defined in module code; identifiers created by Studio are not selected.
    identifiers = {}
    if ancestor_ids:
        for res_id, module, name, _data_id in db.rows(
            "SELECT d.res_id, d.module, d.name, d.id FROM ir_model_data d "
            "WHERE d.model = 'ir.ui.view' AND d.res_id = ANY(%s) AND d.module = ANY(%s) "
            "ORDER BY d.id",
            (sorted(ancestor_ids), sorted(real_modules)),
        ):
            identifiers.setdefault(res_id, []).append((module, name))

    name_type = schema.column_type("ir_ui_view", "name")
    result = []
    for view_id, name, model, view_type in views:
        parent_id = parents.get(view_id)
        inherits = None
        if parent_id is not None:
            known = identifiers.get(parent_id)
            inherits = "%s.%s" % known[0] if known else "another customization or manual view"
        reason = ""
        for ancestor in ancestors(view_id):
            hit = [
                "%s.%s" % (module, xml_name)
                for module, xml_name in identifiers.get(ancestor, ())
                if module in removal_set
            ]
            if hit:
                reason = "inherits %s, from a module removed with Enterprise" % hit[0]
                break
        result.append(
            {
                "view": translated_text(name, name_type),
                "model": model or "",
                "view_type": view_type or "",
                "inherits": inherits,
                "high_risk": bool(reason),
                "risk_reason": reason,
            }
        )
    return sorted(result, key=lambda v: (v["model"], v["view"]))


def inventory(db, schema, modules, removal_set, removed_model_names):
    """Studio and manual customizations, with the ones at risk marked."""
    real_modules = set(modules) - {STUDIO_MODULE}
    records = _studio_records(db)
    models = _models(db, schema, records.get("ir.model", set()))
    fields = _fields(db, schema, records.get("ir.model.fields", set()), removed_model_names)
    views = _views(db, schema, records.get("ir.ui.view", set()), real_modules, removal_set)

    counts = {kind: 0 for kind in ITEM_TYPES}
    counts["model"] = len(models)
    counts["field"] = len(fields)
    counts["view"] = len(views)
    other_records = {}
    for technical_model in sorted(records):
        kind = item_type(technical_model)
        if kind in ("model", "field", "view"):
            continue
        counts[kind] += len(records[technical_model])
        other_records[technical_model] = {"category": kind, "count": len(records[technical_model])}

    return {
        "counts": counts,
        "total_items": sum(counts.values()),
        "high_risk_items": sum(1 for item in fields + views if item["high_risk"]),
        "models": models,
        "fields": fields,
        "views": views,
        "other_records": other_records,
    }
