"""Models and fields that disappear with the Enterprise modules."""

from .conftest import admin_execute, by_name


def _models(result):
    return by_name(result.removed_models, "model")


def _fields(result):
    return {"%s.%s" % (f.model, f.field): f for f in result.removed_fields}


def test_removed_models_in_two_groups(result):
    models = _models(result)
    enterprise_only = {name for name, m in models.items() if m.enterprise_only}
    assert enterprise_only == {
        "account.reconcile.demo",
        "documents.document",
        "documents.tag",
        "helpdesk.stage",
        "helpdesk.team",
        "sale.subscription.plan",
        "studio.approval.rule",
    }
    assert set(models) - enterprise_only == {"helpdesk.ticket", "demo.sla.escalation"}


def test_models_declared_by_any_remaining_module_survive(result):
    removed = set(_models(result)) | {m.model for m in result.models_without_table}
    for survivor in ("res.partner", "sale.order", "account.report", "mail.thread", "x_demo_asset"):
        assert survivor not in removed


def test_defined_by_is_the_oldest_declaration(result):
    models = _models(result)
    assert models["helpdesk.ticket"].defined_by == "helpdesk"
    assert models["helpdesk.ticket"].declared_by == [
        "demo_helpdesk_extra",
        "helpdesk",
        "helpdesk_sale_subscription",
    ]
    assert models["demo.sla.escalation"].defined_by == "demo_helpdesk_extra"
    assert models["demo.sla.escalation"].application is None


def test_transient_and_table_less_models(result):
    listed = {m.model: m.table_status for m in result.models_without_table}
    assert listed == {"documents.mixin": "no_table", "helpdesk.ticket.report": "view"}
    assert all(m.rows is None for m in result.models_without_table)
    assert "helpdesk.stage.delete.wizard" not in set(_models(result)) | set(listed)


def test_labels_come_from_translated_column(result):
    assert _models(result)["helpdesk.ticket"].label == "Ticket"


def test_studio_identifiers_never_keep_a_model_or_field_alive(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT 'studio_customization', "
        "'model_helpdesk_ticket', 'ir.model', id FROM ir_model WHERE model = 'helpdesk.ticket'",
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT '__export__', "
        "'field_sale_order__subscription_state', 'ir.model.fields', id FROM ir_model_fields "
        "WHERE model = 'sale.order' AND name = 'subscription_state'",
    )
    result = scan(scratch_dsn)
    assert "helpdesk.ticket" in _models(result)
    assert "sale.order.subscription_state" in _fields(result)


def test_other_xmlid_names_do_not_count_as_declarations(scratch_dsn, scan):
    # A module that merely owns some other identifier of the model does not declare it.
    admin_execute(
        scratch_dsn,
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT 'base', "
        "'some_alias_of_ticket', 'ir.model', id FROM ir_model WHERE model = 'helpdesk.ticket'",
    )
    assert "helpdesk.ticket" in _models(scan(scratch_dsn))


def test_removed_fields_on_remaining_models(result):
    assert set(_fields(result)) == {
        "account.move.accountant_locked",
        "account.move.accountant_review_state",
        "account.move.accountant_weight",
        "res.partner.demo_escalation_code",
        "res.partner.demo_missing_column",
        "res.partner.documents_scan",
        "sale.order.documents_tag_ids",
        "sale.order.documents_unrecorded_ids",
        "sale.order.subscription_end_reason",
        "sale.order.subscription_state",
    }
    assert result.summary.removed_fields == 10
    assert result.summary.removed_fields_with_data == 4
    assert result.summary.removed_fields_with_stored_data == 6


def test_fields_that_must_not_be_listed(result):
    listed = set(_fields(result))
    for name in (
        "res.partner.phone",  # also declared by base
        "res.partner.helpdesk_ticket_ids",  # one2many
        "res.partner.documents_computed_flag",  # not stored
        "res.partner.x_studio_loyalty_tier",  # manual
        "account.report.name",  # also declared by account
        "mail.thread.documents_thread_flag",  # model without a table
        "base.language.install.helpdesk_flag",  # transient model
        "helpdesk.ticket.name",  # the whole model is removed
        "helpdesk.ticket.demo_sla_level",
    ):
        assert name not in listed


def test_column_values(result):
    fields = _fields(result)
    state = fields["sale.order.subscription_state"]
    assert (state.storage, state.values.value, state.has_data) == ("column", 150, True)
    empty = fields["sale.order.subscription_end_reason"]
    assert (empty.values.value, empty.has_data) == (0, False)
    custom = fields["res.partner.demo_escalation_code"]
    assert (custom.values.value, custom.application) == (10, None)


def test_many2many_counts_relation_rows(result):
    fields = _fields(result)
    tags = fields["sale.order.documents_tag_ids"]
    assert tags.storage == "relation_table"
    assert tags.relation_table == "documents_tag_sale_order_rel"
    assert (tags.values.value, tags.application) == (30, "documents")
    unrecorded = fields["sale.order.documents_unrecorded_ids"]
    assert unrecorded.values.value is None
    assert unrecorded.has_data is False
    assert "skipped" in unrecorded.note


def test_binary_without_column_counts_attachments(result):
    scan_field = _fields(result)["res.partner.documents_scan"]
    assert scan_field.storage == "attachment"
    assert (scan_field.values.value, scan_field.attachment_bytes) == (12, 6000)


def test_stored_field_without_a_column(result):
    missing = _fields(result)["res.partner.demo_missing_column"]
    assert (missing.storage, missing.values.value) == ("none", None)
    assert missing.note == "No database column"


def test_unsafe_names_are_reported_and_never_queried(scratch_dsn, scan):
    admin_execute(
        scratch_dsn,
        "INSERT INTO ir_model_fields (model, name, ttype, state, store) VALUES "
        "('sale.order', 'evil\" FROM res_partner --', 'char', 'base', true)",
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT 'helpdesk', "
        "'field_sale_order__' || name, 'ir.model.fields', id FROM ir_model_fields "
        "WHERE name LIKE 'evil%'",
        "INSERT INTO ir_model (model, name, state, transient) VALUES "
        "('Bad;Model', '{\"en_US\": \"Bad\"}', 'base', false)",
        "INSERT INTO ir_model_data (module, name, model, res_id) SELECT 'helpdesk', "
        "'model_Bad;Model', 'ir.model', id FROM ir_model WHERE model = 'Bad;Model'",
    )
    result = scan(scratch_dsn)
    bad = [f for f in result.removed_fields if f.field.startswith("evil")]
    assert [(f.note, f.values.value) for f in bad] == [
        ("Unsupported column name; not counted", None)
    ]
    assert {m.model: m.table_status for m in result.models_without_table}["Bad;Model"] == (
        "unsupported_name"
    )
    # The other columns of the same table are still counted.
    assert _fields(result)["sale.order.subscription_state"].values.value == 150


def test_custom_table_name_keeps_its_attachments_visible(scratch_dsn, scan):
    admin_execute(scratch_dsn, "ALTER TABLE documents_document RENAME TO demo_custom_table")
    result = scan(scratch_dsn)
    model = by_name(result.models_without_table, "model")["documents.document"]
    assert (model.table_status, model.attachments.value, model.messages.value) == (
        "no_table",
        450,
        60,
    )
    assert model.has_data
    assert by_name(result.enterprise_applications)["documents"].has_data
