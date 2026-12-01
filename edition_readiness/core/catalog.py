"""Which models and fields disappear when a set of modules is removed.

Odoo gives every module that defines or extends a model an external identifier
``<module>.model_<model>``, and every module that defines or overrides a field
``<module>.field_<model>__<field>`` (dots in the model name become underscores).
A model or field is removed when every module holding such an identifier is in
the removal set.
"""

from .db import translated_text


def table_name(model):
    """Default table of a model. A model with a custom ``_table`` shows as "no table"."""
    return model.replace(".", "_")


def _declarations(rows_for_one_record, real_modules):
    """Declaring modules, oldest identifier first, ignoring bookkeeping entries."""
    ordered = [module for _data_id, module in sorted(rows_for_one_record)]
    seen = []
    for module in ordered:
        if module in real_modules and module not in seen:
            seen.append(module)
    return seen


def _is_removed(declaring, removal_set):
    return bool(declaring) and all(module in removal_set for module in declaring)


def removed_models(db, schema, real_modules, removal_set):
    """``{model: info}`` for the models that exist only because of ``removal_set``."""
    sql = (
        "SELECT m.id, m.model, %s, %s, d.id, d.module FROM ir_model m "
        "JOIN ir_model_data d ON d.model = 'ir.model' AND d.res_id = m.id "
        "AND d.name = 'model_' || replace(m.model, '.', '_')"
    ) % (
        schema.select_expr("ir_model", "m", "name"),
        schema.select_expr("ir_model", "m", "transient", "false"),
    )
    label_type = schema.column_type("ir_model", "name")
    records = {}
    identifiers = {}
    for model_id, model, label, transient, data_id, module in db.rows(sql):
        records[model] = (model_id, label, transient)
        identifiers.setdefault(model, []).append((data_id, module))

    result = {}
    for model in sorted(records):
        declaring = _declarations(identifiers[model], real_modules)
        if _is_removed(declaring, removal_set):
            _model_id, label, transient = records[model]
            result[model] = {
                "model": model,
                "label": translated_text(label, label_type),
                "transient": bool(transient),
                "defined_by": declaring[0],
                "declared_by": sorted(declaring),
            }
    return result


def transient_models(db, schema):
    if not schema.has_column("ir_model", "transient"):
        return set()
    return {row[0] for row in db.rows("SELECT m.model FROM ir_model m WHERE m.transient")}


def removed_fields(db, schema, real_modules, removal_set):
    """Stored fields declared only by modules in ``removal_set``.

    The caller decides which of them sit on a model that survives.
    """
    if not removal_set:
        return []
    table = "ir_model_fields"
    store_filter = "AND f.store " if schema.has_column(table, "store") else ""
    sql = (
        "SELECT f.id, f.model, f.name, f.ttype, %s, d.id, d.module "
        "FROM ir_model_fields f "
        "JOIN ir_model_data d ON d.model = 'ir.model.fields' AND d.res_id = f.id "
        "AND d.name = 'field_' || replace(f.model, '.', '_') || '__' || f.name "
        "WHERE f.id IN (SELECT x.res_id FROM ir_model_data x "
        "WHERE x.model = 'ir.model.fields' AND x.module = ANY(%%s)) "
    ) % schema.select_expr(table, "f", "relation_table")
    sql += store_filter

    records = {}
    identifiers = {}
    for field_id, model, name, ttype, relation_table, data_id, module in db.rows(
        sql, (sorted(removal_set),)
    ):
        records[(model, name)] = (field_id, ttype, relation_table)
        identifiers.setdefault((model, name), []).append((data_id, module))

    result = []
    for key in sorted(records):
        declaring = _declarations(identifiers[key], real_modules)
        if _is_removed(declaring, removal_set):
            _field_id, ttype, relation_table = records[key]
            result.append(
                {
                    "model": key[0],
                    "field": key[1],
                    "type": ttype,
                    "relation_table": relation_table or "",
                    "defined_by": declaring[0],
                    "declared_by": sorted(declaring),
                }
            )
    return result
